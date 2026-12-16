"""组稿 (Composition) 域的领域服务 —— AST 阶段。

职责边界(与 crud_composition 划分):
- crud 负责 scoped 读取(强制 subject/scope/owner)。
- 本模块负责 **写路径的领域不变量与事务**:父目录一致性、自引用/祖先环检测、
  软删除非空拦截、组稿乐观锁(条件 UPDATE),AST 全量校验/规范化,以及与业务变更
  **同事务** 写 CompositionEvent。

错误约定(与仓库 FastAPI 风格一致):
- 跨 scope/subject/owner 不可见 → 404(防枚举)。
- 版本冲突 / 删除非空目录 → 409。
- 结构非法(自引用父、祖先环、AST 违规)→ 400。
- 引用题目缺失/跨学科 → 422。
载体是 `app.capabilities.errors` 的 DomainError,不是 HTTPException —— 同一套逻辑
要能被 AI 工具与 worker 调用;状态码由 app.main 的 exception handler 映射。
"""
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid

from pydantic import ValidationError
from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Conflict, Invalid, NotFound, Unprocessable
from app.core import permissions
from app.core.api_errors import ErrorCode
from app.crud import crud_composition
from app.models.composition import (
    BODY_SLOT,
    Composition,
    CompositionEvent,
    CompositionGrant,
    CompositionNode,
    CompositionNodeKind,
    CompositionSource,
    CompositionVersion,
    Folder,
    GrantRole,
    NODE_TYPE_ANSWER_ITEM,
    NODE_TYPE_ANSWER_SPACE,
    NODE_TYPE_HEADING,
    NODE_TYPE_QUESTION,
    NODE_TYPE_QUESTION_DETAILS,
    NODE_TYPE_QUESTION_GROUP,
    NODE_TYPE_RICH_TEXT,
    OwnerType,
)
from app.models.question import Question, QuestionStatus, QuestionType, QuestionVisibility
from app.models.stimulus import Stimulus
from app.models.team import Team
from app.models.user import User
from app.schemas.composition import (
    ANSWER_FIELD_KEYS,
    CompositionNodeInput,
    QuestionContentSnapshot,
    QuestionSnapshot,
)
from app.schemas.question import QuestionCreate
from app.services import composition_authz, media_refs
from app.services.activity_logger import log_activity
from app.services.question_content import parse_json_field

SNAPSHOT_SCHEMA_VERSION = 3


# --------------------------------------------------------------------------- #
# 内部工具
# --------------------------------------------------------------------------- #
def _not_found(what: str, code: Optional[str] = None) -> NotFound:
    return NotFound(f"{what} not found", code)


def _conflict(
    detail: str, code: Optional[str] = None, params: Optional[Dict[str, Any]] = None
) -> Conflict:
    return Conflict(detail, code, params)


def _bad_request(
    detail: str, code: Optional[str] = None, params: Optional[Dict[str, Any]] = None
) -> Invalid:
    return Invalid(detail, code, params)


def _unprocessable(
    detail: str, code: Optional[str] = None, params: Optional[Dict[str, Any]] = None
) -> Unprocessable:
    return Unprocessable(detail, code, params)


async def _resolve_scoped_parent(
    db: AsyncSession,
    *,
    parent_id: int,
    owner_type: str,
    owner_id: int,
) -> Folder:
    """父目录必须与目标在同一 (owner_type, owner_id),且未删除。否则 404(防枚举)。"""
    parent = await crud_composition.folder.get_scoped(
        db,
        folder_id=parent_id,
        owner_type=owner_type,
        owner_id=owner_id,
    )
    if parent is None:
        raise _not_found("Parent folder", ErrorCode.COMPOSITION_PARENT_FOLDER_NOT_FOUND)
    return parent


async def _would_create_cycle(
    db: AsyncSession,
    *,
    folder_id: int,
    new_parent_id: int,
    owner_type: str,
    owner_id: int,
) -> bool:
    """从 new_parent 沿 parent_id 向上遍历;若遇到 folder_id 则会成环。"""
    cursor: Optional[int] = new_parent_id
    seen: set[int] = set()
    while cursor is not None:
        if cursor == folder_id:
            return True
        if cursor in seen:
            break
        seen.add(cursor)
        node = await crud_composition.folder.get_scoped(
            db,
            folder_id=cursor,
            owner_type=owner_type,
            owner_id=owner_id,
        )
        if node is None:
            break
        cursor = node.parent_id
    return False


async def _add_event(
    db: AsyncSession,
    *,
    composition_id: int,
    composition_revision: int,
    event_type: str,
    summary: str,
    actor_id: int,
    target_type: Optional[str] = None,
    target_id: Optional[str] = None,
    payload: Optional[dict] = None,
    batch_id: Optional[str] = None,
) -> None:
    """加入当前事务(不 commit),由调用方统一提交,保证与业务变更同事务。"""
    db.add(
        CompositionEvent(
            composition_id=composition_id,
            composition_revision=composition_revision,
            event_type=event_type,
            target_type=target_type,
            target_id=target_id,
            summary=summary,
            payload=payload,
            batch_id=batch_id,
            actor_id=actor_id,
        )
    )


# --------------------------------------------------------------------------- #
# Folder
# --------------------------------------------------------------------------- #
async def create_folder(
    db: AsyncSession,
    *,
    owner_type: str,
    owner_id: int,
    actor: User,
    name: str,
    parent_id: Optional[int],
) -> Folder:
    await composition_authz.require_target_owner_write(db, actor, owner_type, owner_id)
    if parent_id is not None:
        await _resolve_scoped_parent(
            db,
            parent_id=parent_id,
            owner_type=owner_type,
            owner_id=owner_id,
        )
    folder = Folder(
        name=name,
        owner_type=owner_type,
        owner_id=owner_id,
        parent_id=parent_id,
        created_by=actor.id,
        updated_by=actor.id,
    )
    db.add(folder)
    await db.commit()
    await db.refresh(folder)
    return folder


async def update_folder(
    db: AsyncSession,
    *,
    folder: Folder,
    actor: User,
    name: Optional[str] = None,
    parent_id: Optional[int] = None,
    parent_id_provided: bool = False,
) -> Folder:
    if name is not None:
        folder.name = name

    if parent_id_provided:
        if parent_id is not None:
            if parent_id == folder.id:
                raise _bad_request("A folder cannot be its own parent", ErrorCode.COMPOSITION_FOLDER_SELF_PARENT)
            await _resolve_scoped_parent(
                db,
                parent_id=parent_id,
                owner_type=folder.owner_type,
                owner_id=folder.owner_id,
            )
            if await _would_create_cycle(
                db,
                folder_id=folder.id,
                new_parent_id=parent_id,
                owner_type=folder.owner_type,
                owner_id=folder.owner_id,
            ):
                raise _bad_request("Moving folder would create a cycle", ErrorCode.COMPOSITION_FOLDER_CYCLE)
        folder.parent_id = parent_id

    folder.updated_by = actor.id
    db.add(folder)
    await db.commit()
    await db.refresh(folder)
    return folder


async def delete_folder(
    db: AsyncSession,
    *,
    folder: Folder,
    actor: User,
) -> None:
    """软删除;若存在未删除的子目录或组稿则 409,不级联。"""
    active_children = await crud_composition.folder.count_active_children(
        db, folder_id=folder.id
    )
    if active_children > 0:
        raise _conflict("Folder is not empty", ErrorCode.COMPOSITION_FOLDER_NOT_EMPTY)
    folder.deleted_at = datetime.utcnow()
    folder.updated_by = actor.id
    db.add(folder)
    await db.commit()


# --------------------------------------------------------------------------- #
# Composition
# --------------------------------------------------------------------------- #
async def _validate_folder_ref(
    db: AsyncSession,
    *,
    folder_id: int,
    owner_type: str,
    owner_id: int,
) -> None:
    await composition_authz.validate_folder_ownership(db, folder_id, owner_type, owner_id)


async def create_composition(
    db: AsyncSession,
    *,
    owner_type: str,
    owner_id: int,
    default_subject_id: Optional[int],
    actor: User,
    title: str,
    description: Optional[str],
    folder_id: Optional[int],
    numbering_enabled: bool = False,
    commit: bool = True,
) -> Composition:
    await composition_authz.require_target_owner_write(db, actor, owner_type, owner_id)
    if folder_id is not None:
        await _validate_folder_ref(
            db,
            folder_id=folder_id,
            owner_type=owner_type,
            owner_id=owner_id,
        )
    comp = Composition(
        title=title,
        description=description,
        owner_type=owner_type,
        owner_id=owner_id,
        default_subject_id=default_subject_id,
        folder_id=folder_id,
        numbering_enabled=numbering_enabled,
        revision=1,
        created_by=actor.id,
        updated_by=actor.id,
    )
    db.add(comp)
    await db.flush()
    await _add_event(
        db,
        composition_id=comp.id,
        composition_revision=comp.revision,
        event_type="created",
        summary=f"Created composition “{title}”",
        actor_id=actor.id,
    )
    if commit:
        await db.commit()
    await db.refresh(comp)
    return comp


