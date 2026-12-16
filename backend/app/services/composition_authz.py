"""组稿访问控制、严格快照不变量 I (W1–W3)、并发锁与读时脱敏引擎。

核心设计要点:
1. 角色判定: composition_role(db, user, comp) 取本人/团队/个人授权/团队授权/超管的最大值;
   超管按 ID 访问时返回 owner,但列表查询不扩大可见范围。
2. 持久授权事实表: composition_sources 按 (holder_type, holder_id, source_type, source_id)
   记录捕获瞬间的 subject_id、is_restricted 与 restricted_to_user_id;
   is_restricted=True 且 restricted_to_user_id IS NULL 时对所有非超管不可读。
3. 不变量 I: 对组稿全部依赖记录 d 和全部受众非超管用户 u,必须满足 Readable(u, d)。
4. 并发锁: SQLite 使用 BEGIN IMMEDIATE 串行化写事务;MySQL 在读受众前按 ID 升序
   SELECT ... FOR UPDATE 锁定涉及团队行并采用当前读,防止 REPEATABLE READ 读到旧快照。
5. 读时脱敏: 覆盖组稿详情、版本快照、错误详情与 question-revisions 等子接口;
   导出遇到任意不可读依赖时直接返回 422 composition.export_restricted。
"""
from __future__ import annotations

from contextlib import asynccontextmanager
import copy
from dataclasses import dataclass
import enum
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sqlalchemy import and_, delete, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.api_errors import ApiError, ErrorCode
from app.core.permissions import SubjectRole, accessible_subject_ids
from app.models.composition import (
    Composition,
    CompositionGrant,
    CompositionNode,
    CompositionSource,
    Folder,
    GrantRole,
    NODE_TYPE_ANSWER_ITEM,
    NODE_TYPE_ANSWER_SPACE,
    NODE_TYPE_QUESTION,
    NODE_TYPE_QUESTION_GROUP,
    OwnerType,
)
from app.models.media_asset import MediaAsset
from app.models.question import Question
from app.models.stimulus import Stimulus
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.team import Team, TeamMember, TeamRole
from app.models.user import User

_ASSET_RE = re.compile(r"asset:(\d+)")


class CompositionRole(str, enum.Enum):
    """组稿生效角色(按权限从小到大排序)。"""

    VIEWER = "viewer"
    EDITOR = "editor"
    OWNER = "owner"


_ROLE_RANK: Dict[CompositionRole, int] = {
    CompositionRole.VIEWER: 1,
    CompositionRole.EDITOR: 2,
    CompositionRole.OWNER: 3,
}

_TEAM_TO_COMP_ROLE: Dict[str, CompositionRole] = {
    TeamRole.VIEWER.value: CompositionRole.VIEWER,
    TeamRole.EDITOR.value: CompositionRole.EDITOR,
    TeamRole.MANAGER.value: CompositionRole.OWNER,
}

_GRANT_TO_COMP_ROLE: Dict[str, CompositionRole] = {
    GrantRole.VIEWER.value: CompositionRole.VIEWER,
    GrantRole.EDITOR.value: CompositionRole.EDITOR,
}


def _max_role(a: Optional[CompositionRole], b: Optional[CompositionRole]) -> Optional[CompositionRole]:
    if a is None:
        return b
    if b is None:
        return a
    return a if _ROLE_RANK[a] >= _ROLE_RANK[b] else b


@dataclass(frozen=True)
class SourceFact:
    """单条捕获时来源授权事实(用于内存校验与写入 composition_sources)。"""

    holder_type: str  # node / version
    holder_id: str
    source_type: str  # question / stimulus / media
    source_id: int
    source_revision: Optional[int]
    subject_id: int
    is_restricted: bool
    restricted_to_user_id: Optional[int]


# region 并发写事务与锁协议

@asynccontextmanager
async def write_transaction(db: AsyncSession):
    """W1–W3 专用写事务上下文。

    - SQLite: 在写事务开始前尝试以 BEGIN IMMEDIATE 拿到写锁,避免延迟事务升级报 SQLITE_BUSY。
    - MySQL: 在事务最开始配合 lock_teams_for_update 使用当前读,避免 REPEATABLE READ 读旧快照。
    """
    bind = db.get_bind()
    dialect = bind.dialect.name if bind is not None else ""
    if dialect == "sqlite" and not db.in_transaction():
        await db.execute(text("BEGIN IMMEDIATE"))
    yield db


async def lock_teams_for_update(db: AsyncSession, team_ids: Iterable[int]) -> None:
    """按 ID 升序锁定涉及的团队行(MySQL 使用 FOR UPDATE; SQLite 已由 BEGIN IMMEDIATE 串行化)。"""
    ordered = sorted({int(tid) for tid in team_ids if tid is not None})
    if not ordered:
        return
    bind = db.get_bind()
    if bind is not None and bind.dialect.name != "sqlite":
        await db.execute(
            select(Team.id).where(Team.id.in_(ordered)).order_by(Team.id.asc()).with_for_update()
        )

# endregion


# region 角色判定与目标归属写权限

async def user_team_roles(db: AsyncSession, user: User) -> Dict[int, TeamRole]:
    """计算用户在所有未删除团队中的生效角色(含独立团队与关联题库团队派生角色)。"""
    roles: Dict[int, TeamRole] = {}
    # 1. 独立团队成员
    rows = (
        await db.execute(
            select(TeamMember.team_id, TeamMember.role)
            .join(Team, Team.id == TeamMember.team_id)
            .where(
                TeamMember.user_id == user.id,
                Team.deleted_at.is_(None),
                Team.legacy_subject_id.is_(None),
            )
        )
    ).all()
    for tid, role in rows:
        if role in _TEAM_TO_COMP_ROLE:
            roles[int(tid)] = TeamRole(role)

    # 2. 关联题库团队(由 subject_members 实时派生)
    lrows = (
        await db.execute(
            select(Team.id, SubjectMember.role)
            .join(SubjectMember, SubjectMember.subject_id == Team.legacy_subject_id)
            .where(
                SubjectMember.user_id == user.id,
                Team.deleted_at.is_(None),
                Team.legacy_subject_id.is_not(None),
            )
        )
    ).all()
    for tid, role in lrows:
        if role in _TEAM_TO_COMP_ROLE:
            roles[int(tid)] = TeamRole(role)

    return roles


async def composition_role(
    db: AsyncSession, user: User, comp: Composition
) -> Optional[CompositionRole]:
    """计算用户对指定组稿的最大生效角色(超管按 ID 访问恒为 OWNER)。"""
    if user.is_superuser:
        return CompositionRole.OWNER

    best: Optional[CompositionRole] = None

    # 1. 个人归属
    if comp.owner_type == OwnerType.USER.value and comp.owner_id == user.id:
        return CompositionRole.OWNER

    # 2. 团队归属 + 团队授权
    t_roles = await user_team_roles(db, user)
    if comp.owner_type == OwnerType.TEAM.value and comp.owner_id in t_roles:
        best = _max_role(best, _TEAM_TO_COMP_ROLE.get(t_roles[comp.owner_id].value))

    # 3. 单份组稿协作者授权(个人或所在团队)
    grant_rows = (
        await db.execute(
            select(CompositionGrant.principal_type, CompositionGrant.principal_id, CompositionGrant.role)
            .where(CompositionGrant.composition_id == comp.id)
        )
    ).all()
    for ptype, pid, grole in grant_rows:
        if ptype == OwnerType.USER.value and pid == user.id:
            best = _max_role(best, _GRANT_TO_COMP_ROLE.get(grole))
        elif ptype == OwnerType.TEAM.value and pid in t_roles:
            best = _max_role(best, _GRANT_TO_COMP_ROLE.get(grole))

    return best


def can_delete_composition(comp: Composition, role: Optional[CompositionRole]) -> bool:
    """删除/恢复组稿所需角色:个人归属需 OWNER,团队归属 EDITOR 即可(与原共享空间一致)。"""
    if role is None:
        return False
    if comp.owner_type == OwnerType.TEAM.value:
        return _ROLE_RANK[role] >= _ROLE_RANK[CompositionRole.EDITOR]
    return role == CompositionRole.OWNER