async def duplicate_composition(
    db: AsyncSession,
    *,
    source: Composition,
    actor: User,
    target_owner_type: Optional[str] = None,
    target_owner_id: Optional[int] = None,
    target_folder_id: Optional[int] = None,
    target_folder_provided: bool = False,
    title: Optional[str] = None,
    publish_private: bool = False,
    skip_restricted: bool = False,
) -> Composition:
    """整份克隆:新建稿件,原样复制可读节点并继承捕获时授权事实(不含历史版本)。

    skip_restricted=True 时自动跳过当前用户不可读的节点(用于脱敏后的恢复路径)。
    """
    owner_type = target_owner_type if target_owner_type is not None else source.owner_type
    owner_id = target_owner_id if target_owner_id is not None else source.owner_id
    await composition_authz.require_target_owner_write(db, actor, owner_type, owner_id)

    same_owner = owner_type == source.owner_type and owner_id == source.owner_id
    if target_folder_provided:
        folder_id = target_folder_id
    else:
        folder_id = source.folder_id if same_owner else None
    if folder_id is not None:
        await _validate_folder_ref(
            db,
            folder_id=folder_id,
            owner_type=owner_type,
            owner_id=owner_id,
        )

    source_nodes = await crud_composition.composition.list_nodes(db, composition_id=source.id)
    restricted_ids, _ = await composition_authz.restricted_node_ids_for_viewer(
        db, actor, source.id
    )
    # 题组材料受限时整组跳过
    if restricted_ids:
        group_ids = {
            n.id for n in source_nodes
            if n.node_type == NODE_TYPE_QUESTION_GROUP and n.id in restricted_ids
        }
        for n in source_nodes:
            if n.parent_id in group_ids or n.source_question_node_id in restricted_ids:
                restricted_ids.add(n.id)

    if skip_restricted and restricted_ids:
        kept_nodes = [n for n in source_nodes if n.id not in restricted_ids]
    else:
        kept_nodes = list(source_nodes)

    kept_ids = {n.id for n in kept_nodes}
    id_map = {n.id: str(uuid.uuid4()) for n in kept_nodes}

    # 继承源草稿节点的捕获时授权事实
    src_facts = [
        f
        for f in await composition_authz.load_composition_source_facts(
            db, source.id, exclude_holder_type="version"
        )
        if f.holder_id in kept_ids
    ]
    new_facts = [
        composition_authz.SourceFact(
            holder_type="node",
            holder_id=id_map[f.holder_id],
            source_type=f.source_type,
            source_id=f.source_id,
            source_revision=f.source_revision,
            subject_id=f.subject_id,
            is_restricted=f.is_restricted,
            restricted_to_user_id=f.restricted_to_user_id,
        )
        for f in src_facts
    ]

    # 若 publish_private=True,先对可由本人(或超管)公开的私有来源做预演并校验不变量 I,
    # 校验全部通过后再落库修改可见性,避免存在他人私有题时产生部分副作用。
    publish_qids: set[int] = set()
    publish_sids: set[int] = set()
    if publish_private:
        effective_facts = []
        for f in new_facts:
            if f.is_restricted and (actor.is_superuser or f.restricted_to_user_id == actor.id):
                if f.source_type == "question":
                    publish_qids.add(f.source_id)
                elif f.source_type == "stimulus":
                    publish_sids.add(f.source_id)
                effective_facts.append(
                    composition_authz.SourceFact(
                        holder_type=f.holder_type,
                        holder_id=f.holder_id,
                        source_type=f.source_type,
                        source_id=f.source_id,
                        source_revision=f.source_revision,
                        subject_id=f.subject_id,
                        is_restricted=False,
                        restricted_to_user_id=None,
                    )
                )
            else:
                effective_facts.append(f)
        new_facts = effective_facts

    # W1/W2: 校验目标受众对继承下来的全部来源满足不变量 I
    target_audience = await composition_authz.compute_audience(
        db, owner_type=owner_type, owner_id=owner_id
    )
    await composition_authz.check_invariant_i(
        db, actor=actor, audience=target_audience, sources=new_facts
    )

    if publish_qids:
        await db.execute(
            update(Question)
            .where(Question.id.in_(publish_qids))
            .values(visibility=QuestionVisibility.PUBLIC.value)
        )
    if publish_sids:
        await db.execute(
            update(Stimulus)
            .where(Stimulus.id.in_(publish_sids))
            .values(visibility=QuestionVisibility.PUBLIC.value)
        )
    if publish_qids or publish_sids:
        await db.flush()

    new_comp = await create_composition(
        db,
        owner_type=owner_type,
        owner_id=owner_id,
        default_subject_id=source.default_subject_id,
        actor=actor,
        title=title or f"{source.title} 副本",
        description=source.description,
        folder_id=folder_id,
        numbering_enabled=bool(source.numbering_enabled),
    )

    if source.numbering_enabled or source.scoring_enabled or source.question_display:
        new_comp = await update_composition(
            db,
            comp=new_comp,
            actor=actor,
            expected_revision=new_comp.revision,
            numbering_enabled=source.numbering_enabled,
            scoring_enabled=source.scoring_enabled,
            question_display=source.question_display,
        )

    if kept_nodes:
        def _clone(n: CompositionNode) -> CompositionNode:
            return CompositionNode(
                id=id_map[n.id],
                composition_id=new_comp.id,
                parent_id=id_map.get(n.parent_id),
                slot=n.slot,
                position=n.position,
                node_kind=n.node_kind,
                node_type=n.node_type,
                content=n.content,
                props=n.props,
                schema_version=n.schema_version,
                question_id=n.question_id,
                question_revision=n.question_revision,
                content_locally_modified=bool(n.content_locally_modified),
                stimulus_id=n.stimulus_id,
                stimulus_revision=n.stimulus_revision,
                source_question_node_id=id_map.get(n.source_question_node_id),
                anchor_before_node_id=id_map.get(n.anchor_before_node_id),
                created_by=actor.id,
                updated_by=actor.id,
            )

        roots = [n for n in kept_nodes if n.parent_id is None]
        children = [n for n in kept_nodes if n.parent_id is not None]
        db.add_all(_clone(n) for n in roots)
        await db.flush()
        db.add_all(_clone(n) for n in children)
        await db.flush()
        await composition_authz.replace_node_sources(db, new_comp.id, new_facts)
        await media_refs.sync_composition_refs(db, new_comp.id)

    await _add_event(
        db,
        composition_id=new_comp.id,
        composition_revision=new_comp.revision,
        event_type="duplicated",
        summary=f"Duplicated from composition #{source.id}",
        actor_id=actor.id,
        payload={
            "source_composition_id": source.id,
            "source_owner_type": source.owner_type,
            "source_owner_id": source.owner_id,
        },
    )
    await db.commit()
    refreshed = await crud_composition.composition.get_by_id(db, composition_id=new_comp.id)
    assert refreshed is not None
    return refreshed


async def _guarded_write(
    db: AsyncSession,
    *,
    composition_id: int,
    expected_revision: int,
    values: dict,
    require_deleted: Optional[bool] = None,
) -> int:
    """乐观锁条件 UPDATE:仅当 revision 匹配(且删除态符合要求)时生效并自增 revision。

    返回新的 revision;若无行被更新(并发或删除态不符)抛 409。
    """
    stmt = (
        update(Composition)
        .where(
            Composition.id == composition_id,
            Composition.revision == expected_revision,
        )
        .values(**values, revision=Composition.revision + 1)
    )
    if require_deleted is True:
        stmt = stmt.where(Composition.deleted_at.is_not(None))
    elif require_deleted is False:
        stmt = stmt.where(Composition.deleted_at.is_(None))
    result = await db.execute(stmt)
    if result.rowcount == 0:
        raise _conflict("Composition revision mismatch", ErrorCode.COMPOSITION_REVISION_MISMATCH)
    return expected_revision + 1


async def update_composition(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
    expected_revision: int,
    title: Optional[str] = None,
    description: Optional[str] = None,
    status_value: Optional[str] = None,
    default_subject_id: Optional[int] = None,
    default_subject_id_provided: bool = False,
    folder_id: Optional[int] = None,
    folder_id_provided: bool = False,
    numbering_enabled: Optional[bool] = None,
    scoring_enabled: Optional[bool] = None,
    question_display: Optional[Dict[str, bool]] = None,
) -> Composition:
    values: dict = {"updated_by": actor.id, "updated_at": datetime.utcnow()}
    moved = False
    if title is not None:
        values["title"] = title
    if description is not None:
        values["description"] = description
    if status_value is not None:
        values["status"] = status_value
    if default_subject_id_provided:
        values["default_subject_id"] = default_subject_id
    if numbering_enabled is not None:
        values["numbering_enabled"] = numbering_enabled
    # 赋分依赖题号:开启赋分要求(生效后的)题号为真;题号被关闭时级联关闭赋分。
    effective_numbering = numbering_enabled if numbering_enabled is not None else comp.numbering_enabled
    if scoring_enabled:
        if not effective_numbering:
            raise _bad_request(
                "scoring_enabled requires numbering_enabled", ErrorCode.COMPOSITION_SCORING_REQUIRES_NUMBERING
            )
        values["scoring_enabled"] = True
    elif scoring_enabled is False:
        values["scoring_enabled"] = False
    elif not effective_numbering and comp.scoring_enabled:
        values["scoring_enabled"] = False
    if question_display is not None:
        values["question_display"] = {
            k: bool(question_display.get(k, False)) for k in ANSWER_FIELD_KEYS
        }
    if folder_id_provided:
        if folder_id is not None:
            await _validate_folder_ref(
                db,
                folder_id=folder_id,
                owner_type=comp.owner_type,
                owner_id=comp.owner_id,
            )
        moved = folder_id != comp.folder_id
        values["folder_id"] = folder_id

    new_revision = await _guarded_write(
        db,
        composition_id=comp.id,
        expected_revision=expected_revision,
        values=values,
        require_deleted=False,
    )
    await _add_event(
        db,
        composition_id=comp.id,
        composition_revision=new_revision,
        event_type="moved" if moved else "updated",
        summary=(
            f"Moved composition to folder {folder_id}" if moved else "Updated composition metadata"
        ),
        actor_id=actor.id,
    )
    await db.commit()
    refreshed = await crud_composition.composition.get_by_id(db, composition_id=comp.id)
    assert refreshed is not None
    return refreshed


async def delete_composition(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
    expected_revision: int,
) -> None:
    new_revision = await _guarded_write(
        db,
        composition_id=comp.id,
        expected_revision=expected_revision,
        values={
            "deleted_at": datetime.utcnow(),
            "updated_by": actor.id,
            "updated_at": datetime.utcnow(),
        },
        require_deleted=False,
    )
    await _add_event(
        db,
        composition_id=comp.id,
        composition_revision=new_revision,
        event_type="deleted",
        summary="Deleted composition",
        actor_id=actor.id,
    )
    await db.commit()


async def restore_composition(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
    expected_revision: int,
) -> Composition:
    # W1: 恢复软删除组稿前重新校验不变量 I
    audience = await composition_authz.compute_audience(
        db, owner_type=comp.owner_type, owner_id=comp.owner_id, composition_id=comp.id
    )
    facts = await composition_authz.load_composition_source_facts(db, comp.id)
    await composition_authz.check_invariant_i(
        db, actor=actor, audience=audience, sources=facts, composition_id=comp.id
    )

    new_revision = await _guarded_write(
        db,
        composition_id=comp.id,
        expected_revision=expected_revision,
        values={
            "deleted_at": None,
            "updated_by": actor.id,
            "updated_at": datetime.utcnow(),
        },
        require_deleted=True,
    )
    await _add_event(
        db,
        composition_id=comp.id,
        composition_revision=new_revision,
        event_type="restored",
        summary="Restored composition",
        actor_id=actor.id,
    )
    await db.commit()
    refreshed = await crud_composition.composition.get_by_id(db, composition_id=comp.id)
    assert refreshed is not None
    return refreshed


# --------------------------------------------------------------------------- #
# 跨空间:私有内容检查 / 移动到共享
# --------------------------------------------------------------------------- #
_PRIVATE_PREVIEW_LEN = 60


def _plain_preview(raw: Any) -> str:
    from app.services.question_content_converter import rich_doc_to_plain_text

    try:
        text = " ".join(rich_doc_to_plain_text(parse_json_field(raw)).split())
    except Exception:  # noqa: BLE001 - 预览失败只影响展示
        text = ""
    return text if len(text) <= _PRIVATE_PREVIEW_LEN else text[:_PRIVATE_PREVIEW_LEN] + "…"


async def _referenced_source_ids(
    db: AsyncSession, *, comp: Composition, include_versions: bool
) -> tuple[set[int], set[int]]:
    """稿件当前节点(及可选的全部版本快照)引用的题目 id 与材料 id。"""
    question_ids: set[int] = set()
    stimulus_ids: set[int] = set()
    for node in await crud_composition.composition.list_nodes(db, composition_id=comp.id):
        if node.question_id is not None:
            question_ids.add(node.question_id)
        if node.stimulus_id is not None:
            stimulus_ids.add(node.stimulus_id)
    if include_versions:
        snapshots = await db.scalars(
            select(CompositionVersion.snapshot).where(CompositionVersion.composition_id == comp.id)
        )
        for snapshot in snapshots.all():
            for snap_node in (snapshot or {}).get("nodes") or []:
                if isinstance(snap_node.get("question_id"), int):
                    question_ids.add(snap_node["question_id"])
                if isinstance(snap_node.get("stimulus_id"), int):
                    stimulus_ids.add(snap_node["stimulus_id"])
    return question_ids, stimulus_ids


async def transfer_composition(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
    expected_revision: int,
    target_owner_type: str,
    target_owner_id: int,
    target_folder_id: Optional[int] = None,
    publish_private: bool = False,
) -> Composition:
    """转移组稿归属(个人↔团队、团队↔团队、移交他人),受 W2 与不变量 I 约束。

    - 要求操作人是原组稿 owner 且对目标归属有写权限;
    - 校验/重置 folder_id 确保与目标归属一致;
    - publish_private=True 时,仅对草稿节点中由本人创建的私有题/材料一键公开并同步新依赖记录;
      若历史定稿版本中含私有来源,仍按严格策略拒绝(422),由用户删除版本或复制为新稿。
    """
    if comp.deleted_at is not None:
        raise _conflict("Cannot transfer a deleted composition", ErrorCode.COMPOSITION_MOVE_DELETED)
    if comp.revision != expected_revision:
        raise _conflict("Composition revision mismatch", ErrorCode.COMPOSITION_REVISION_MISMATCH)

    async with composition_authz.write_transaction(db):
        lock_tids = []
        if comp.owner_type == OwnerType.TEAM.value:
            lock_tids.append(comp.owner_id)
        if target_owner_type == OwnerType.TEAM.value:
            lock_tids.append(target_owner_id)
        await composition_authz.lock_teams_for_update(db, lock_tids)

        await composition_authz.require_target_owner_write(db, actor, target_owner_type, target_owner_id)
        if target_folder_id is not None:
            await _validate_folder_ref(
                db,
                folder_id=target_folder_id,
                owner_type=target_owner_type,
                owner_id=target_owner_id,
            )

        # 若 publish_private=True,将草稿中本人创建的私有题/材料一键公开并刷新草稿依赖记录
        if publish_private:
            node_facts = await composition_authz.load_composition_source_facts(
                db, comp.id, exclude_holder_type="version"
            )
            qids = {
                f.source_id for f in node_facts
                if f.source_type == "question" and f.is_restricted
                and (actor.is_superuser or f.restricted_to_user_id == actor.id)
            }
            sids = {
                f.source_id for f in node_facts
                if f.source_type == "stimulus" and f.is_restricted
                and (actor.is_superuser or f.restricted_to_user_id == actor.id)
            }
            if qids:
                await db.execute(
                    update(Question)
                    .where(Question.id.in_(qids))
                    .values(visibility=QuestionVisibility.PUBLIC.value)
                )
            if sids:
                await db.execute(
                    update(Stimulus)
                    .where(Stimulus.id.in_(sids))
                    .values(visibility=QuestionVisibility.PUBLIC.value)
                )
            if qids or sids:
                await db.flush()
                nodes = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
                refreshed_facts = await composition_authz.build_node_source_facts(db, nodes)
                await composition_authz.replace_node_sources(db, comp.id, refreshed_facts)
                await db.flush()

        # W2: 用新归属受众校验全部依赖(含历史定稿版本)
        target_audience = await composition_authz.compute_audience(
            db,
            owner_type=target_owner_type,
            owner_id=target_owner_id,
            composition_id=comp.id,
        )
        all_facts = await composition_authz.load_composition_source_facts(db, comp.id)
        await composition_authz.check_invariant_i(
            db,
            actor=actor,
            audience=target_audience,
            sources=all_facts,
            composition_id=comp.id,
        )

        from_owner = {"owner_type": comp.owner_type, "owner_id": comp.owner_id}
        new_revision = await _guarded_write(
            db,
            composition_id=comp.id,
            expected_revision=expected_revision,
            values={
                "owner_type": target_owner_type,
                "owner_id": target_owner_id,
                "folder_id": target_folder_id,
                "updated_by": actor.id,
                "updated_at": datetime.utcnow(),
            },
            require_deleted=False,
        )
        await _add_event(
            db,
            composition_id=comp.id,
            composition_revision=new_revision,
            event_type="transferred",
            summary=f"Transferred composition to {target_owner_type}:{target_owner_id}",
            actor_id=actor.id,
            payload={
                "from": from_owner,
                "to": {"owner_type": target_owner_type, "owner_id": target_owner_id},
                "folder_id": target_folder_id,
            },
        )
        await log_activity(
            db,
            user_id=actor.id,
            action="composition.transfer",
            resource_type="composition",
            resource_id=comp.id,
            details={
                "from": from_owner,
                "to": {"owner_type": target_owner_type, "owner_id": target_owner_id},
            },
        )
        await db.commit()
        refreshed = await crud_composition.composition.get_by_id(db, composition_id=comp.id)
        assert refreshed is not None
        return refreshed


async def delete_version(
    db: AsyncSession,
    *,
    comp: Composition,
    version_no: int,
    actor: User,
) -> None:
    """删除指定定稿版本(仅 owner 可操作,连带清理版本依赖记录与媒体引用)。"""
    version = await crud_composition.composition.get_version(
        db, composition_id=comp.id, version_no=version_no
    )
    if version is None:
        raise _not_found("Version", ErrorCode.COMPOSITION_VERSION_NOT_FOUND)

    await db.execute(
        delete(CompositionSource).where(
            CompositionSource.composition_id == comp.id,
            CompositionSource.holder_type == "version",
            CompositionSource.holder_id == str(version.id),
        )
    )
    await media_refs.sync_version_refs(db, version.id, {})
    await db.delete(version)
    await _add_event(
        db,
        composition_id=comp.id,
        composition_revision=comp.revision,
        event_type="version_deleted",
        summary=f"Deleted version {version_no}",
        actor_id=actor.id,
        target_type="version",
        target_id=str(version_no),
    )
    await db.commit()


async def list_grants(db: AsyncSession, *, comp: Composition) -> List[Dict[str, Any]]:
    """列出单份组稿的全部协作者授权(附带用户名或团队名)。"""
    grants = (
        await db.execute(
            select(CompositionGrant)
            .where(CompositionGrant.composition_id == comp.id)
            .order_by(CompositionGrant.id.asc())
        )
    ).scalars().all()
    if not grants:
        return []

    user_ids = [g.principal_id for g in grants if g.principal_type == OwnerType.USER.value]
    team_ids = [g.principal_id for g in grants if g.principal_type == OwnerType.TEAM.value]
    user_names: Dict[int, str] = {}
    if user_ids:
        urows = (
            await db.execute(select(User.id, User.full_name, User.username).where(User.id.in_(user_ids)))
        ).all()
        user_names = {int(uid): (fn or un) for uid, fn, un in urows}
    team_names: Dict[int, str] = {}
    if team_ids:
        trows = (
            await db.execute(select(Team.id, Team.name).where(Team.id.in_(team_ids)))
        ).all()
        team_names = {int(tid): name for tid, name in trows}

    return [
        {
            "id": g.id,
            "composition_id": g.composition_id,
            "principal_type": g.principal_type,
            "principal_id": g.principal_id,
            "principal_name": (
                user_names.get(g.principal_id)
                if g.principal_type == OwnerType.USER.value
                else team_names.get(g.principal_id)
            ),
            "role": g.role,
            "created_by": g.created_by,
            "created_at": g.created_at,
        }
        for g in grants
    ]