async def require_target_owner_write(
    db: AsyncSession, actor: User, owner_type: str, owner_id: int
) -> None:
    """校验操作人对目标归属的写权限与主体合法性(独立于来源可读性检查)。"""
    if owner_type == OwnerType.USER.value:
        if owner_id != actor.id and not actor.is_superuser:
            raise ApiError(403, ErrorCode.AUTH_FORBIDDEN, "Cannot create or transfer to another user")
        target_user = await db.get(User, owner_id)
        if target_user is None or not target_user.is_active:
            raise ApiError(404, ErrorCode.AUTH_USER_NOT_FOUND, "Target user not found or inactive")
        return

    if owner_type == OwnerType.TEAM.value:
        team = (
            await db.execute(
                select(Team).where(Team.id == owner_id, Team.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if team is None:
            raise ApiError(404, ErrorCode.TEAM_NOT_FOUND, "Target team not found")
        if actor.is_superuser:
            return
        t_roles = await user_team_roles(db, actor)
        my_role = t_roles.get(owner_id)
        if my_role not in (TeamRole.EDITOR, TeamRole.MANAGER):
            raise ApiError(403, ErrorCode.TEAM_FORBIDDEN, "Team editor permission required")
        return

    raise ApiError(400, ErrorCode.VALIDATION_FAILED, "Invalid owner_type")


async def validate_folder_ownership(
    db: AsyncSession, folder_id: Optional[int], owner_type: str, owner_id: int
) -> Optional[Folder]:
    """校验 folder_id 存在、未删除且与组稿/父文件夹的 (owner_type, owner_id) 完全一致。"""
    if folder_id is None:
        return None
    folder = (
        await db.execute(
            select(Folder).where(Folder.id == folder_id, Folder.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if folder is None:
        raise ApiError(404, ErrorCode.COMPOSITION_FOLDER_NOT_FOUND, "Folder not found")
    if folder.owner_type != owner_type or folder.owner_id != owner_id:
        raise ApiError(
            400,
            ErrorCode.COMPOSITION_FOLDER_OWNER_MISMATCH,
            "Folder belongs to a different owner",
        )
    return folder

# endregion


# region 受众与不变量 I (W1–W3)

async def team_member_user_ids(db: AsyncSession, team_id: int) -> Set[int]:
    """获取团队当前的全部非超管活跃成员 ID(关联题库团队由 subject_members 实时派生)。"""
    team = (
        await db.execute(
            select(Team).where(Team.id == team_id, Team.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if team is None:
        return set()

    if team.legacy_subject_id is not None:
        rows = (
            await db.execute(
                select(User.id)
                .join(SubjectMember, SubjectMember.user_id == User.id)
                .where(
                    SubjectMember.subject_id == team.legacy_subject_id,
                    User.is_active.is_(True),
                    User.is_superuser.is_(False),
                )
            )
        ).scalars().all()
        return {int(uid) for uid in rows}

    rows = (
        await db.execute(
            select(User.id)
            .join(TeamMember, TeamMember.user_id == User.id)
            .where(
                TeamMember.team_id == team.id,
                User.is_active.is_(True),
                User.is_superuser.is_(False),
            )
        )
    ).scalars().all()
    return {int(uid) for uid in rows}


async def compute_audience(
    db: AsyncSession,
    *,
    owner_type: str,
    owner_id: int,
    composition_id: Optional[int] = None,
    extra_user_ids: Iterable[int] = (),
    extra_team_ids: Iterable[int] = (),
) -> Set[int]:
    """计算受众 Audience(C):归属用户/团队成员 + 所有协作者展开后的全部非超管活跃用户。"""
    audience: Set[int] = set()
    team_ids: Set[int] = {int(tid) for tid in extra_team_ids}
    candidate_user_ids: Set[int] = {int(uid) for uid in extra_user_ids}

    if owner_type == OwnerType.USER.value:
        candidate_user_ids.add(int(owner_id))
    elif owner_type == OwnerType.TEAM.value:
        team_ids.add(int(owner_id))

    if composition_id is not None:
        grants = (
            await db.execute(
                select(CompositionGrant.principal_type, CompositionGrant.principal_id).where(
                    CompositionGrant.composition_id == composition_id
                )
            )
        ).all()
        for ptype, pid in grants:
            if ptype == OwnerType.USER.value:
                candidate_user_ids.add(int(pid))
            elif ptype == OwnerType.TEAM.value:
                team_ids.add(int(pid))

    if candidate_user_ids:
        non_admin_users = (
            await db.execute(
                select(User.id).where(
                    User.id.in_(candidate_user_ids),
                    User.is_active.is_(True),
                    User.is_superuser.is_(False),
                )
            )
        ).scalars().all()
        audience.update(int(uid) for uid in non_admin_users)

    for tid in sorted(team_ids):
        audience.update(await team_member_user_ids(db, tid))

    return audience


def is_fact_readable_by_user(
    user_id: int,
    is_superuser: bool,
    user_subject_ids: Set[int],
    *,
    subject_id: int,
    is_restricted: bool,
    restricted_to_user_id: Optional[int],
) -> bool:
    """核心谓词 Readable(u, d):判定用户 u 是否可读一条捕获时依赖记录 d。"""
    if is_superuser:
        return True
    if subject_id not in user_subject_ids:
        return False
    if is_restricted:
        return restricted_to_user_id is not None and restricted_to_user_id == user_id
    return True


async def check_invariant_i(
    db: AsyncSession,
    *,
    actor: User,
    audience: Set[int],
    sources: Sequence[SourceFact],
    error_code: ErrorCode = ErrorCode.COMPOSITION_SOURCE_NOT_READABLE,
    composition_id: Optional[int] = None,
) -> None:
    """校验不变量 I:∀ d ∈ Deps(C), ∀ u ∈ Audience(C): Readable(u, d)。

    违反时抛出 422,错误详情严格按操作人权限脱敏(不泄露不可读来源预览或不可见用户名)。
    """
    if not sources or not audience:
        return

    needed_subjects = {s.subject_id for s in sources}
    # 一次性查出 audience 在 needed_subjects 中的全部成员关系
    member_pairs = set(
        (
            await db.execute(
                select(SubjectMember.user_id, SubjectMember.subject_id).where(
                    SubjectMember.user_id.in_(audience),
                    SubjectMember.subject_id.in_(needed_subjects),
                )
            )
        ).all()
    )
    user_subjects_map: Dict[int, Set[int]] = {uid: set() for uid in audience}
    for uid, sid in member_pairs:
        user_subjects_map.setdefault(int(uid), set()).add(int(sid))

    blocked_items: List[Dict[str, Any]] = []
    missing_subject_ids: Set[int] = set()
    missing_user_ids: Set[int] = set()

    for s in sources:
        # 1. 私有限制检查
        if s.is_restricted:
            if s.restricted_to_user_id is None or audience != {s.restricted_to_user_id}:
                blocked_items.append(
                    {
                        "holder_type": s.holder_type,
                        "holder_id": s.holder_id,
                        "source_type": s.source_type,
                        "source_id": s.source_id,
                        "subject_id": s.subject_id,
                        "reason": "private",
                    }
                )
                continue

        # 2. 题库成员缺口检查
        lacking = [uid for uid in audience if s.subject_id not in user_subjects_map.get(uid, set())]
        if lacking:
            missing_subject_ids.add(s.subject_id)
            missing_user_ids.update(lacking)
            blocked_items.append(
                {
                    "holder_type": s.holder_type,
                    "holder_id": s.holder_id,
                    "source_type": s.source_type,
                    "source_id": s.source_id,
                    "subject_id": s.subject_id,
                    "reason": "no_bank_access",
                    "lacking_user_count": len(lacking),
                }
            )

    if not blocked_items:
        return

    # 补充题库名称(仅名字,不泄露题目内容预览)
    subject_names: Dict[int, str] = {}
    all_sids = {item["subject_id"] for item in blocked_items}
    if all_sids:
        srows = (
            await db.execute(select(Subject.id, Subject.name).where(Subject.id.in_(all_sids)))
        ).all()
        subject_names = {int(sid): name for sid, name in srows}

    for item in blocked_items:
        item["subject_name"] = subject_names.get(item["subject_id"], "")

    raise ApiError(
        422,
        error_code,
        "Some sources in this composition are not readable by all audience members",
        params={
            "composition_id": composition_id,
            "blocked": blocked_items[:50],
            "missing_subject_ids": sorted(missing_subject_ids),
            "missing_subject_names": [subject_names.get(sid, "") for sid in sorted(missing_subject_ids)],
            "missing_user_count": len(missing_user_ids),
        },
    )


async def load_composition_source_facts(
    db: AsyncSession, composition_id: int, *, exclude_holder_type: Optional[str] = None
) -> List[SourceFact]:
    """从持久事实表加载组稿的全部(或指定持有者类型的)来源依赖记录。"""
    stmt = select(CompositionSource).where(CompositionSource.composition_id == composition_id)
    if exclude_holder_type is not None:
        stmt = stmt.where(CompositionSource.holder_type != exclude_holder_type)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        SourceFact(
            holder_type=r.holder_type,
            holder_id=r.holder_id,
            source_type=r.source_type,
            source_id=r.source_id,
            source_revision=r.source_revision,
            subject_id=r.subject_id,
            is_restricted=bool(r.is_restricted),
            restricted_to_user_id=r.restricted_to_user_id,
        )
        for r in rows
    ]


async def check_w3_for_team_addition(
    db: AsyncSession,
    *,
    actor: User,
    team_id: int,
    target_user_id: int,
    grant_missing_bank_viewer: bool = False,
) -> List[int]:
    """W3 校验:向团队添加成员(或向关联题库添加成员)时,校验该团队关联的全部组稿满足不变量 I。

    若 grant_missing_bank_viewer=True 且操作人对全部缺失题库均拥有 manager 权限(或超管),
    计算补权引发的关联题库团队闭包并在同一事务内补授 viewer 角色;若存在二级缺口且无法补齐则整体回滚并报 422。
    返回本次自动补授的题库 ID 列表。
    """
    target_user = await db.get(User, target_user_id)
    if target_user is None or target_user.is_superuser:
        return []

    # 查找该团队拥有的未删除组稿 + 作为协作者被授权的未删除组稿
    async def _affected_comps_for_teams(tids: Set[int]) -> List[Composition]:
        if not tids:
            return []
        owned = (
            await db.execute(
                select(Composition).where(
                    Composition.owner_type == OwnerType.TEAM.value,
                    Composition.owner_id.in_(tids),
                    Composition.deleted_at.is_(None),
                )
            )
        ).scalars().all()
        granted_ids = (
            await db.execute(
                select(CompositionGrant.composition_id).where(
                    CompositionGrant.principal_type == OwnerType.TEAM.value,
                    CompositionGrant.principal_id.in_(tids),
                )
            )
        ).scalars().all()
        granted = (
            (
                await db.execute(
                    select(Composition).where(
                        Composition.id.in_(granted_ids),
                        Composition.deleted_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
            if granted_ids
            else []
        )
        by_id = {c.id: c for c in owned}
        for c in granted:
            by_id[c.id] = c
        return list(by_id.values())

    # 目标用户当前已拥有的题库集合
    user_sids = set(
        (
            await db.execute(
                select(SubjectMember.subject_id).where(SubjectMember.user_id == target_user_id)
            )
        )
        .scalars()
        .all()
    )
    actor_managed_sids = (
        None
        if actor.is_superuser
        else {
            m.subject_id
            for m in (getattr(actor, "subject_memberships", []) or [])
            if m.role == SubjectRole.MANAGER.value
        }
    )

    visited_teams: Set[int] = {team_id}
    pending_teams: Set[int] = {team_id}
    to_grant_subjects: Set[int] = set()

    # 闭包迭代:检查受影响组稿 -> 若允许快捷补权则加入待补授题库 -> 检查新题库对应的关联团队
    while pending_teams:
        await lock_teams_for_update(db, pending_teams)
        comps = await _affected_comps_for_teams(pending_teams)
        pending_teams = set()

        new_missing_subjects: Set[int] = set()
        for comp in comps:
            facts = await load_composition_source_facts(db, comp.id)
            if not facts:
                continue
            for f in facts:
                if f.is_restricted and f.restricted_to_user_id != target_user_id:
                    raise ApiError(
                        422,
                        ErrorCode.TEAM_MEMBER_LACKS_SOURCE_ACCESS,
                        "Team composition contains restricted private content",
                        params={"composition_id": comp.id, "reason": "private"},
                    )
                if f.subject_id not in user_sids and f.subject_id not in to_grant_subjects:
                    new_missing_subjects.add(f.subject_id)

        if not new_missing_subjects:
            continue

        if not grant_missing_bank_viewer:
            snames = dict(
                (
                    await db.execute(
                        select(Subject.id, Subject.name).where(Subject.id.in_(new_missing_subjects))
                    )
                ).all()
            )
            raise ApiError(
                422,
                ErrorCode.TEAM_MEMBER_LACKS_SOURCE_ACCESS,
                "Target user lacks access to required question banks",
                params={
                    "missing_subject_ids": sorted(new_missing_subjects),
                    "missing_subject_names": [snames.get(sid, "") for sid in sorted(new_missing_subjects)],
                    "can_quick_grant": (
                        actor_managed_sids is None
                        or new_missing_subjects.issubset(actor_managed_sids)
                    ),
                },
            )

        # 校验操作人对所有缺失题库均有 manager 权限
        if actor_managed_sids is not None and not new_missing_subjects.issubset(actor_managed_sids):
            raise ApiError(
                422,
                ErrorCode.TEAM_MEMBER_LACKS_SOURCE_ACCESS,
                "Manager permission on all missing question banks is required for quick grant",
                params={"missing_subject_ids": sorted(new_missing_subjects)},
            )

        to_grant_subjects.update(new_missing_subjects)
        # 查找新补授题库对应的关联题库团队,纳入下一轮闭包校验
        legacy_tids = (
            await db.execute(
                select(Team.id).where(
                    Team.legacy_subject_id.in_(new_missing_subjects),
                    Team.deleted_at.is_(None),
                )
            )
        ).scalars().all()
        for ltid in legacy_tids:
            if int(ltid) not in visited_teams:
                visited_teams.add(int(ltid))
                pending_teams.add(int(ltid))

    # 闭包校验全部通过,在同一事务内写入缺失题库的 viewer 成员关系
    granted_list = sorted(to_grant_subjects)
    for sid in granted_list:
        db.add(
            SubjectMember(
                user_id=target_user_id,
                subject_id=sid,
                role=SubjectRole.VIEWER.value,
            )
        )
    if granted_list:
        await db.flush()
    return granted_list


async def check_w3_for_subject_member(
    db: AsyncSession, *, actor: User, subject_id: int, target_user_id: int
) -> None:
    """给题库 S 添加成员时,若存在 legacy_subject_id = S 的关联题库团队,同步触发 W3 校验。"""
    legacy_team_id = (
        await db.execute(
            select(Team.id).where(
                Team.legacy_subject_id == subject_id,
                Team.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if legacy_team_id is None:
        return
    await check_w3_for_team_addition(
        db,
        actor=actor,
        team_id=int(legacy_team_id),
        target_user_id=target_user_id,
        grant_missing_bank_viewer=False,
    )

# endregion


# region composition_sources 持久维护

def extract_asset_ids(value: Any) -> Set[int]:
    """递归提取任意 JSON 结构中的 asset:<id> 媒体 ID。"""
    found: Set[int] = set()
    if value is None:
        return found
    if isinstance(value, str):
        for m in _ASSET_RE.findall(value):
            found.add(int(m))
    elif isinstance(value, dict):
        for v in value.values():
            found.update(extract_asset_ids(v))
    elif isinstance(value, list):
        for item in value:
            found.update(extract_asset_ids(item))
    return found


async def build_node_source_facts(
    db: AsyncSession,
    nodes: Sequence[Any],
    *,
    existing_by_holder: Optional[Dict[Tuple[str, str, int], SourceFact]] = None,
    preserve_unchanged_nodes: Optional[Set[str]] = None,
) -> List[SourceFact]:
    """根据节点列表构建持久授权事实。

    - 对于 preserve_unchanged_nodes 中的节点(如 acknowledge_question_updates 或内容未改写的节点),
      直接继承已有事实,不按来源当前状态重算;
    - 新捕获或同步的节点按来源当前状态固化 subject_id、is_restricted 与 restricted_to_user_id。
    """
    existing_by_holder = existing_by_holder or {}
    preserve_unchanged_nodes = preserve_unchanged_nodes or set()

    qids: Set[int] = set()
    sids: Set[int] = set()
    aids: Set[int] = set()
    for n in nodes:
        nid = str(n.id)
        if nid in preserve_unchanged_nodes:
            continue
        if getattr(n, "question_id", None) is not None:
            qids.add(int(n.question_id))
        if getattr(n, "stimulus_id", None) is not None:
            sids.add(int(n.stimulus_id))
        aids.update(extract_asset_ids(getattr(n, "content", None)))

    q_map: Dict[int, Question] = {}
    if qids:
        q_map = {
            q.id: q
            for q in (await db.execute(select(Question).where(Question.id.in_(qids)))).scalars().all()
        }
    s_map: Dict[int, Stimulus] = {}
    if sids:
        s_map = {
            s.id: s
            for s in (await db.execute(select(Stimulus).where(Stimulus.id.in_(sids)))).scalars().all()
        }
    m_map: Dict[int, MediaAsset] = {}
    if aids:
        m_map = {
            m.id: m
            for m in (await db.execute(select(MediaAsset).where(MediaAsset.id.in_(aids)))).scalars().all()
        }

    facts: List[SourceFact] = []
    seen: Set[Tuple[str, str, str, int]] = set()

    def _push(fact: SourceFact) -> None:
        key = (fact.holder_type, fact.holder_id, fact.source_type, fact.source_id)
        if key not in seen:
            seen.add(key)
            facts.append(fact)

    for n in nodes:
        nid = str(n.id)
        if nid in preserve_unchanged_nodes:
            for (h_id, stype, sid), fact in existing_by_holder.items():
                if h_id == nid:
                    _push(fact)
            continue

        qid = getattr(n, "question_id", None)
        if qid is not None and int(qid) in q_map:
            q = q_map[int(qid)]
            if q.subject_id is not None:
                is_priv = q.visibility == "private"
                _push(
                    SourceFact(
                        holder_type="node",
                        holder_id=nid,
                        source_type="question",
                        source_id=q.id,
                        source_revision=getattr(n, "question_revision", None),
                        subject_id=q.subject_id,
                        is_restricted=is_priv,
                        restricted_to_user_id=q.created_by if is_priv else None,
                    )
                )

        sid = getattr(n, "stimulus_id", None)
        if sid is not None and int(sid) in s_map:
            s = s_map[int(sid)]
            if s.subject_id is not None:
                is_priv = s.visibility == "private"
                _push(
                    SourceFact(
                        holder_type="node",
                        holder_id=nid,
                        source_type="stimulus",
                        source_id=s.id,
                        source_revision=getattr(n, "stimulus_revision", None),
                        subject_id=s.subject_id,
                        is_restricted=is_priv,
                        restricted_to_user_id=s.created_by if is_priv else None,
                    )
                )

        for aid in extract_asset_ids(getattr(n, "content", None)):
            asset = m_map.get(aid)
            if asset is not None and asset.subject_id is not None:
                _push(
                    SourceFact(
                        holder_type="node",
                        holder_id=nid,
                        source_type="media",
                        source_id=asset.id,
                        source_revision=None,
                        subject_id=asset.subject_id,
                        is_restricted=False,
                        restricted_to_user_id=None,
                    )
                )

    return facts


async def replace_node_sources(
    db: AsyncSession, composition_id: int, node_facts: Sequence[SourceFact]
) -> None:
    """用新的草稿节点依赖替换该组稿的 holder_type='node' 记录(不动定稿版本记录)。"""
    await db.execute(
        delete(CompositionSource).where(
            CompositionSource.composition_id == composition_id,
            CompositionSource.holder_type == "node",
        )
    )
    for f in node_facts:
        db.add(
            CompositionSource(
                composition_id=composition_id,
                holder_type="node",
                holder_id=f.holder_id,
                source_type=f.source_type,
                source_id=f.source_id,
                source_revision=f.source_revision,
                subject_id=f.subject_id,
                is_restricted=f.is_restricted,
                restricted_to_user_id=f.restricted_to_user_id if f.is_restricted else None,
            )
        )


async def inherit_sources_for_version(
    db: AsyncSession, composition_id: int, version_id: int
) -> None:
    """定稿时直接继承当前草稿节点的捕获时授权事实,固化到 holder_type='version'。"""
    node_sources = (
        await db.execute(
            select(CompositionSource).where(
                CompositionSource.composition_id == composition_id,
                CompositionSource.holder_type == "node",
            )
        )
    ).scalars().all()
    seen: Set[Tuple[str, int]] = set()
    for ns in node_sources:
        key = (ns.source_type, ns.source_id)
        if key in seen:
            continue
        seen.add(key)
        db.add(
            CompositionSource(
                composition_id=composition_id,
                holder_type="version",
                holder_id=str(version_id),
                source_type=ns.source_type,
                source_id=ns.source_id,
                source_revision=ns.source_revision,
                subject_id=ns.subject_id,
                is_restricted=ns.is_restricted,
                restricted_to_user_id=ns.restricted_to_user_id,
            )
        )

# endregion


# region 读时脱敏与导出拒绝

async def viewer_accessible_subjects(db: AsyncSession, viewer: User) -> Set[int]:
    """获取查看者可读的全部题库 ID 集合(超管不需要该集合)。"""
    if viewer.is_superuser:
        return set()
    sids = accessible_subject_ids(viewer)
    if sids is not None:
        return set(sids)
    return set()


async def restricted_node_ids_for_viewer(
    db: AsyncSession, viewer: User, composition_id: int
) -> Tuple[Set[str], Dict[str, Dict[str, Any]]]:
    """计算对 viewer 不可读的草稿节点 ID 集合及占位信息(含来源题库名)。"""
    if viewer.is_superuser:
        return set(), {}

    user_sids = await viewer_accessible_subjects(db, viewer)
    sources = (
        await db.execute(
            select(CompositionSource).where(
                CompositionSource.composition_id == composition_id,
                CompositionSource.holder_type == "node",
            )
        )
    ).scalars().all()

    restricted_ids: Set[str] = set()
    meta: Dict[str, Dict[str, Any]] = {}
    need_subject_names: Set[int] = set()

    for s in sources:
        ok = is_fact_readable_by_user(
            viewer.id,
            False,
            user_sids,
            subject_id=s.subject_id,
            is_restricted=bool(s.is_restricted),
            restricted_to_user_id=s.restricted_to_user_id,
        )
        if not ok:
            restricted_ids.add(s.holder_id)
            need_subject_names.add(s.subject_id)
            meta.setdefault(
                s.holder_id,
                {
                    "subject_id": s.subject_id,
                    "reason": "private" if s.is_restricted else "no_bank_access",
                    "source_type": s.source_type,
                },
            )

    if need_subject_names:
        snames = dict(
            (
                await db.execute(
                    select(Subject.id, Subject.name).where(Subject.id.in_(need_subject_names))
                )
            ).all()
        )
        for info in meta.values():
            info["subject_name"] = snames.get(info["subject_id"], "")

    return restricted_ids, meta


def apply_redaction_to_node_dicts(
    nodes: List[Dict[str, Any]],
    restricted_ids: Set[str],
    restricted_meta: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """对序列化后的草稿节点列表执行读时脱敏:

    - question 节点受限:去除 content 与局部覆盖,同步清除引用它的 answer_item/answer_space 覆盖;
    - question_group 材料受限:整个题组(材料 + 全部小题)一并脱敏;
    - 脱敏节点绝不返回 media/asset ID。
    """
    if not restricted_ids:
        return nodes

    # 若 question_group 材料受限,把其全部子节点也加入受限集合
    effective_restricted = set(restricted_ids)
    group_ids = {
        n["id"]
        for n in nodes
        if n.get("node_type") == NODE_TYPE_QUESTION_GROUP and n["id"] in restricted_ids
    }
    if group_ids:
        for n in nodes:
            if n.get("parent_id") in group_ids:
                effective_restricted.add(n["id"])
                restricted_meta.setdefault(n["id"], restricted_meta.get(n["parent_id"], {}))

    result: List[Dict[str, Any]] = []
    for raw in nodes:
        n = copy.deepcopy(raw)
        nid = n.get("id")
        if nid in effective_restricted:
            info = restricted_meta.get(nid, {})
            n["restricted"] = True
            n["restricted_reason"] = info.get("reason", "no_bank_access")
            n["restricted_subject_name"] = info.get("subject_name", "")
            # 去除冻结内容与局部覆盖,不暴露任何媒体 asset:<id>
            n["content"] = None
            n["question_id"] = None
            n["stimulus_id"] = None
            props = dict(n.get("props") or {})
            for k in ("answer_override", "analysis_override", "content_override"):
                props.pop(k, None)
            n["props"] = props
        elif (
            n.get("node_type") in (NODE_TYPE_ANSWER_ITEM, NODE_TYPE_ANSWER_SPACE)
            and n.get("source_question_node_id") in effective_restricted
        ):
            # 指向受限题目的答案项/答题区:保留位置与分值,去掉内容覆盖
            props = dict(n.get("props") or {})
            for k in ("answer_override", "content_override", "text"):
                props.pop(k, None)
            n["props"] = props
            n["content"] = None
        result.append(n)
    return result


async def ensure_export_allowed(
    db: AsyncSession, viewer: User, composition_id: int, *, version_id: Optional[int] = None
) -> None:
    """导出不脱敏,直接拒绝:草稿或指定版本中只要含有当前用户不可读的依赖即报 422。"""
    if viewer.is_superuser:
        return
    user_sids = await viewer_accessible_subjects(db, viewer)
    stmt = select(CompositionSource).where(CompositionSource.composition_id == composition_id)
    if version_id is not None:
        stmt = stmt.where(
            CompositionSource.holder_type == "version",
            CompositionSource.holder_id == str(version_id),
        )
    else:
        stmt = stmt.where(CompositionSource.holder_type == "node")
    sources = (await db.execute(stmt)).scalars().all()

    blocked = []
    for s in sources:
        if not is_fact_readable_by_user(
            viewer.id,
            False,
            user_sids,
            subject_id=s.subject_id,
            is_restricted=bool(s.is_restricted),
            restricted_to_user_id=s.restricted_to_user_id,
        ):
            blocked.append(
                {
                    "holder_type": s.holder_type,
                    "holder_id": s.holder_id,
                    "source_type": s.source_type,
                    "subject_id": s.subject_id,
                    "reason": "private" if s.is_restricted else "no_bank_access",
                }
            )
    if blocked:
        raise ApiError(
            422,
            ErrorCode.COMPOSITION_EXPORT_RESTRICTED,
            "Cannot export composition containing restricted sources",
            params={"blocked": blocked[:50]},
        )

# endregion