async def upsert_grant(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
    principal_type: str,
    principal_id: int,
    role: str,
) -> Dict[str, Any]:
    """添加或更新单份组稿协作者授权(仅 owner,禁止向停用用户/软删除团队授权,受 W2 约束)。"""
    async with composition_authz.write_transaction(db):
        lock_tids = []
        if comp.owner_type == OwnerType.TEAM.value:
            lock_tids.append(comp.owner_id)
        if principal_type == OwnerType.TEAM.value:
            lock_tids.append(principal_id)
        await composition_authz.lock_teams_for_update(db, lock_tids)

        principal_name = ""
        if principal_type == OwnerType.USER.value:
            target_user = await db.get(User, principal_id)
            if target_user is None or not target_user.is_active:
                raise _bad_request(
                    "Target user not found or inactive",
                    ErrorCode.COMPOSITION_GRANT_PRINCIPAL_INVALID,
                )
            principal_name = target_user.full_name or target_user.username
        elif principal_type == OwnerType.TEAM.value:
            target_team = (
                await db.execute(
                    select(Team).where(Team.id == principal_id, Team.deleted_at.is_(None))
                )
            ).scalar_one_or_none()
            if target_team is None:
                raise _bad_request(
                    "Target team not found or deleted",
                    ErrorCode.COMPOSITION_GRANT_PRINCIPAL_INVALID,
                )
            principal_name = target_team.name
        else:
            raise _bad_request("Invalid principal_type", ErrorCode.COMPOSITION_GRANT_PRINCIPAL_INVALID)

        # W2: 计算加入该协作者后的受众并校验不变量 I
        new_audience = await composition_authz.compute_audience(
            db,
            owner_type=comp.owner_type,
            owner_id=comp.owner_id,
            composition_id=comp.id,
            extra_user_ids=[principal_id] if principal_type == OwnerType.USER.value else (),
            extra_team_ids=[principal_id] if principal_type == OwnerType.TEAM.value else (),
        )
        facts = await composition_authz.load_composition_source_facts(db, comp.id)
        await composition_authz.check_invariant_i(
            db, actor=actor, audience=new_audience, sources=facts, composition_id=comp.id
        )

        existing = (
            await db.execute(
                select(CompositionGrant).where(
                    CompositionGrant.composition_id == comp.id,
                    CompositionGrant.principal_type == principal_type,
                    CompositionGrant.principal_id == principal_id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.role = role
            grant = existing
        else:
            grant = CompositionGrant(
                composition_id=comp.id,
                principal_type=principal_type,
                principal_id=principal_id,
                role=role,
                created_by=actor.id,
                created_at=datetime.utcnow(),
            )
            db.add(grant)

        # 授权变更同步递增组稿 revision
        comp.revision = (comp.revision or 1) + 1
        comp.updated_at = datetime.utcnow()
        comp.updated_by = actor.id
        await db.flush()
        await log_activity(
            db,
            user_id=actor.id,
            action="composition.grant_upsert",
            resource_type="composition",
            resource_id=comp.id,
            details={
                "principal_type": principal_type,
                "principal_id": principal_id,
                "role": role,
            },
        )
        await db.commit()
        await db.refresh(grant)
        return {
            "id": grant.id,
            "composition_id": grant.composition_id,
            "principal_type": grant.principal_type,
            "principal_id": grant.principal_id,
            "principal_name": principal_name,
            "role": grant.role,
            "created_by": grant.created_by,
            "created_at": grant.created_at,
        }


async def delete_grant(
    db: AsyncSession, *, comp: Composition, grant_id: int, actor: User
) -> None:
    """撤销单份组稿的协作者授权。"""
    grant = (
        await db.execute(
            select(CompositionGrant).where(
                CompositionGrant.id == grant_id,
                CompositionGrant.composition_id == comp.id,
            )
        )
    ).scalar_one_or_none()
    if grant is None:
        raise _not_found("Grant", ErrorCode.COMPOSITION_GRANT_NOT_FOUND)
    details = {
        "principal_type": grant.principal_type,
        "principal_id": grant.principal_id,
        "role": grant.role,
    }
    await db.delete(grant)
    comp.revision = (comp.revision or 1) + 1
    comp.updated_at = datetime.utcnow()
    comp.updated_by = actor.id
    await log_activity(
        db,
        user_id=actor.id,
        action="composition.grant_delete",
        resource_type="composition",
        resource_id=comp.id,
        details=details,
    )
    await db.commit()


# --------------------------------------------------------------------------- #
# 题目内容快照(冻结)
# --------------------------------------------------------------------------- #
def _build_question_content_snapshot(question: Question) -> Dict[str, Any]:
    """把实时题目冻结为 question 节点的内容快照(不含 id/revision)。"""
    q_type = question.q_type.value if isinstance(question.q_type, QuestionType) else question.q_type
    snapshot = QuestionContentSnapshot(
        content_schema_version=int(question.content_schema_version or 0),
        q_type=q_type,
        content=parse_json_field(question.content),
        options=question.options,
        answer=parse_json_field(question.answer),
        thinking=parse_json_field(question.thinking),
        analysis=parse_json_field(question.analysis),
        summary=parse_json_field(question.summary),
        difficulty=int(question.difficulty) if question.difficulty is not None else 1,
        source=question.source,
    )
    return snapshot.model_dump()


def _answer_slot_ids(content: Any) -> List[str]:
    answer = (parse_json_field(content) or {}).get("answer") or {}
    return [
        slot.get("id") for slot in (answer.get("slots") or [])
        if isinstance(slot, dict) and slot.get("id")
    ]


def _is_option_matching(content: Any) -> bool:
    return (parse_json_field(content) or {}).get("q_type") == QuestionType.OPTION_MATCHING.value


def _check_question_props(node_id: str, props: Optional[Dict[str, Any]], content: Any) -> None:
    """按冻结题型校验 props:选项匹配题按空位编号/赋分,其他题型不得带 slots。"""
    if not props:
        return
    if _is_option_matching(content):
        if "number" in props or "score" in props:
            raise _bad_request(
                f"question node {node_id}: option_matching questions use props.slots, not number/score"
            )
        unknown = set(props.get("slots") or {}) - set(_answer_slot_ids(content))
        if unknown:
            raise _bad_request(
                f"question node {node_id}: props.slots has unknown slot ids {sorted(unknown)}"
            )
    elif "slots" in props:
        raise _bad_request(
            f"question node {node_id}: props.slots is only valid on option_matching questions"
        )


def _reconcile_question_props(
    props: Optional[Dict[str, Any]], content: Any
) -> Optional[Dict[str, Any]]:
    """刷新快照后按新题型收敛 props,丢弃不再适用的题号/分值;新增空位不自动编号。"""
    if not props:
        return props
    cleaned = dict(props)
    if _is_option_matching(content):
        cleaned.pop("number", None)
        cleaned.pop("score", None)
        slot_ids = set(_answer_slot_ids(content))
        slots = {key: value for key, value in (cleaned.get("slots") or {}).items() if key in slot_ids}
        if slots:
            cleaned["slots"] = slots
        else:
            cleaned.pop("slots", None)
    else:
        cleaned.pop("slots", None)
    return cleaned or None


def _validation_reason(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        errors = exc.errors()
        if errors:
            first = errors[0]
            loc = ".".join(str(part) for part in first.get("loc") or ())
            msg = str(first.get("msg") or "")
            return f"{loc}: {msg}" if loc else msg
    return str(exc)


def _validate_local_question_content(
    raw: Dict[str, Any], *, frozen: Any, node_id: str
) -> Dict[str, Any]:
    """校验本稿内修改的题目副本:结构与题库写入一致(按草稿标准),题型不可变。

    返回规范化后的 QuestionContentSnapshot dict;content_schema_version 沿用原副本。
    """
    frozen_doc = parse_json_field(frozen) or {}
    try:
        snapshot = QuestionContentSnapshot.model_validate(
            {
                **raw,
                "content_schema_version": frozen_doc.get(
                    "content_schema_version", raw.get("content_schema_version", 0)
                ),
            }
        )
    except ValidationError as exc:
        raise _unprocessable(
            f"question node {node_id}: invalid content",
            ErrorCode.COMPOSITION_QUESTION_CONTENT_INVALID,
            {"node": node_id, "reason": _validation_reason(exc)},
        ) from exc
    frozen_type = frozen_doc.get("q_type")
    if frozen_type and snapshot.q_type != frozen_type:
        raise _unprocessable(
            f"question node {node_id}: question type cannot change when editing locally",
            ErrorCode.COMPOSITION_QUESTION_TYPE_LOCKED,
            {"node": node_id},
        )
    try:
        validated = QuestionCreate(
            q_type=snapshot.q_type,
            status=QuestionStatus.DRAFT,
            content=snapshot.content,
            options=snapshot.options,
            answer=snapshot.answer,
            thinking=snapshot.thinking,
            analysis=snapshot.analysis,
            summary=snapshot.summary,
            difficulty=snapshot.difficulty,
            source=snapshot.source,
        )
    except (ValidationError, ValueError) as exc:
        raise _unprocessable(
            f"question node {node_id}: invalid content",
            ErrorCode.COMPOSITION_QUESTION_CONTENT_INVALID,
            {"node": node_id, "reason": _validation_reason(exc)},
        ) from exc
    q_type = validated.q_type.value if isinstance(validated.q_type, QuestionType) else validated.q_type
    return QuestionContentSnapshot(
        content_schema_version=snapshot.content_schema_version,
        q_type=q_type,
        content=validated.content,
        options=[o.model_dump() for o in validated.options] if validated.options else None,
        answer=validated.answer.model_dump() if validated.answer is not None else None,
        thinking=validated.thinking,
        analysis=validated.analysis,
        summary=validated.summary,
        difficulty=validated.difficulty,
        source=validated.source,
    ).model_dump()


def _actor_can_read_question(question: Question, actor: User) -> bool:
    """校验操作人本人当前能否读取该题(跨题库不限,但必须有该题库成员身份且公开或本人创建)。"""
    if actor.is_superuser:
        return True
    sids = permissions.accessible_subject_ids(actor)
    if sids is not None and question.subject_id not in sids:
        return False
    if question.visibility == QuestionVisibility.PRIVATE.value and question.created_by != actor.id:
        return False
    return True


def _actor_can_read_stimulus(stimulus: Stimulus, actor: User) -> bool:
    if actor.is_superuser:
        return True
    sids = permissions.accessible_subject_ids(actor)
    if sids is not None and stimulus.subject_id not in sids:
        return False
    if stimulus.visibility == QuestionVisibility.PRIVATE.value and stimulus.created_by != actor.id:
        return False
    return True


async def _load_scoped_question(
    db: AsyncSession,
    *,
    question_id: int,
    actor: User,
) -> Question:
    """校验 question 节点引用并返回实时题目(支持跨题库,受操作人可读性与后续 W1 约束)。"""
    result = await db.execute(
        select(Question).where(
            Question.id == question_id,
            Question.deleted_at.is_(None),
        )
    )
    question = result.scalars().first()
    if question is None or not _actor_can_read_question(question, actor):
        raise _unprocessable(
            f"question {question_id} not found or not readable",
            ErrorCode.COMPOSITION_QUESTION_UNAVAILABLE,
            {"question": question_id},
        )
    if question.stimulus_id is not None:
        raise _unprocessable(
            f"question {question_id} depends on stimulus {question.stimulus_id} "
            "and must be added inside a question_group node",
            ErrorCode.COMPOSITION_QUESTION_NEEDS_GROUP,
            {"question": question_id, "stimulus": question.stimulus_id},
        )
    return question


async def _load_scoped_stimulus(
    db: AsyncSession,
    *,
    stimulus_id: int,
    actor: User,
) -> Stimulus:
    stimulus = await db.scalar(
        select(Stimulus).where(Stimulus.id == stimulus_id, Stimulus.deleted_at.is_(None))
    )
    if stimulus is None or not _actor_can_read_stimulus(stimulus, actor):
        raise _unprocessable(
            f"stimulus {stimulus_id} not found or not readable",
            ErrorCode.COMPOSITION_STIMULUS_UNAVAILABLE,
            {"stimulus": stimulus_id},
        )
    return stimulus


async def _load_stimulus_members(
    db: AsyncSession,
    *,
    stimulus_id: int,
    question_ids: List[int],
    actor: User,
) -> Dict[int, Question]:
    """校验并返回要新冻结进材料题节点的实时小题(必须当前属于该材料且操作人可读)。"""
    if not question_ids:
        return {}
    result = await db.execute(
        select(Question).where(
            Question.id.in_(question_ids),
            Question.deleted_at.is_(None),
        )
    )
    questions = {question.id: question for question in result.scalars().all()}
    for question_id in question_ids:
        question = questions.get(question_id)
        if question is None or not _actor_can_read_question(question, actor):
            raise _unprocessable(
                f"question {question_id} not found or deleted",
                ErrorCode.COMPOSITION_QUESTION_UNAVAILABLE,
                {"question": question_id},
            )
        if question.stimulus_id != stimulus_id:
            raise _unprocessable(
                f"question {question_id} does not belong to stimulus {stimulus_id}"
            )
    return questions


# --------------------------------------------------------------------------- #
# CompositionNode 整体替换(AST 契约)
# --------------------------------------------------------------------------- #
def _default_answer_item_props() -> Dict[str, Any]:
    return {"included": True, "overrides": {key: None for key in ANSWER_FIELD_KEYS}}


def _validate_ast(items: List[CompositionNodeInput]) -> None:
    """全量内存校验 AST(不产生任何写入)。

    每个节点单体规则已由 schema 保证;这里补齐跨节点不变量:父存在且为同稿
    question_details module、reference source 指向同稿 root 层 question 节点、
    自定义节点 anchor 指向同 module 内 answer_item。
    """
    by_id = {it.id: it for it in items}
    children_by_parent: Dict[str, List[CompositionNodeInput]] = defaultdict(list)
    for it in items:
        if it.parent_id is not None:
            children_by_parent[it.parent_id].append(it)

    for it in items:
        if it.parent_id is not None:
            parent = by_id.get(it.parent_id)
            if parent is None:
                raise _bad_request(f"node {it.id} references a missing parent")
            if parent.node_type not in (NODE_TYPE_QUESTION_DETAILS, NODE_TYPE_QUESTION_GROUP):
                raise _bad_request(
                    f"node {it.id} parent must be a supported module"
                )
            allowed = (
                {NODE_TYPE_ANSWER_ITEM, NODE_TYPE_HEADING, NODE_TYPE_RICH_TEXT}
                if parent.node_type == NODE_TYPE_QUESTION_DETAILS
                else {
                    NODE_TYPE_QUESTION,
                    NODE_TYPE_ANSWER_SPACE,
                    NODE_TYPE_HEADING,
                    NODE_TYPE_RICH_TEXT,
                }
            )
            if it.node_type not in allowed:
                raise _bad_request(f"node {it.id} is not valid inside {parent.node_type}")
        if it.node_type == NODE_TYPE_ANSWER_ITEM:
            src = by_id.get(it.source_question_node_id)
            parent = by_id.get(src.parent_id) if src is not None and src.parent_id else None
            if (
                src is None
                or src.node_type != NODE_TYPE_QUESTION
                or (src.parent_id is not None and (
                    parent is None or parent.node_type != NODE_TYPE_QUESTION_GROUP
                ))
            ):
                raise _bad_request(
                    f"answer_item {it.id} source must point to an answerable question node"
                )
        if it.anchor_before_node_id is not None:
            target = by_id.get(it.anchor_before_node_id)
            anchor_parent = by_id.get(it.parent_id) if it.parent_id is not None else None
            # 锚点目标是所在 module 的“可排序主体”:详情模块为 answer_item,题组为小题。
            expected = (
                NODE_TYPE_QUESTION
                if anchor_parent is not None
                and anchor_parent.node_type == NODE_TYPE_QUESTION_GROUP
                else NODE_TYPE_ANSWER_ITEM
            )
            if (
                target is None
                or target.node_type != expected
                or target.parent_id != it.parent_id
            ):
                raise _bad_request(
                    f"node {it.id} anchor must point to a {expected} in the same module"
                )

    for parent_id, children in children_by_parent.items():
        parent = by_id[parent_id]
        if parent.node_type != NODE_TYPE_QUESTION_GROUP:
            continue
        previous_question_id: Optional[str] = None
        for child in children:
            # 自定义说明块由规范化统一重排,不参与作答区相邻性判定。
            if child.node_type in (NODE_TYPE_HEADING, NODE_TYPE_RICH_TEXT):
                continue
            if child.node_type == NODE_TYPE_QUESTION:
                previous_question_id = child.id
            elif child.source_question_node_id != previous_question_id:
                raise _bad_request(
                    f"answer_space {child.id} must immediately follow and reference its question"
                )
            else:
                previous_question_id = None


def _normalize_module_children(
    module: CompositionNodeInput,
    *,
    answerable_questions: List[tuple[Any, int]],
    module_root_index: int,
    children: List[CompositionNodeInput],
) -> List[Dict[str, Any]]:
    """按 module scope 规范化 question_details 的子节点顺序与 answer_item 集合。

        - scope=all → 整稿全部可作答 question(root + question_group child);
            scope=before → 所在 root module 位于当前 module 之前的。
    - 每个范围内 question 节点产出一条 answer_item(重复 question_id 因节点不同而各自保留)。
    - answer_item 相对顺序跟随正文(题序)。
    - 尽量复用客户端传入的 answer_item(按 source_question_node_id 顺序消费)以保留
      id / included / overrides;不足则服务端生成新 UUID + 默认 props。
    - 自定义 heading/rich_text 按 anchor_before_node_id 混排;未锚定者按其相对首个 answer_item
      的位置置顶(leading)或置尾(trailing),悬空锚点同此规则(保序)。

    返回子节点规范化描述列表(dict),position 由列表下标决定。
    """
    scope = (module.props or {}).get("scope")
    if scope == "all":
        scoped_questions = [question for question, _ in answerable_questions]
    else:  # before
        scoped_questions = [
            question for question, root_index in answerable_questions
            if root_index < module_root_index
        ]

    # 客户端 answer_item 按 source 分组,保留请求顺序以支持重复消费。
    client_ai_by_source: Dict[str, List[CompositionNodeInput]] = defaultdict(list)
    for child in children:
        if child.node_type == NODE_TYPE_ANSWER_ITEM:
            client_ai_by_source[child.source_question_node_id].append(child)

    answer_items: List[Dict[str, Any]] = []
    for q in scoped_questions:
        pool = client_ai_by_source.get(q.id)
        if pool:
            reused = pool.pop(0)
            answer_items.append(
                {
                    "id": reused.id,
                    "source_question_node_id": q.id,
                    "props": reused.props or _default_answer_item_props(),
                    "schema_version": reused.schema_version,
                }
            )
        else:
            answer_items.append(
                {
                    "id": str(uuid.uuid4()),
                    "source_question_node_id": q.id,
                    "props": _default_answer_item_props(),
                    "schema_version": 1,
                }
            )

    final_ai_ids = {ai["id"] for ai in answer_items}
    # 未锚定的自定义节点:位于首个 answer_item 之前 → 置顶(leading),之后 → 置尾(trailing)。
    anchored: Dict[str, List[CompositionNodeInput]] = defaultdict(list)
    leading: List[CompositionNodeInput] = []
    trailing: List[CompositionNodeInput] = []
    seen_answer_item = False
    for c in children:
        if c.node_type == NODE_TYPE_ANSWER_ITEM:
            seen_answer_item = True
            continue
        if c.node_type not in (NODE_TYPE_HEADING, NODE_TYPE_RICH_TEXT):
            continue
        if c.anchor_before_node_id in final_ai_ids:
            anchored[c.anchor_before_node_id].append(c)
        elif not seen_answer_item:
            leading.append(c)
        else:
            trailing.append(c)

    ordered: List[Dict[str, Any]] = []
    for c in leading:
        ordered.append({"kind": "custom", "item": c})
    for ai in answer_items:
        for c in anchored.get(ai["id"], []):
            ordered.append({"kind": "custom", "item": c})
        ordered.append({"kind": "answer_item", **ai})
    for c in trailing:
        ordered.append({"kind": "custom", "item": c})
    return ordered


def _normalize_question_group_children(
    children: List[CompositionNodeInput],
    questions: List[CompositionNodeInput],
) -> List[Dict[str, Any]]:
    """规范化 question_group 子节点顺序,使版面结构与相邻性不变量由服务端保证。

    - 小题顺序由调用方决定(新节点按材料顺序,既有节点已校验未重排)。
    - 作答区按 source_question_node_id 紧跟其小题,与客户端传入位置无关。
    - 自定义 heading/rich_text 按 anchor_before_node_id 排在目标小题之前;
      未锚定者按其相对首道小题的位置置顶(材料之后、首题之前)或置尾,悬空锚点同此规则。

    返回子节点规范化描述列表(dict),position 由列表下标决定。
    """
    question_ids = {c.id for c in questions}
    answer_space_by_source = {
        c.source_question_node_id: c
        for c in children
        if c.node_type == NODE_TYPE_ANSWER_SPACE
    }

    anchored: Dict[str, List[CompositionNodeInput]] = defaultdict(list)
    leading: List[CompositionNodeInput] = []
    trailing: List[CompositionNodeInput] = []
    seen_question = False
    for c in children:
        if c.node_type == NODE_TYPE_QUESTION:
            seen_question = True
            continue
        if c.node_type not in (NODE_TYPE_HEADING, NODE_TYPE_RICH_TEXT):
            continue
        if c.anchor_before_node_id in question_ids:
            anchored[c.anchor_before_node_id].append(c)
        elif not seen_question:
            leading.append(c)
        else:
            trailing.append(c)

    ordered: List[Dict[str, Any]] = []
    for c in leading:
        ordered.append({"kind": "custom", "item": c})
    for q in questions:
        for c in anchored.get(q.id, []):
            ordered.append({"kind": "custom", "item": c})
        ordered.append({"kind": "question", "item": q})
        space = answer_space_by_source.get(q.id)
        if space is not None:
            ordered.append({"kind": "answer_space", "item": space})
    for c in trailing:
        ordered.append({"kind": "custom", "item": c})
    return ordered


async def replace_nodes(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
    expected_revision: int,
    batch_id: Optional[str],
    items: List[CompositionNodeInput],
    commit: bool = True,
) -> tuple[int, List[CompositionNode]]:
    """一次事务内整体替换 composition 的节点 AST。

    流程:全量内存校验 → 冻结 question 快照 → 乐观锁自增 revision → 删旧建新
    (root 先、module 子后,满足自引用 FK)→ 规范化 module 的 answer_item → 写事件。
    任何校验失败不产生部分更改;组稿乐观锁冲突 409。
    """
    # 1) 全量 AST 校验(纯内存)。
    _validate_ast(items)

    existing = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    existing_by_id = {n.id: n for n in existing}

    children_by_parent: Dict[str, List[CompositionNodeInput]] = defaultdict(list)
    for it in items:
        if it.parent_id is not None:
            children_by_parent[it.parent_id].append(it)

    group_plan: Dict[str, Dict[str, Any]] = {}
    for it in items:
        if it.node_type != NODE_TYPE_QUESTION_GROUP:
            continue
        assert it.stimulus_id is not None
        previous = existing_by_id.get(it.id)
        requested_children = children_by_parent.get(it.id, [])
        requested_questions = [
            node for node in requested_children if node.node_type == NODE_TYPE_QUESTION
        ]
        if not requested_questions:
            raise _bad_request("a question_group node requires at least one question")
        requested_question_ids = [node.question_id for node in requested_questions]
        if len(set(requested_question_ids)) != len(requested_question_ids):
            raise _bad_request("a question_group node must not repeat a question")

        is_existing = previous is not None and previous.node_type == NODE_TYPE_QUESTION_GROUP
        pinned: Dict[str, CompositionNode] = {}
        stimulus: Optional[Stimulus] = None
        if is_existing:
            if previous.stimulus_id != it.stimulus_id:
                raise _bad_request("an existing question_group node cannot change its stimulus")
            previous_questions = sorted(
                (
                    node for node in existing
                    if node.parent_id == it.id and node.node_type == NODE_TYPE_QUESTION
                ),
                key=lambda node: node.position,
            )
            previous_rank = {node.id: index for index, node in enumerate(previous_questions)}
            previous_by_id = {node.id: node for node in previous_questions}
            for node in requested_questions:
                kept = previous_by_id.get(node.id)
                if kept is None:
                    continue
                if kept.question_id != node.question_id:
                    raise _bad_request(
                        f"question node {node.id} cannot change its question inside a question_group"
                    )
                pinned[node.id] = kept
            kept_ranks = [previous_rank[node.id] for node in requested_questions if node.id in pinned]
            if kept_ranks != sorted(kept_ranks):
                raise _bad_request(
                    "an existing question_group node cannot reorder its questions"
                )
        else:
            stimulus = await _load_scoped_stimulus(
                db,
                stimulus_id=it.stimulus_id,
                actor=actor,
            )
        fresh = await _load_stimulus_members(
            db,
            stimulus_id=it.stimulus_id,
            question_ids=[node.question_id for node in requested_questions if node.id not in pinned],
            actor=actor,
        )
        ordered_questions = (
            requested_questions
            if is_existing
            else sorted(
                requested_questions,
                key=lambda node: fresh[node.question_id].stimulus_position or 0,
            )
        )
        group_plan[it.id] = {
            "previous": previous if is_existing else None,
            "stimulus": stimulus,
            "pinned": pinned,
            "fresh": fresh,
            "questions": ordered_questions,
            "children": requested_children,
        }

    # 2) 冻结 question 快照计划 (revision, content, locally_modified):
    #    新建 / question_id 变化 → 读实时题目;否则保留 DB 快照。
    #    客户端带本地副本(content_locally_modified + content)时,校验后以本地副本为准。
    question_plan: Dict[str, tuple[Optional[int], Any, bool]] = {}

    def _apply_local(
        it: CompositionNodeInput, revision: Optional[int], frozen: Any, flag: bool
    ) -> tuple[Optional[int], Any, bool]:
        if it.content_locally_modified and it.content is not None:
            local = _validate_local_question_content(it.content, frozen=frozen, node_id=it.id)
            return revision, local, True
        return revision, frozen, flag

    for it in items:
        if it.node_type != NODE_TYPE_QUESTION:
            continue
        assert it.question_id is not None  # schema 已保证
        if it.parent_id is None:
            prev = existing_by_id.get(it.id)
            if (
                prev is not None
                and prev.node_type == NODE_TYPE_QUESTION
                and prev.question_id == it.question_id
                and prev.content is not None
            ):
                question_plan[it.id] = _apply_local(
                    it, prev.question_revision, prev.content,
                    bool(prev.content_locally_modified),
                )
            else:
                question = await _load_scoped_question(
                    db, question_id=it.question_id, actor=actor,
                )
                question_plan[it.id] = _apply_local(
                    it, int(question.content_revision or 1),
                    _build_question_content_snapshot(question), False,
                )
        else:
            parent_plan = group_plan[it.parent_id]
            kept = parent_plan["pinned"].get(it.id)
            if kept is not None:
                question_plan[it.id] = _apply_local(
                    it, kept.question_revision, kept.content,
                    bool(kept.content_locally_modified),
                )
            else:
                question = parent_plan["fresh"][it.question_id]
                question_plan[it.id] = _apply_local(
                    it, int(question.content_revision or 1),
                    _build_question_content_snapshot(question), False,
                )

    question_props: Dict[str, Optional[Dict[str, Any]]] = {}
    for it in items:
        if it.node_type != NODE_TYPE_QUESTION:
            continue
        _, frozen, local = question_plan[it.id]
        props = it.props
        if local and it.content is not None:
            # 本地副本可能改动选项匹配题的空位:收敛 props 而不是拒绝。
            props = _reconcile_question_props(props, frozen)
        if props:
            _check_question_props(it.id, props, frozen)
        question_props[it.id] = props

    # 3) 乐观锁:先条件自增 revision;冲突则 409 且此时尚未改动任何节点。
    new_revision = await _guarded_write(
        db,
        composition_id=comp.id,
        expected_revision=expected_revision,
        values={"updated_by": actor.id, "updated_at": datetime.utcnow()},
        require_deleted=False,
    )

    # 4) 计算新 AST 布局。
    root_items = [it for it in items if it.parent_id is None]
    root_index_by_id = {it.id: idx for idx, it in enumerate(root_items)}
    def _new_node(**kwargs: Any) -> CompositionNode:
        return CompositionNode(
            composition_id=comp.id,
            created_by=actor.id,
            updated_by=actor.id,
            **kwargs,
        )

    root_nodes: List[CompositionNode] = []
    child_nodes: List[CompositionNode] = []

    for root_idx, it in enumerate(root_items):
        if it.node_type == NODE_TYPE_QUESTION:
            revision, content, locally_modified = question_plan[it.id]
            root_nodes.append(
                _new_node(
                    id=it.id,
                    parent_id=None,
                    slot=None,
                    position=root_idx,
                    node_kind=CompositionNodeKind.BLOCK,
                    node_type=NODE_TYPE_QUESTION,
                    content=content,
                    props=question_props[it.id],
                    schema_version=it.schema_version,
                    question_id=it.question_id,
                    question_revision=revision,
                    content_locally_modified=locally_modified,
                )
            )
        elif it.node_type == NODE_TYPE_QUESTION_GROUP:
            plan = group_plan[it.id]
            previous = plan["previous"]
            stimulus = plan["stimulus"]
            root_nodes.append(
                _new_node(
                    id=it.id,
                    parent_id=None,
                    slot=None,
                    position=root_idx,
                    node_kind=CompositionNodeKind.MODULE,
                    node_type=NODE_TYPE_QUESTION_GROUP,
                    content=(
                        previous.content
                        if previous is not None
                        else parse_json_field(stimulus.content)
                    ),
                    props=None,
                    schema_version=it.schema_version,
                    stimulus_id=it.stimulus_id,
                    stimulus_revision=(
                        previous.stimulus_revision
                        if previous is not None
                        else int(stimulus.content_revision or 1)
                    ),
                )
            )
        else:
            root_nodes.append(
                _new_node(
                    id=it.id,
                    parent_id=None,
                    slot=None,
                    position=root_idx,
                    node_kind=it.node_kind,
                    node_type=it.node_type,
                    content=it.content,
                    props=it.props,
                    schema_version=it.schema_version,
                )
            )

    for it in root_items:
        if it.node_type != NODE_TYPE_QUESTION_GROUP:
            continue
        plan = group_plan[it.id]
        for pos, entry in enumerate(
            _normalize_question_group_children(plan["children"], plan["questions"])
        ):
            child = entry["item"]
            if entry["kind"] == "question":
                revision, content, locally_modified = question_plan[child.id]
                child_nodes.append(
                    _new_node(
                        id=child.id,
                        parent_id=it.id,
                        slot=BODY_SLOT,
                        position=pos,
                        node_kind=CompositionNodeKind.BLOCK,
                        node_type=NODE_TYPE_QUESTION,
                        content=content,
                        props=question_props.get(child.id, child.props),
                        schema_version=child.schema_version,
                        question_id=child.question_id,
                        question_revision=revision,
                        content_locally_modified=locally_modified,
                    )
                )
            elif entry["kind"] == "answer_space":
                child_nodes.append(
                    _new_node(
                        id=child.id,
                        parent_id=it.id,
                        slot=BODY_SLOT,
                        position=pos,
                        node_kind=CompositionNodeKind.BLOCK,
                        node_type=NODE_TYPE_ANSWER_SPACE,
                        content=None,
                        props=child.props,
                        schema_version=child.schema_version,
                        source_question_node_id=child.source_question_node_id,
                    )
                )
            else:
                child_nodes.append(
                    _new_node(
                        id=child.id,
                        parent_id=it.id,
                        slot=BODY_SLOT,
                        position=pos,
                        node_kind=child.node_kind,
                        node_type=child.node_type,
                        content=child.content,
                        props=child.props,
                        schema_version=child.schema_version,
                        anchor_before_node_id=child.anchor_before_node_id,
                    )
                )

    answerable_questions: List[tuple[Any, int]] = []
    for root in root_nodes:
        if root.node_type == NODE_TYPE_QUESTION:
            answerable_questions.append((root, root.position))
        elif root.node_type == NODE_TYPE_QUESTION_GROUP:
            answerable_questions.extend(
                (child, root.position)
                for child in child_nodes
                if child.parent_id == root.id and child.node_type == NODE_TYPE_QUESTION
            )

    for it in root_items:
        if it.node_type != NODE_TYPE_QUESTION_DETAILS:
            continue
        ordered = _normalize_module_children(
            it,
            answerable_questions=answerable_questions,
            module_root_index=root_index_by_id[it.id],
            children=children_by_parent.get(it.id, []),
        )
        for pos, entry in enumerate(ordered):
            if entry["kind"] == "answer_item":
                child_nodes.append(
                    _new_node(
                        id=entry["id"],
                        parent_id=it.id,
                        slot=BODY_SLOT,
                        position=pos,
                        node_kind=CompositionNodeKind.REFERENCE,
                        node_type=NODE_TYPE_ANSWER_ITEM,
                        content=None,
                        props=entry["props"],
                        schema_version=entry["schema_version"],
                        source_question_node_id=entry["source_question_node_id"],
                    )
                )
            else:
                c = entry["item"]
                child_nodes.append(
                    _new_node(
                        id=c.id,
                        parent_id=it.id,
                        slot=BODY_SLOT,
                        position=pos,
                        node_kind=c.node_kind,
                        node_type=c.node_type,
                        content=c.content,
                        props=c.props,
                        schema_version=c.schema_version,
                        anchor_before_node_id=c.anchor_before_node_id,
                    )
                )

    # 5) 应用:detach 旧节点 → 删旧行(子先父后,防自引用 FK)→ 建新(root 先 flush、子后)。
    for n in existing:
        db.expunge(n)
    await db.execute(
        delete(CompositionNode).where(
            CompositionNode.composition_id == comp.id,
            CompositionNode.parent_id.is_not(None),
        )
    )
    await db.execute(
        delete(CompositionNode).where(
            CompositionNode.composition_id == comp.id,
            CompositionNode.parent_id.is_(None),
        )
    )
    # 5b) 计算并校验 W1 不变量 I,然后同步持久化 composition_sources 与媒体引用。
    all_new_nodes = root_nodes + child_nodes
    existing_facts = await composition_authz.load_composition_source_facts(
        db, comp.id, exclude_holder_type="version"
    )
    existing_by_holder = {
        (f.holder_id, f.source_type, f.source_id): f for f in existing_facts
    }
    # 沿用原节点的捕获时事实(未更换题目/材料且未新冻结内容的节点)
    preserved_ids = {
        n.id
        for n in all_new_nodes
        if n.id in existing_by_id
        and existing_by_id[n.id].question_id == n.question_id
        and existing_by_id[n.id].stimulus_id == n.stimulus_id
        and not n.content_locally_modified
        and existing_by_id[n.id].content == n.content
    }
    new_node_facts = await composition_authz.build_node_source_facts(
        db,
        all_new_nodes,
        existing_by_holder=existing_by_holder,
        preserve_unchanged_nodes=preserved_ids,
    )
    audience = await composition_authz.compute_audience(
        db, owner_type=comp.owner_type, owner_id=comp.owner_id, composition_id=comp.id
    )
    await composition_authz.check_invariant_i(
        db, actor=actor, audience=audience, sources=new_node_facts, composition_id=comp.id
    )

    db.add_all(root_nodes)
    await db.flush()
    db.add_all(child_nodes)
    await db.flush()
    await composition_authz.replace_node_sources(db, comp.id, new_node_facts)
    await media_refs.sync_composition_refs(db, comp.id)

    # 6) 与业务变更同事务写一条时间线事件。
    resolved_batch_id = batch_id or uuid.uuid4().hex
    await _add_event(
        db,
        composition_id=comp.id,
        composition_revision=new_revision,
        event_type="nodes_replaced",
        summary=f"Replaced nodes ({len(root_nodes)} root / {len(child_nodes)} child)",
        actor_id=actor.id,
        batch_id=resolved_batch_id,
        payload={"root": len(root_nodes), "child": len(child_nodes)},
    )

    if commit:
        await db.commit()
    refreshed = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    return new_revision, refreshed


# --------------------------------------------------------------------------- #
# Question node 版本状态 / 同步(冻结快照刷新)
# --------------------------------------------------------------------------- #
async def question_revision_status(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: Optional[User] = None,
) -> List[Dict[str, Any]]:
    """基于稿件 question 节点批量查实时题目,只返回查看者可读题目的当前 revision 与可用性。

    对查看者不可读的来源进行子接口脱敏(不返回其来源 ID 与修订信息)。
    """
    nodes = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    restricted_ids: set[str] = set()
    if actor is not None:
        restricted_ids, _ = await composition_authz.restricted_node_ids_for_viewer(db, actor, comp.id)

    unique_ids: List[int] = []
    seen: set[int] = set()
    for node in nodes:
        if node.id in restricted_ids:
            continue
        if node.node_type == NODE_TYPE_QUESTION and node.question_id is not None:
            if node.question_id not in seen:
                seen.add(node.question_id)
                unique_ids.append(node.question_id)
    if not unique_ids:
        return []

    result = await db.execute(
        select(Question).where(Question.id.in_(unique_ids))
    )
    rows = {q.id: q for q in result.scalars().all()}

    statuses: List[Dict[str, Any]] = []
    for qid in unique_ids:
        q = rows.get(qid)
        unavailable = (
            q is None
            or q.deleted_at is not None
            or (actor is not None and not _actor_can_read_question(q, actor))
        )
        if unavailable:
            statuses.append({"question_id": qid, "current_revision": None, "available": False})
        else:
            statuses.append(
                {"question_id": qid, "current_revision": int(q.content_revision or 1), "available": True}
            )
    return statuses


async def question_group_revision_status(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
) -> List[Dict[str, Any]]:
    """返回材料题节点的实时来源状态;不可见来源统一脱敏过滤。"""
    nodes = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    restricted_ids, _ = await composition_authz.restricted_node_ids_for_viewer(db, actor, comp.id)
    group_nodes = [
        node for node in nodes
        if node.node_type == NODE_TYPE_QUESTION_GROUP and node.id not in restricted_ids
    ]
    if not group_nodes:
        return []

    stimulus_ids = {node.stimulus_id for node in group_nodes}
    stimuli_by_id = {
        stimulus.id: stimulus
        for stimulus in (
            await db.scalars(select(Stimulus).where(Stimulus.id.in_(stimulus_ids)))
        ).all()
    }
    children_by_parent: Dict[str, List[CompositionNode]] = defaultdict(list)
    for child in nodes:
        if child.parent_id is not None and child.id not in restricted_ids:
            children_by_parent[child.parent_id].append(child)
    pinned_question_ids = {
        child.question_id
        for node in group_nodes
        for child in children_by_parent[node.id]
        if child.node_type == NODE_TYPE_QUESTION
    }
    question_result = await db.scalars(
        select(Question).where(
            or_(
                Question.id.in_(pinned_question_ids),
                and_(
                    Question.stimulus_id.in_(stimulus_ids),
                    Question.deleted_at.is_(None),
                ),
            )
        )
    )
    questions = list(question_result.all())
    questions_by_id = {question.id: question for question in questions}

    def _question_available(question: Optional[Question], stimulus_id: int) -> bool:
        return bool(
            question is not None
            and question.deleted_at is None
            and question.stimulus_id == stimulus_id
            and _actor_can_read_question(question, actor)
        )

    statuses: List[Dict[str, Any]] = []
    for node in group_nodes:
        pinned_members = [
            child
            for child in sorted(children_by_parent[node.id], key=lambda item: item.position)
            if child.node_type == NODE_TYPE_QUESTION
        ]
        stimulus = stimuli_by_id.get(node.stimulus_id)
        stimulus_available = bool(
            stimulus is not None
            and stimulus.deleted_at is None
            and _actor_can_read_stimulus(stimulus, actor)
        )
        member_statuses: List[Dict[str, Any]] = []
        for child in pinned_members:
            question = questions_by_id.get(child.question_id)
            available = stimulus_available and _question_available(question, node.stimulus_id)
            member_statuses.append({
                "node_id": child.id,
                "question_id": child.question_id,
                "pinned_revision": child.question_revision,
                "current_revision": int(question.content_revision or 1) if available else None,
                "available": available,
            })
        pinned_ids = {child.question_id for child in pinned_members}
        live_positions = {
            question.id: question.stimulus_position or 0
            for question in questions
            if _question_available(question, node.stimulus_id)
        }
        still_attached = [
            child.question_id for child in pinned_members if child.question_id in live_positions
        ]
        structure_changed = still_attached != sorted(
            still_attached, key=lambda question_id: live_positions[question_id]
        )
        new_question_ids = (
            sorted(
                (qid for qid in live_positions if qid not in pinned_ids),
                key=lambda question_id: live_positions[question_id],
            )
            if stimulus_available
            else []
        )
        stale = (
            not stimulus_available
            or node.stimulus_revision != int(stimulus.content_revision or 1)
            or structure_changed
            or any(
                not member["available"]
                or member["pinned_revision"] != member["current_revision"]
                for member in member_statuses
            )
        )
        statuses.append({
            "node_id": node.id,
            "stimulus_id": node.stimulus_id,
            "stimulus_pinned_revision": node.stimulus_revision,
            "stimulus_current_revision": (
                int(stimulus.content_revision or 1) if stimulus_available else None
            ),
            "stimulus_available": stimulus_available,
            "members": member_statuses,
            "new_question_ids": new_question_ids,
            "structure_changed": structure_changed,
            "stale": stale,
        })
    return statuses


async def sync_question_nodes(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
    expected_revision: int,
    node_ids: List[str],
) -> tuple[int, List[CompositionNode]]:
    """把指定 question 节点刷新为引用题目的最新冻结快照(一次事务,失败全回滚)。

    "同步此题" 与 "同步全部" 共用:前者传单个 id,后者传全部 question 节点 id。
    材料题小题仅在仍属于该材料时可单独刷新;同步会清除本稿修改标记(覆盖/撤销本地修改)。
    校验节点属于稿件且为 question 类型,并批量查同学科未软删的实时题目;
    组稿 revision 一次 +1,并写一条 question_nodes_synced 事件。
    """
    existing = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    existing_by_id = {n.id: n for n in existing}

    targets: List[CompositionNode] = []
    for nid in node_ids:
        node = existing_by_id.get(nid)
        if node is None:
            raise _not_found("Node", ErrorCode.COMPOSITION_NODE_NOT_FOUND)
        if node.node_type != NODE_TYPE_QUESTION:
            raise _unprocessable(f"node {nid} is not a question node")
        targets.append(node)

    question_ids = {n.question_id for n in targets if n.question_id is not None}
    result = await db.execute(
        select(Question).where(
            Question.id.in_(question_ids),
            Question.deleted_at.is_(None),
        )
    )
    questions_by_id = {q.id: q for q in result.scalars().all()}
    for node in targets:
        question = questions_by_id.get(node.question_id) if node.question_id else None
        if question is None or not _actor_can_read_question(question, actor):
            raise _unprocessable(
                f"question {node.question_id} not found or deleted",
                ErrorCode.COMPOSITION_QUESTION_UNAVAILABLE,
                {"question": node.question_id},
            )
        if node.parent_id is None and question.stimulus_id is not None:
            raise _unprocessable(
                f"question {node.question_id} now depends on stimulus {question.stimulus_id}; "
                "re-add it as part of a question_group node"
            )
        if node.parent_id is not None:
            # 材料题小题只刷新自身内容;已脱离该材料时须整组同步。
            parent = existing_by_id.get(node.parent_id)
            if parent is None or question.stimulus_id != parent.stimulus_id:
                raise _unprocessable(
                    f"question {node.question_id} no longer belongs to the group's material; "
                    "sync the question group instead"
                )

    new_revision = await _guarded_write(
        db,
        composition_id=comp.id,
        expected_revision=expected_revision,
        values={"updated_by": actor.id, "updated_at": datetime.utcnow()},
        require_deleted=False,
    )

    discarded_local = [node.id for node in targets if node.content_locally_modified]
    for node in targets:
        question = questions_by_id[node.question_id]
        node.content = _build_question_content_snapshot(question)
        node.question_revision = int(question.content_revision or 1)
        node.content_locally_modified = False
        node.props = _reconcile_question_props(node.props, node.content)
        node.updated_by = actor.id
        db.add(node)

    payload: Dict[str, Any] = {"node_ids": list(node_ids), "synced": len(targets)}
    if discarded_local:
        payload["discarded_local_node_ids"] = discarded_local
    await _add_event(
        db,
        composition_id=comp.id,
        composition_revision=new_revision,
        event_type="question_nodes_synced",
        summary=f"Synced {len(targets)} question node(s)",
        actor_id=actor.id,
        payload=payload,
    )
    await db.flush()
    refreshed_nodes = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    new_facts = await composition_authz.build_node_source_facts(db, refreshed_nodes)
    audience = await composition_authz.compute_audience(
        db, owner_type=comp.owner_type, owner_id=comp.owner_id, composition_id=comp.id
    )
    await composition_authz.check_invariant_i(
        db, actor=actor, audience=audience, sources=new_facts, composition_id=comp.id
    )
    await composition_authz.replace_node_sources(db, comp.id, new_facts)
    await media_refs.sync_composition_refs(db, comp.id)

    await db.commit()
    return new_revision, refreshed_nodes


def _find_question_node(
    existing_by_id: Dict[str, CompositionNode], node_id: str
) -> CompositionNode:
    node = existing_by_id.get(node_id)
    if node is None:
        raise _not_found("Node", ErrorCode.COMPOSITION_NODE_NOT_FOUND)
    if node.node_type != NODE_TYPE_QUESTION:
        raise _unprocessable(f"node {node_id} is not a question node")
    return node


async def edit_question_node(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
    expected_revision: int,
    node_id: str,
    content: Dict[str, Any],
) -> tuple[int, List[CompositionNode]]:
    """只改本稿:用本地副本替换 question 节点的冻结内容,题库题目不变。

    题型不可变;已确认的题库版本(question_revision)保持不变,题库之后的更新照常提示。
    """
    existing = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    node = _find_question_node({n.id: n for n in existing}, node_id)
    local = _validate_local_question_content(content, frozen=node.content, node_id=node.id)

    new_revision = await _guarded_write(
        db,
        composition_id=comp.id,
        expected_revision=expected_revision,
        values={"updated_by": actor.id, "updated_at": datetime.utcnow()},
        require_deleted=False,
    )
    node.content = local
    node.content_locally_modified = True
    node.props = _reconcile_question_props(node.props, local)
    node.updated_by = actor.id
    db.add(node)

    await _add_event(
        db,
        composition_id=comp.id,
        composition_revision=new_revision,
        event_type="question_node_edited",
        summary="Edited a question locally",
        actor_id=actor.id,
        payload={"node_id": node.id, "question_id": node.question_id},
    )
    await db.flush()
    refreshed_nodes = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    new_facts = await composition_authz.build_node_source_facts(db, refreshed_nodes)
    audience = await composition_authz.compute_audience(
        db, owner_type=comp.owner_type, owner_id=comp.owner_id, composition_id=comp.id
    )
    await composition_authz.check_invariant_i(
        db, actor=actor, audience=audience, sources=new_facts, composition_id=comp.id
    )
    await composition_authz.replace_node_sources(db, comp.id, new_facts)
    await media_refs.sync_composition_refs(db, comp.id)
    await db.commit()
    return new_revision, refreshed_nodes


async def acknowledge_question_updates(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
    expected_revision: int,
    node_ids: List[str],
) -> tuple[int, List[CompositionNode]]:
    """忽略题库更新:把 question 节点的确认版本推进到题库当前版本,内容(含本地修改)与依赖记录不变。

    存在 is_restricted=True 的依赖记录时返回 422 composition.sync_required,必须执行真正的同步。
    """
    existing = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    existing_by_id = {n.id: n for n in existing}
    targets = [_find_question_node(existing_by_id, nid) for nid in node_ids]

    # 若目标节点存在私有捕获限制,禁止仅通过 acknowledge 跳过同步
    existing_facts = await composition_authz.load_composition_source_facts(
        db, comp.id, exclude_holder_type="version"
    )
    target_id_set = {n.id for n in targets}
    if any(f.holder_id in target_id_set and f.is_restricted for f in existing_facts):
        raise _unprocessable(
            "Restricted question nodes must be synced rather than acknowledged",
            ErrorCode.COMPOSITION_SYNC_REQUIRED,
        )

    question_ids = {n.question_id for n in targets if n.question_id is not None}
    result = await db.execute(
        select(Question).where(
            Question.id.in_(question_ids),
            Question.deleted_at.is_(None),
        )
    )
    live = {q.id: q for q in result.scalars().all()}
    for node in targets:
        q = live.get(node.question_id)
        if q is None or not _actor_can_read_question(q, actor):
            raise _unprocessable(
                f"question {node.question_id} not found or deleted",
                ErrorCode.COMPOSITION_QUESTION_UNAVAILABLE,
                {"question": node.question_id},
            )

    new_revision = await _guarded_write(
        db,
        composition_id=comp.id,
        expected_revision=expected_revision,
        values={"updated_by": actor.id, "updated_at": datetime.utcnow()},
        require_deleted=False,
    )
    acknowledged: List[Dict[str, Any]] = []
    for node in targets:
        current = int(live[node.question_id].content_revision or 1)
        acknowledged.append({
            "node_id": node.id,
            "question_id": node.question_id,
            "from_revision": node.question_revision,
            "to_revision": current,
        })
        node.question_revision = current
        node.updated_by = actor.id
        db.add(node)

    await _add_event(
        db,
        composition_id=comp.id,
        composition_revision=new_revision,
        event_type="question_updates_ignored",
        summary=f"Ignored question bank updates for {len(targets)} question node(s)",
        actor_id=actor.id,
        payload={"nodes": acknowledged},
    )
    await db.commit()
    refreshed = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    return new_revision, refreshed


async def sync_question_group_nodes(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
    expected_revision: int,
    node_ids: List[str],
    local_edits: str = "keep",
) -> tuple[int, List[CompositionNode]]:
    """原子刷新指定材料题节点:材料快照、已选小题快照与顺序;移除已脱离材料的小题。

    不会自动加入材料下新增的小题;刷新后没有可用小题时拒绝(422)。
    本稿内修改过的小题:local_edits="keep" 保留本地副本、只确认题库版本;
    "overwrite" 用题库最新内容覆盖并清除本地修改标记。
    """
    existing = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    existing_by_id = {node.id: node for node in existing}
    children_by_parent: Dict[str, List[CompositionNode]] = defaultdict(list)
    for child in existing:
        if child.parent_id is not None:
            children_by_parent[child.parent_id].append(child)

    plans: List[Dict[str, Any]] = []
    for node_id in node_ids:
        node = existing_by_id.get(node_id)
        if node is None:
            raise _not_found("Node", ErrorCode.COMPOSITION_NODE_NOT_FOUND)
        if node.node_type != NODE_TYPE_QUESTION_GROUP:
            raise _unprocessable(f"node {node_id} is not a question_group node")
        stimulus = await _load_scoped_stimulus(
            db,
            stimulus_id=node.stimulus_id,
            actor=actor,
        )
        old_children = sorted(children_by_parent[node.id], key=lambda child: child.position)
        old_questions = [
            child for child in old_children if child.node_type == NODE_TYPE_QUESTION
        ]
        old_questions_by_id = {child.question_id: child for child in old_questions}
        answer_spaces_by_source = {
            child.source_question_node_id: child
            for child in old_children
            if child.node_type == NODE_TYPE_ANSWER_SPACE
        }
        # 用户在稿件内插入的说明块:记录其相对首道小题的位置,刷新时据此回落。
        old_customs: List[Dict[str, Any]] = []
        seen_question = False
        for child in old_children:
            if child.node_type == NODE_TYPE_QUESTION:
                seen_question = True
                continue
            if child.node_type not in (NODE_TYPE_HEADING, NODE_TYPE_RICH_TEXT):
                continue
            old_customs.append({"node": child, "after_first_question": seen_question})
        old_question_ids = [child.question_id for child in old_questions]
        live_result = await db.scalars(
            select(Question).where(
                Question.id.in_(old_question_ids),
                Question.deleted_at.is_(None),
                Question.stimulus_id == stimulus.id,
            )
        )
        members = sorted(
            (question for question in live_result.all() if _actor_can_read_question(question, actor)),
            key=lambda question: (question.stimulus_position or 0, question.id),
        )
        if not members:
            raise _unprocessable(
                f"question_group node {node_id} has no available questions left; remove it instead"
            )
        new_question_ids = [question.id for question in members]
        new_set = set(new_question_ids)
        plans.append({
            "node": node,
            "stimulus": stimulus,
            "members": members,
            "old_children": old_children,
            "old_questions": old_questions,
            "old_questions_by_id": old_questions_by_id,
            "answer_spaces_by_source": answer_spaces_by_source,
            "old_customs": old_customs,
            "removed": [question_id for question_id in old_question_ids if question_id not in new_set],
            "reordered": (
                [question_id for question_id in old_question_ids if question_id in new_set]
                != new_question_ids
            ),
            "old_stimulus_revision": node.stimulus_revision,
        })

    new_revision = await _guarded_write(
        db,
        composition_id=comp.id,
        expected_revision=expected_revision,
        values={"updated_by": actor.id, "updated_at": datetime.utcnow()},
        require_deleted=False,
    )

    target_ids = [plan["node"].id for plan in plans]
    for plan in plans:
        for child in plan["old_children"]:
            db.expunge(child)
    await db.execute(
        delete(CompositionNode).where(
            CompositionNode.composition_id == comp.id,
            CompositionNode.parent_id.in_(target_ids),
        )
    )

    new_children: List[CompositionNode] = []
    event_groups: List[Dict[str, Any]] = []
    for plan in plans:
        node = plan["node"]
        stimulus = plan["stimulus"]
        node.content = parse_json_field(stimulus.content)
        node.stimulus_revision = int(stimulus.content_revision or 1)
        node.updated_by = actor.id
        db.add(node)

        position = 0
        members = plan["members"]
        # 小题节点 ID 先定下来,自定义块才能把锚点重指到刷新后的节点上。
        node_id_by_question_id: Dict[int, str] = {
            question.id: plan["old_questions_by_id"][question.id].id for question in members
        }

        old_question_order = [child.question_id for child in plan["old_questions"]]
        old_question_id_by_node_id = {
            child.id: child.question_id for child in plan["old_questions"]
        }

        def _resolve_anchor(anchor_node_id: Optional[str]) -> Optional[str]:
            """锚点题被移除时顺延到其后第一道仍存在的小题,保持"排在它之前"的相对位置。"""
            question_id = old_question_id_by_node_id.get(anchor_node_id)
            if question_id is None or question_id not in old_question_order:
                return None
            start = old_question_order.index(question_id)
            for candidate in old_question_order[start:]:
                if candidate in node_id_by_question_id:
                    return node_id_by_question_id[candidate]
            return None

        anchored_customs: Dict[str, List[Any]] = defaultdict(list)
        leading_customs: List[Any] = []
        trailing_customs: List[Any] = []
        for entry in plan["old_customs"]:
            child = entry["node"]
            target = _resolve_anchor(child.anchor_before_node_id)
            if target is not None:
                anchored_customs[target].append(child)
            elif entry["after_first_question"]:
                trailing_customs.append(child)
            else:
                leading_customs.append(child)

        def _emit_custom(child: Any, anchor: Optional[str]) -> None:
            nonlocal position
            new_children.append(
                CompositionNode(
                    id=child.id,
                    composition_id=comp.id,
                    parent_id=node.id,
                    slot=BODY_SLOT,
                    position=position,
                    node_kind=child.node_kind,
                    node_type=child.node_type,
                    content=child.content,
                    props=child.props,
                    schema_version=child.schema_version,
                    anchor_before_node_id=anchor,
                    created_by=actor.id,
                    updated_by=actor.id,
                )
            )
            position += 1

        for child in leading_customs:
            _emit_custom(child, None)

        for question in members:
            previous = plan["old_questions_by_id"][question.id]
            question_node_id = node_id_by_question_id[question.id]
            for child in anchored_customs.get(question_node_id, []):
                _emit_custom(child, question_node_id)
            keep_local = (
                local_edits == "keep"
                and previous is not None
                and bool(previous.content_locally_modified)
                and isinstance(previous.content, dict)
            )
            snapshot = previous.content if keep_local else _build_question_content_snapshot(question)
            new_children.append(
                CompositionNode(
                    id=question_node_id,
                    composition_id=comp.id,
                    parent_id=node.id,
                    slot=BODY_SLOT,
                    position=position,
                    node_kind=CompositionNodeKind.BLOCK,
                    node_type=NODE_TYPE_QUESTION,
                    content=snapshot,
                    content_locally_modified=keep_local,
                    props=_reconcile_question_props(
                        previous.props if previous is not None else None, snapshot
                    ),
                    schema_version=previous.schema_version if previous is not None else 1,
                    question_id=question.id,
                    question_revision=int(question.content_revision or 1),
                    created_by=actor.id,
                    updated_by=actor.id,
                )
            )
            position += 1
            answer_space = (
                plan["answer_spaces_by_source"].get(previous.id)
                if previous is not None
                else None
            )
            if answer_space is not None:
                new_children.append(
                    CompositionNode(
                        id=answer_space.id,
                        composition_id=comp.id,
                        parent_id=node.id,
                        slot=BODY_SLOT,
                        position=position,
                        node_kind=CompositionNodeKind.BLOCK,
                        node_type=NODE_TYPE_ANSWER_SPACE,
                        content=None,
                        props=answer_space.props,
                        schema_version=answer_space.schema_version,
                        source_question_node_id=question_node_id,
                        created_by=actor.id,
                        updated_by=actor.id,
                    )
                )
                position += 1

        for child in trailing_customs:
            _emit_custom(child, None)

        event_groups.append({
            "node_id": node.id,
            "stimulus_id": node.stimulus_id,
            "old_stimulus_revision": plan["old_stimulus_revision"],
            "new_stimulus_revision": node.stimulus_revision,
            "removed_question_ids": plan["removed"],
            "reordered": plan["reordered"],
        })

    db.add_all(new_children)
    await db.flush()
    refreshed_nodes = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    new_facts = await composition_authz.build_node_source_facts(db, refreshed_nodes)
    audience = await composition_authz.compute_audience(
        db, owner_type=comp.owner_type, owner_id=comp.owner_id, composition_id=comp.id
    )
    await composition_authz.check_invariant_i(
        db, actor=actor, audience=audience, sources=new_facts, composition_id=comp.id
    )
    await composition_authz.replace_node_sources(db, comp.id, new_facts)
    await media_refs.sync_composition_refs(db, comp.id)
    await _add_event(
        db,
        composition_id=comp.id,
        composition_revision=new_revision,
        event_type="question_group_nodes_synced",
        summary=f"Synced {len(plans)} question group node(s)",
        actor_id=actor.id,
        payload={
            "old_revision": expected_revision,
            "new_revision": new_revision,
            "groups": event_groups,
        },
    )
    await db.commit()
    refreshed = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    return new_revision, refreshed


# --------------------------------------------------------------------------- #
# 定稿 (Composition Version) —— 不可变 snapshot v3
# --------------------------------------------------------------------------- #
def _build_question_snapshot_from_node(node: CompositionNode) -> Dict[str, Any]:
    """从 question 节点冻结内容合成定稿题目投影;损坏/缺失快照 422(带 node id)。

    完全不查询实时 Question:id 取 node.question_id、revision 取 node.question_revision,
    其余字段来自 node.content(QuestionContentSnapshot)。
    """
    content = node.content
    if not isinstance(content, dict):
        raise _unprocessable(f"question node {node.id} has no frozen content")
    try:
        snapshot = QuestionSnapshot(
            id=node.question_id,
            content_revision=node.question_revision,
            **content,
            locally_modified=bool(node.content_locally_modified),
        )
    except (ValidationError, TypeError) as exc:
        raise _unprocessable(f"question node {node.id} has a corrupt snapshot") from exc
    return snapshot.model_dump()


def _node_snapshot(node: CompositionNode) -> Dict[str, Any]:
    """把单个规范化节点冻结为 snapshot 投影(保留完整结构 + 配置)。"""
    kind = node.node_kind.value if isinstance(node.node_kind, CompositionNodeKind) else node.node_kind
    snap: Dict[str, Any] = {
        "id": node.id,
        "parent_id": node.parent_id,
        "slot": node.slot,
        "position": node.position,
        "node_kind": kind,
        "node_type": node.node_type,
        "schema_version": node.schema_version,
    }
    nt = node.node_type
    if nt == NODE_TYPE_RICH_TEXT:
        snap["content"] = node.content
    elif nt == NODE_TYPE_HEADING:
        snap["content"] = node.content
        snap["props"] = node.props
    elif nt == NODE_TYPE_QUESTION:
        snap["question_id"] = node.question_id
        snap["question_revision"] = node.question_revision
        snap["question"] = _build_question_snapshot_from_node(node)
        if node.props:
            snap["props"] = node.props
    elif nt == NODE_TYPE_QUESTION_GROUP:
        snap["stimulus_id"] = node.stimulus_id
        snap["stimulus_revision"] = node.stimulus_revision
        snap["content"] = node.content
    elif nt == NODE_TYPE_QUESTION_DETAILS:
        snap["props"] = node.props
    elif nt == NODE_TYPE_ANSWER_ITEM:
        snap["source_question_node_id"] = node.source_question_node_id
        snap["props"] = node.props
    elif nt == NODE_TYPE_ANSWER_SPACE:
        snap["props"] = node.props
        if node.source_question_node_id is not None:
            snap["source_question_node_id"] = node.source_question_node_id
    if node.anchor_before_node_id is not None:
        snap["anchor_before_node_id"] = node.anchor_before_node_id
    return snap


def _ordered_nodes(nodes: List[CompositionNode]) -> List[CompositionNode]:
    """按文档前序(root 按 position;module 子节点紧随其后按 position)展平。"""
    roots = sorted(
        [n for n in nodes if n.parent_id is None], key=lambda n: (n.position, n.id)
    )
    children_by_parent: Dict[str, List[CompositionNode]] = defaultdict(list)
    for n in nodes:
        if n.parent_id is not None:
            children_by_parent[n.parent_id].append(n)
    ordered: List[CompositionNode] = []
    for root in roots:
        ordered.append(root)
        for child in sorted(children_by_parent.get(root.id, []), key=lambda n: (n.position, n.id)):
            ordered.append(child)
    return ordered


def _build_snapshot(
    comp: Composition,
    nodes: List[CompositionNode],
    finalized_at: datetime,
) -> Dict[str, Any]:
    """组装 snapshot v3:顶层元数据 + 前序展平的规范化节点。

    question 节点携带冻结题目投影;answer_item 保留配置(included/overrides + source),
    可由同 snapshot 内 source question 节点解析出答案,定稿完全不查询实时题库。
    """
    ordered = _ordered_nodes(nodes)
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "composition_id": comp.id,
        "source_revision": comp.revision,
        "title": comp.title,
        "subject_id": comp.default_subject_id,
        "finalized_at": finalized_at.isoformat(),
        # 冻结定稿时刻的显示默认值,供导出/预览解析题目级 show 覆盖的继承基准。
        "numbering_enabled": bool(comp.numbering_enabled),
        "scoring_enabled": bool(comp.scoring_enabled),
        "question_display": {
            k: bool((comp.question_display or {}).get(k, False)) for k in ANSWER_FIELD_KEYS
        },
        "nodes": [_node_snapshot(n) for n in ordered],
    }


async def finalize_version(
    db: AsyncSession,
    *,
    comp: Composition,
    actor: User,
    expected_revision: int,
    label: Optional[str] = None,
) -> CompositionVersion:
    """把当前 composition 冻结为不可变版本。

    - 软删除稿不允许新定稿(409);expected_revision 必须匹配当前 revision(409)。
    - 定稿不修改 composition.revision;同一 revision 允许重复定稿,version_no 单调递增。
    - 版本 + 一条 finalized 事件同事务写入;version_no 用 MAX+1,并发碰撞由 unique 约束
      拦截,局部安全重试一次后仍冲突则 409。
    """
    if comp.deleted_at is not None:
        raise _conflict("Cannot finalize a deleted composition", ErrorCode.COMPOSITION_FINALIZE_DELETED)
    if comp.revision != expected_revision:
        raise _conflict("Composition revision mismatch", ErrorCode.COMPOSITION_REVISION_MISMATCH)

    nodes = await crud_composition.composition.list_nodes(db, composition_id=comp.id)
    finalized_at = datetime.utcnow()
    snapshot = _build_snapshot(comp, nodes, finalized_at)

    comp_id = comp.id
    comp_revision = comp.revision
    comp_title = comp.title
    comp_subject_id = comp.default_subject_id

    for attempt in range(2):
        version_no = await crud_composition.composition.max_version_no(
            db, composition_id=comp_id
        ) + 1
        version = CompositionVersion(
            composition_id=comp_id,
            version_no=version_no,
            source_revision=comp_revision,
            title=comp_title,
            subject_id=comp_subject_id,
            snapshot=snapshot,
            label=label,
            finalized_at=finalized_at,
            finalized_by=actor.id,
        )
        db.add(version)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            if attempt == 0:
                continue
            raise _conflict("Version number conflict", ErrorCode.COMPOSITION_VERSION_CONFLICT)
        await composition_authz.inherit_sources_for_version(db, comp_id, version.id)
        await media_refs.sync_version_refs(db, version.id, snapshot)
        await _add_event(
            db,
            composition_id=comp_id,
            composition_revision=comp_revision,
            event_type="finalized",
            summary=f"Finalized version {version_no}",
            actor_id=actor.id,
            target_type="version",
            target_id=str(version_no),
            payload={"version_no": version_no, "label": label},
        )
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            if attempt == 0:
                continue
            raise _conflict("Version number conflict", ErrorCode.COMPOSITION_VERSION_CONFLICT)
        await db.refresh(version)
        return version

    # 不可达:循环内要么 return 要么在末次 raise。
    raise _conflict("Version number conflict", ErrorCode.COMPOSITION_VERSION_CONFLICT)
