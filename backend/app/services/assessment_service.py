"""任务:布置考试与作业,读取列表与详情。

- **一键布置**(单事务冻结):Assessment → v1 → items → session(线下 closed + not_started,携带 purpose
  与 settings)→ 多态受众展平去重 → 每人一个 offline attempt → event。任一步失败全回滚。
- 同一份定稿可**再布置**为新的 session(其他班级 / 补考学生)。
- 本模块不涉及成绩;评分见 `grading_service`。

错误约定(app.capabilities.errors 的 DomainError):
- 版本/班级/学生/session 不可见(跨空间)→ 404(防枚举)。
- 未启用评分 / 无题 / 缺分或分值非法 → 400;snapshot 结构损坏 → 422;状态/版本冲突 → 409。
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Conflict, Invalid, NotFound, Unprocessable
from app.core.api_errors import ErrorCode
from app.core.permissions import accessible_subject_ids
from app.crud import crud_assessment
from app.models.assessment import (
    Assessment,
    AssessmentAttempt,
    AssessmentItem,
    AssessmentParticipation,
    AssessmentSession,
    AssessmentStatus,
    AssessmentVersion,
    AttemptMode,
    AttemptStatus,
    AttendanceStatus,
    Classroom,
    DeliveryStatus,
    GradingStatus,
    OwnerRef,
    ParticipationStatus,
    Student,
    MARK_ITEM_TYPE,
    assessment_item_knowledge_points,
)
from app.models.composition import CompositionVersion
from app.models.knowledge_point import KnowledgePoint
from app.models.question import (
    question_tags,
)
from app.models.tag import Tag
from app.models.user import User
from app.schemas.assessment import (
    AssessmentSessionSettings,
    AssessmentSessionSettingsPatch,
)
from app.services import (
    assessment_authz,
    assessment_common,
    composition_authz,
)
from app.services.question_content import parse_json_field

# provenance 里 prompt_snapshot 不携带的私密字段(答案/解析)。
_PRIVATE_QUESTION_KEYS = ("answer", "analysis", "solution")

# 来源题目带这些标签(名称包含即可)时,布置时默认不计入错题本(如作文,重做原题无意义)。
_DEFAULT_MISTAKE_EXCLUDED_TAG_KEYWORDS = ("作文", "写作")


# region 公开方法

async def preview_assignment(
    db: AsyncSession, *, composition_version_id: int, actor: User
) -> Dict[str, Any]:
    """布置弹窗“更多设置”的逐题清单:不写库,只读定稿快照 + 来源题目标签。"""
    version, _composition = await _load_readable_composition_version(
        db, composition_version_id=composition_version_id, actor=actor
    )
    item_specs, total_score = _extract_scored_items(version)
    tags_by_q = await _tag_names_by_question(
        db, [spec["source_question_id"] for spec in item_specs if spec["source_question_id"]]
    )
    default_excluded = set(
        await _default_excluded_item_keys(
            db, [(spec["item_key"], spec["source_question_id"]) for spec in item_specs]
        )
    )
    return {
        "composition_version_id": version.id,
        "composition_id": version.composition_id,
        "composition_title": version.composition.title,
        "version_no": version.version_no,
        "total_score": total_score,
        "item_count": len(item_specs),
        "items": [
            {
                "item_key": spec["item_key"],
                "position": spec["position"],
                "item_type": spec["item_type"],
                "max_score": spec["max_score"],
                "source_question_id": spec["source_question_id"],
                "tag_names": tags_by_q.get(spec["source_question_id"], [])
                if spec["source_question_id"] is not None
                else [],
                "default_record_mistake": spec["item_key"] not in default_excluded,
            }
            for spec in item_specs
        ],
    }


async def assign_composition(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    composition_version_id: int,
    title: str,
    purpose: str,
    classroom_ids: Sequence[int],
    student_ids: Sequence[int],
    session_name: Optional[str],
    settings_patch: Optional[AssessmentSessionSettingsPatch],
    actor: User,
) -> Dict[str, Any]:
    """一键布置:同时创建 Assessment + v1 + 首次投放(单事务,失败全回滚)。

    校验顺序(全部在写库之前完成):
    1. 操作人可读该组稿定稿;
    2. 稿件对目标空间受众可读(团队空间要求稿件归属该团队或已授权给该团队,docs/specs/teaching-loop.md §7.1);
    3. 定稿启用了赋分且题目分值合法;
    4. 受众(班级 / 学生)全部属于目标空间且非空。
    """
    version, composition = await _load_readable_composition_version(
        db, composition_version_id=composition_version_id, actor=actor
    )
    if not await assessment_authz.composition_shared_with_owner(db, composition, owner):
        raise Conflict(
            "Composition is not shared with the target team",
            ErrorCode.ASSESSMENT_SOURCE_NOT_SHARED,
        )
    item_specs, total_score = _extract_scored_items(version)
    audience = await _resolve_audience(
        db, owner=owner, classroom_ids=classroom_ids, student_ids=student_ids
    )

    return await _create_assessment(
        db,
        owner=owner,
        source={
            "composition_version_id": version.id,
            "source_type": "composition",
            "source_ref": {
                "composition_id": version.composition_id,
                "composition_version_id": version.id,
                "version_no": version.version_no,
            },
        },
        item_specs=item_specs,
        total_score=total_score,
        knowledge_point_ids=[],
        title=title,
        purpose=purpose,
        classroom_ids=classroom_ids,
        student_ids=student_ids,
        audience=audience,
        session_name=session_name,
        settings_patch=settings_patch,
        actor=actor,
        event_summary=f"Assigned composition version {version.version_no}",
    )


async def assign_marked_homework(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    question_labels: Sequence[str],
    knowledge_point_ids: Sequence[int],
    title: str,
    purpose: str,
    classroom_ids: Sequence[int],
    student_ids: Sequence[int],
    session_name: Optional[str],
    settings_patch: Optional[AssessmentSessionSettingsPatch],
    actor: User,
) -> Dict[str, Any]:
    """布置题目不在系统里的作业(练习册、黑板、自己的卷子):只有题目编号,每题记对 / 半对 / 错。"""
    _reject_ai_grading(settings_patch)
    await _require_knowledge_points(db, knowledge_point_ids, actor)
    audience = await _resolve_audience(
        db, owner=owner, classroom_ids=classroom_ids, student_ids=student_ids
    )
    item_specs = [
        {
            "item_key": str(position + 1),
            "position": position,
            "item_type": MARK_ITEM_TYPE,
            "max_score": Decimal("1"),
            "prompt_snapshot": {"label": label},
            "response_spec": {"kind": MARK_ITEM_TYPE},
            "scoring_spec": {"score": "1"},
        }
        for position, label in enumerate(question_labels)
    ]
    return await _create_assessment(
        db,
        owner=owner,
        source={"source_type": "labels"},
        item_specs=item_specs,
        total_score=Decimal(len(item_specs)),
        knowledge_point_ids=knowledge_point_ids,
        title=title,
        purpose=purpose,
        classroom_ids=classroom_ids,
        student_ids=student_ids,
        audience=audience,
        session_name=session_name,
        settings_patch=settings_patch,
        actor=actor,
        event_summary="Assigned homework without question content",
    )


async def set_item_knowledge_points(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    item_ids: Sequence[int],
    knowledge_point_ids: Sequence[int],
    actor: User,
) -> None:
    """替换若干题目的知识点标注。

    标注不属于冻结内容,完成批改后也可修改;学情在读取时取知识点,因此以往记录随之更新。
    同一份作业再布置给其他班级时共用题目,标注对各次布置都生效。
    """
    await _require_knowledge_points(db, knowledge_point_ids, actor)
    ids = set(item_ids)
    found = set(
        await db.scalars(
            select(AssessmentItem.id).where(
                AssessmentItem.id.in_(ids), AssessmentItem.version_id == session.version_id
            )
        )
    )
    if found != ids:
        raise NotFound("Assessment item not found")
    try:
        await db.execute(
            delete(assessment_item_knowledge_points).where(
                assessment_item_knowledge_points.c.item_id.in_(ids)
            )
        )
        await _tag_items(db, sorted(ids), knowledge_point_ids)
        await assessment_common.write_event(
            db,
            session_id=session.id,
            actor_id=actor.id,
            event_type="knowledge_points_updated",
            summary="Updated question knowledge points",
            payload={
                "item_ids": sorted(ids),
                "knowledge_point_ids": sorted(set(knowledge_point_ids)),
            },
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def create_session(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    assessment_id: int,
    purpose: str,
    classroom_ids: Sequence[int],
    student_ids: Sequence[int],
    session_name: Optional[str],
    settings_patch: Optional[AssessmentSessionSettingsPatch],
    actor: User,
) -> Dict[str, Any]:
    """复用同一份定稿再布置:基于评测当前版本创建新的投放(其他班级 / 补考学生)。"""
    assessment = await crud_assessment.assessment.get_assessment(
        db, assessment_id=assessment_id, owner=owner
    )
    if assessment is None:
        raise NotFound("Assessment not found")
    if assessment.status != AssessmentStatus.ACTIVE.value:
        raise Conflict("已归档的评测不能再布置")
    version_row = await crud_assessment.assessment.get_current_version(
        db, assessment_id=assessment.id
    )
    if version_row is None or not version_row.items:
        raise Unprocessable("评测没有可布置的版本")
    audience = await _resolve_audience(
        db, owner=owner, classroom_ids=classroom_ids, student_ids=student_ids
    )

    try:
        session = await _create_session_rows(
            db,
            owner=owner,
            version_row=version_row,
            items=list(version_row.items),
            purpose=purpose,
            audience=audience,
            session_name=session_name or assessment.title,
            settings_patch=settings_patch,
            actor=actor,
            event_payload={
                "assessment_id": assessment.id,
                "reassigned": True,
                "classroom_ids": list(dict.fromkeys(classroom_ids)),
                "student_ids": list(dict.fromkeys(student_ids)),
            },
            event_summary=f"Reassigned assessment version {version_row.version_no}",
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    detail = await crud_assessment.assessment.get_session_detail(
        db, session_id=session.id, owner=owner
    )
    assert detail is not None
    return session_detail(detail)


async def update_session_settings(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    session_id: int,
    settings_patch: AssessmentSessionSettingsPatch,
    actor: User,
) -> Dict[str, Any]:
    """修改投放 settings。

    错题相关设置在录入第一个分数后锁定(首次录分会自动进入 in_progress):
    已沉淀的错题与设置必须一致,否则需要回溯重算。AI 阅卷开关不影响已有成绩,随时可改。
    """
    session = await crud_assessment.assessment.get_session_detail(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")
    touches_mistakes = bool(
        settings_patch.model_dump(exclude_unset=True, exclude_none=True).keys() - {"ai_grading"}
    )
    if touches_mistakes and session.grading_status != GradingStatus.NOT_STARTED.value:
        raise Conflict("已录入成绩,不能再修改错题本设置")

    if any(item.item_type == MARK_ITEM_TYPE for item in session.version.items):
        _reject_ai_grading(settings_patch)

    merged = assessment_common.merge_settings(
        assessment_common.settings_for(session),
        settings_patch,
        item_keys=[item.item_key for item in session.version.items],
    )
    try:
        # 条件更新:与 grading_service.start_grading 的 revision CAS 互斥,避免批改开始后错题设置仍被改写
        upd = await db.execute(
            update(AssessmentSession)
            .where(
                AssessmentSession.id == session.id,
                AssessmentSession.revision == session.revision,
                AssessmentSession.grading_status == session.grading_status,
            )
            .values(
                settings=assessment_common.settings_json(merged),
                revision=AssessmentSession.revision + 1,
                updated_by=actor.id,
            )
        )
        if upd.rowcount == 0:
            raise Conflict("批改状态已变更,请刷新后重试")
        await assessment_common.write_event(
            db,
            session_id=session.id,
            actor_id=actor.id,
            event_type="settings_updated",
            summary="Updated session settings",
            payload={"settings": assessment_common.settings_json(merged)},
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    db.expunge_all()
    detail = await crud_assessment.assessment.get_session_detail(
        db, session_id=session_id, owner=owner
    )
    assert detail is not None
    return session_detail(detail)


async def get_session_detail(
    db: AsyncSession, *, owner: OwnerRef, session_id: int
) -> Dict[str, Any]:
    session = await crud_assessment.assessment.get_session_detail(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")
    return session_detail(session)


async def list_sessions(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    grading_status: Optional[str] = None,
    assessment_id: Optional[int] = None,
    purpose: Optional[str] = None,
) -> List[Dict[str, Any]]:
    sessions = await crud_assessment.assessment.list_sessions(
        db,
        owner=owner,
        grading_status=grading_status,
        assessment_id=assessment_id,
        purpose=purpose,
    )
    audience = await _session_audience_summaries(db, [s.id for s in sessions])
    return [_session_read(session, audience.get(session.id)) for session in sessions]


async def get_assessment_detail(
    db: AsyncSession, *, owner: OwnerRef, assessment_id: int
) -> Dict[str, Any]:
    assessment = await crud_assessment.assessment.get_assessment(
        db, assessment_id=assessment_id, owner=owner
    )
    if assessment is None:
        raise NotFound("Assessment not found")
    versions = sorted(assessment.versions, key=lambda v: v.version_no)
    current = versions[-1] if versions else None
    return {
        "id": assessment.id,
        "owner_type": assessment.owner_type,
        "owner_id": assessment.owner_id,
        "title": assessment.title,
        "description": assessment.description,
        "status": assessment.status,
        "created_at": assessment.created_at,
        "updated_at": assessment.updated_at,
        "versions": [
            {
                "id": v.id,
                "assessment_id": v.assessment_id,
                "version_no": v.version_no,
                "composition_version_id": v.composition_version_id,
                "source_type": v.source_type,
                "total_score": v.total_score,
                "item_count": v.item_count,
                "created_at": v.created_at,
            }
            for v in versions
        ],
        "current_items": [
            assessment_common.item_read(item) for item in (current.items if current else [])
        ],
    }


async def get_grading_items(
    db: AsyncSession, *, owner: OwnerRef, session_id: int
) -> List[Dict[str, Any]]:
    """批改用的完整题目:题干、选项、答案、解析与共享材料,均取布置时冻结的内容。

    含答案,仅供有录分权限的人使用,不并入普通条目投影。
    """
    session = await crud_assessment.assessment.get_session_detail(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")
    contexts = await grading_contexts(db, session.version)
    out: List[Dict[str, Any]] = []
    for item in session.version.items:
        prompt = item.prompt_snapshot if isinstance(item.prompt_snapshot, dict) else {}
        scoring = item.scoring_spec if isinstance(item.scoring_spec, dict) else {}
        out.append(
            {
                "item_id": item.id,
                "content": parse_json_field(prompt.get("content")),
                "options": parse_json_field(prompt.get("options")),
                "answer": parse_json_field(scoring.get("answer")),
                "analysis": parse_json_field(scoring.get("analysis")),
                "stimulus": parse_json_field((contexts.get(item.id) or {}).get("stimulus")),
            }
        )
    return out


async def grading_contexts(
    db: AsyncSession, version: AssessmentVersion
) -> Dict[int, Dict[str, Any]]:
    """各条目的阅卷上下文(共享材料、小题分),按条目 id 索引。

    早期布置的作业没有冻结这些内容,从所引用的稿件定稿中补取;稿件已删除则缺省。
    """
    frozen = {item.id: item.metadata_snapshot for item in version.items if item.metadata_snapshot}
    if frozen or version.composition_version_id is None:
        return frozen
    # 只取快照列:版本对象可能已按“不含快照”的方式加载在会话里。
    snapshot = await db.scalar(
        select(CompositionVersion.snapshot).where(
            CompositionVersion.id == version.composition_version_id
        )
    )
    nodes = (snapshot or {}).get("nodes")
    if not isinstance(nodes, list):
        return {}
    stimuli = {
        n.get("id"): n.get("content")
        for n in nodes
        if isinstance(n, dict) and n.get("node_type") == "question_group"
    }
    by_node = {
        str(n.get("id")): grading_context_of(n, stimuli)
        for n in nodes
        if isinstance(n, dict) and n.get("node_type") == "question"
    }
    return {
        item.id: context
        for item in version.items
        if (context := by_node.get(item.source_node_id or "")) is not None
    }


def grading_context_of(
    node: Dict[str, Any], stimulus_by_group: Dict[Any, Any]
) -> Optional[Dict[str, Any]]:
    """题目快照之外、阅卷所需的内容:选项匹配题的小题分与题组共享材料;都没有时为 None。"""
    context: Dict[str, Any] = {}
    slots = (node.get("props") or {}).get("slots")
    if isinstance(slots, dict):
        scores = {
            slot_id: values["score"]
            for slot_id, values in slots.items()
            if isinstance(values, dict) and values.get("score") is not None
        }
        if scores:
            context["slot_scores"] = scores
    stimulus = stimulus_by_group.get(node.get("parent_id"))
    if stimulus:
        context["stimulus"] = stimulus
    return context or None


def session_detail(session: AssessmentSession) -> Dict[str, Any]:
    """投放详情投影(version 冻结条目 + 参与者 + 每人 attempts)。"""
    version = session.version
    assessment = version.assessment if version is not None else None
    participants: List[Dict[str, Any]] = []
    for p in session.participations:
        participants.append(
            {
                "id": p.id,
                "participant_key": p.participant_key,
                "student_id": p.student_id,
                "user_id": p.user_id,
                "display_name": p.display_name,
                "identifier": p.identifier,
                "attendance_status": p.attendance_status,
                "status": p.status,
                "source_classroom_id": p.source_classroom_id,
                "group_label": p.group_label,
                "attempts": [
                    {
                        "attempt_id": a.id,
                        "attempt_no": a.attempt_no,
                        "mode": a.mode,
                        "status": a.status,
                        "revision": a.revision,
                        "total_score": a.total_score,
                        "max_score": a.max_score,
                        "answered_count": a.answered_count,
                        "graded_count": a.graded_count,
                    }
                    for a in p.attempts
                ],
            }
        )
    return {
        "id": session.id,
        "assessment_id": version.assessment_id,
        "assessment_title": assessment.title if assessment is not None else None,
        "version_id": session.version_id,
        "version_no": version.version_no,
        "composition_version_id": version.composition_version_id,
        "composition": _composition_read(version),
        "owner_type": session.owner_type,
        "owner_id": session.owner_id,
        "purpose": session.purpose,
        "settings": assessment_common.settings_for(session),
        "group_labels": assessment_common.group_labels(session.participations),
        "name": session.name,
        "delivery_status": session.delivery_status,
        "grading_status": session.grading_status,
        "opens_at": session.opens_at,
        "closes_at": session.closes_at,
        "attempt_limit": session.attempt_limit,
        "revision": session.revision,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
        "total_score": version.total_score,
        "item_count": version.item_count,
        "items": [assessment_common.item_read(item) for item in version.items],
        "participants": participants,
    }

# endregion


# region 私有方法

def _session_read(
    session: AssessmentSession, audience: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """投放列表投影(附评测身份 id/标题、受众摘要与录分进度,便于列表直接展示)。"""
    version = session.version
    assessment = version.assessment if version is not None else None
    audience = audience or {}
    return {
        "id": session.id,
        "assessment_id": version.assessment_id if version is not None else None,
        "assessment_title": assessment.title if assessment is not None else None,
        "version_id": session.version_id,
        "composition": _composition_read(version),
        "owner_type": session.owner_type,
        "owner_id": session.owner_id,
        "purpose": session.purpose,
        "name": session.name,
        "delivery_status": session.delivery_status,
        "grading_status": session.grading_status,
        "revision": session.revision,
        "settings": assessment_common.settings_for(session),
        "group_labels": audience.get("group_labels", []),
        "ungrouped_count": audience.get("ungrouped_count", 0),
        "participant_count": audience.get("participant_count", 0),
        "gradable_participant_count": audience.get("gradable_participant_count", 0),
        "graded_participant_count": audience.get("graded_participant_count", 0),
        "created_at": session.created_at,
        "updated_at": session.updated_at,
    }


def _composition_read(version: Optional[AssessmentVersion]) -> Optional[Dict[str, Any]]:
    """投放所引用的稿件定稿;稿件彻底删除后外键置空,返回 None。"""
    source = version.composition_version if version is not None else None
    if source is None:
        return None
    return {"id": source.composition_id, "title": source.title, "version_no": source.version_no}


async def _session_audience_summaries(
    db: AsyncSession, session_ids: Sequence[int]
) -> Dict[int, Dict[str, Any]]:
    """批量聚合投放的受众摘要:分组标签、未分班人数、参与人数、应评人数、已完整评分人数。"""
    if not session_ids:
        return {}
    out: Dict[int, Dict[str, Any]] = {
        sid: {
            "group_labels": [],
            "ungrouped_count": 0,
            "participant_count": 0,
            "gradable_participant_count": 0,
            "graded_participant_count": 0,
        }
        for sid in session_ids
    }
    # 1. 按 (session, group_label) 计数;min(id) 用于还原布置时的班级顺序。
    group_rows = await db.execute(
        select(
            AssessmentParticipation.session_id,
            AssessmentParticipation.group_label,
            func.count(AssessmentParticipation.id),
            func.min(AssessmentParticipation.id),
        )
        .where(AssessmentParticipation.session_id.in_(list(session_ids)))
        .group_by(AssessmentParticipation.session_id, AssessmentParticipation.group_label)
        .order_by(AssessmentParticipation.session_id, func.min(AssessmentParticipation.id))
    )
    for sid, label, cnt, _first_id in group_rows.all():
        summary = out[int(sid)]
        summary["participant_count"] += int(cnt)
        if label is None:
            summary["ungrouped_count"] += int(cnt)
        else:
            summary["group_labels"].append(label)
    # 2. 应评人数与其中已完整评分(attempt.status == graded)的人数:缺席 / 请假 / 已退出不计。
    gradable = (
        AssessmentParticipation.session_id.in_(list(session_ids)),
        AssessmentParticipation.attendance_status.not_in(assessment_common.UNGRADED_ATTENDANCE),
        AssessmentParticipation.status != ParticipationStatus.WITHDRAWN.value,
    )
    gradable_rows = await db.execute(
        select(AssessmentParticipation.session_id, func.count(AssessmentParticipation.id))
        .where(*gradable)
        .group_by(AssessmentParticipation.session_id)
    )
    for sid, cnt in gradable_rows.all():
        out[int(sid)]["gradable_participant_count"] = int(cnt)
    graded_rows = await db.execute(
        select(
            AssessmentParticipation.session_id,
            func.count(func.distinct(AssessmentParticipation.id)),
        )
        .join(
            AssessmentAttempt,
            AssessmentAttempt.participation_id == AssessmentParticipation.id,
        )
        .where(*gradable, AssessmentAttempt.status == AttemptStatus.GRADED.value)
        .group_by(AssessmentParticipation.session_id)
    )
    for sid, cnt in graded_rows.all():
        out[int(sid)]["graded_participant_count"] = int(cnt)
    return out


async def _default_excluded_item_keys(
    db: AsyncSession, items: Sequence[Tuple[str, Optional[int]]]
) -> List[str]:
    """按来源题目标签推导默认不计入错题本的条目(items 为 (item_key, source_question_id))。"""
    tags_by_q = await _tag_names_by_question(
        db, [qid for _key, qid in items if qid is not None]
    )
    excluded: List[str] = []
    for key, qid in items:
        names = tags_by_q.get(qid, []) if qid is not None else []
        if any(kw in name for name in names for kw in _DEFAULT_MISTAKE_EXCLUDED_TAG_KEYWORDS):
            excluded.append(key)
    return excluded


async def _tag_names_by_question(
    db: AsyncSession, question_ids: Sequence[int]
) -> Dict[int, List[str]]:
    """批量读取题目标签名称(一次查询,避免 N+1)。"""
    ids = sorted({int(q) for q in question_ids})
    if not ids:
        return {}
    rows = await db.execute(
        select(question_tags.c.question_id, Tag.name)
        .join(Tag, Tag.id == question_tags.c.tag_id)
        .where(question_tags.c.question_id.in_(ids))
        .order_by(Tag.id)
    )
    out: Dict[int, List[str]] = {}
    for qid, name in rows.all():
        out.setdefault(int(qid), []).append(name)
    return out


def _to_score(raw: Any) -> Decimal:
    if raw is None or isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise Invalid("每道题必须设置合法的分值")
    score = Decimal(str(raw))
    if score <= 0:
        raise Invalid("题目分值必须大于 0")
    return score


def _extract_items(snapshot: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Decimal]:
    """从 snapshot v2 的 question 节点提取评测条目投影与总分。"""
    nodes = snapshot.get("nodes")
    if not isinstance(nodes, list):
        raise Unprocessable("组稿定稿快照损坏:缺少节点列表")

    question_nodes = [
        n for n in nodes if isinstance(n, dict) and n.get("node_type") == "question"
    ]
    if not question_nodes:
        raise Invalid("组稿定稿版本没有任何题目")

    # 题组的共享材料挂在父节点上,题目快照里没有;AI 阅卷需要它才能看懂小题。
    stimulus_by_group = {
        n.get("id"): n.get("content")
        for n in nodes
        if isinstance(n, dict) and n.get("node_type") == "question_group"
    }
    items: List[Dict[str, Any]] = []
    total = Decimal("0")
    for position, node in enumerate(question_nodes):
        node_id = node.get("id")
        question = node.get("question")
        if not node_id or not isinstance(question, dict):
            raise Unprocessable("组稿定稿快照损坏:题目节点缺少 id 或题目投影")
        q_type = question.get("q_type")
        if not q_type:
            raise Unprocessable("组稿定稿快照损坏:题目节点缺少 q_type")
        score = _to_score((node.get("props") or {}).get("score"))
        total += score

        prompt = {k: v for k, v in question.items() if k not in _PRIVATE_QUESTION_KEYS}
        scoring = {k: question.get(k) for k in _PRIVATE_QUESTION_KEYS if k in question}
        scoring["score"] = str(score)

        items.append(
            {
                "item_key": str(node_id),
                "position": position,
                "item_type": q_type,
                "max_score": score,
                "source_question_id": node.get("question_id"),
                "source_question_revision": node.get("question_revision"),
                "source_node_id": str(node_id),
                "prompt_snapshot": prompt,
                "response_spec": {"kind": q_type},
                "scoring_spec": scoring,
                "metadata_snapshot": grading_context_of(node, stimulus_by_group),
            }
        )

    if total <= 0:
        raise Invalid("组稿定稿版本的题目总分必须大于 0")
    return items, total


async def _load_readable_composition_version(
    db: AsyncSession, *, composition_version_id: int, actor: User
) -> Tuple[Any, Any]:
    """加载组稿定稿版本,并校验操作人可读(兼容个人/团队归属与单份协作者授权)。"""
    version = await crud_assessment.assessment.get_version_with_composition(
        db, version_id=composition_version_id
    )
    if version is None or version.composition is None or version.composition.deleted_at is not None:
        raise NotFound("Composition version not found")
    composition = version.composition
    if await composition_authz.composition_role(db, actor, composition) is None:
        raise NotFound("Composition version not found")
    return version, composition


def _extract_scored_items(version: Any) -> Tuple[List[Dict[str, Any]], Decimal]:
    """校验定稿快照已启用赋分,并提取评测条目投影与总分。"""
    snapshot = version.snapshot
    if not isinstance(snapshot, dict):
        raise Unprocessable("组稿定稿快照损坏")
    if not snapshot.get("scoring_enabled"):
        raise Invalid("稿件的这个定稿版本没有设置分值,无法布置")
    return _extract_items(snapshot)


async def _resolve_audience(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    classroom_ids: Sequence[int],
    student_ids: Sequence[int],
) -> List[Tuple[Student, Optional[Classroom]]]:
    """多态受众展平:返回 [(学生, 来源班级或 None)],按 student_id 去重。

    规则(docs/specs/teaching-loop.md §7.5):
    - 先按 classroom_ids 的顺序逐班展开成员,再追加 student_ids;
    - 学生命中多个班级时归属 classroom_ids 中第一个命中的班级;
    - 仅通过 student_ids 加入的学生来源班级为 None(“未分班”);
    - 所有班级 / 学生必须属于同一空间,否则 404(防枚举);受众为空 → 400。
    """
    ordered_classroom_ids = list(dict.fromkeys(int(cid) for cid in classroom_ids))
    ordered_student_ids = list(dict.fromkeys(int(sid) for sid in student_ids))

    audience: List[Tuple[Student, Optional[Classroom]]] = []
    seen: set[int] = set()

    # 1. 班级成员(按班级顺序、班内按加入顺序)
    for cid in ordered_classroom_ids:
        classroom = await crud_assessment.assessment.get_classroom(db, classroom_id=cid)
        if classroom is None or not owner.matches(classroom):
            raise NotFound("Classroom not found")
        members = await crud_assessment.assessment.list_classroom_members(
            db, classroom_id=classroom.id
        )
        for member in members:
            if member.student_id in seen:
                continue
            seen.add(member.student_id)
            audience.append((member.student, classroom))

    # 2. 指定学生(已被班级覆盖的不重复加入,保持其班级归属)
    if ordered_student_ids:
        students = await crud_assessment.assessment.list_students_by_ids(
            db, student_ids=ordered_student_ids
        )
        found = {s.id: s for s in students}
        for sid in ordered_student_ids:
            student = found.get(sid)
            if student is None or not owner.matches(student):
                raise NotFound("Student not found")
            if sid in seen:
                continue
            seen.add(sid)
            audience.append((student, None))

    if not audience:
        raise Invalid("请至少选择一个有学生的班级或指定学生")
    return audience


async def _create_assessment(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    source: Dict[str, Any],
    item_specs: Sequence[Dict[str, Any]],
    total_score: Decimal,
    knowledge_point_ids: Sequence[int],
    title: str,
    purpose: str,
    classroom_ids: Sequence[int],
    student_ids: Sequence[int],
    audience: Sequence[Tuple[Student, Optional[Classroom]]],
    session_name: Optional[str],
    settings_patch: Optional[AssessmentSessionSettingsPatch],
    actor: User,
    event_summary: str,
) -> Dict[str, Any]:
    """单事务写入 Assessment + v1 + 条目 + 首次投放;source 为版本的来源字段。校验由调用方先完成。"""
    try:
        assessment = Assessment(
            owner_type=owner.owner_type,
            owner_id=owner.owner_id,
            title=title,
            status=AssessmentStatus.ACTIVE.value,
            created_by=actor.id,
            updated_by=actor.id,
        )
        db.add(assessment)
        await db.flush()

        version_row = AssessmentVersion(
            assessment_id=assessment.id,
            version_no=1,
            **source,
            snapshot={"total_score": str(total_score), "item_count": len(item_specs)},
            total_score=total_score,
            item_count=len(item_specs),
            created_by=actor.id,
        )
        db.add(version_row)
        await db.flush()

        items: List[AssessmentItem] = []
        for spec in item_specs:
            item = AssessmentItem(version_id=version_row.id, **spec)
            db.add(item)
            items.append(item)
        await db.flush()
        await _tag_items(db, [item.id for item in items], knowledge_point_ids)

        session = await _create_session_rows(
            db,
            owner=owner,
            version_row=version_row,
            items=items,
            purpose=purpose,
            audience=audience,
            session_name=session_name or title,
            settings_patch=settings_patch,
            actor=actor,
            event_payload={
                "assessment_id": assessment.id,
                "composition_version_id": version_row.composition_version_id,
                "classroom_ids": list(dict.fromkeys(classroom_ids)),
                "student_ids": list(dict.fromkeys(student_ids)),
            },
            event_summary=event_summary,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    detail = await crud_assessment.assessment.get_session_detail(
        db, session_id=session.id, owner=owner
    )
    assert detail is not None
    return session_detail(detail)


async def _tag_items(
    db: AsyncSession, item_ids: Sequence[int], knowledge_point_ids: Sequence[int]
) -> None:
    rows = [
        {"item_id": item_id, "knowledge_point_id": kp_id}
        for item_id in item_ids
        for kp_id in sorted(set(knowledge_point_ids))
    ]
    if rows:
        await db.execute(assessment_item_knowledge_points.insert(), rows)


async def _require_knowledge_points(
    db: AsyncSession, knowledge_point_ids: Sequence[int], actor: User
) -> None:
    """知识点须存在,且所在题库对操作人可见;否则一律 404,不透露是否存在。"""
    ids = set(knowledge_point_ids)
    if not ids:
        return
    stmt = select(KnowledgePoint.id).where(KnowledgePoint.id.in_(ids))
    allowed = accessible_subject_ids(actor)
    if allowed is not None:
        stmt = stmt.where(KnowledgePoint.subject_id.in_(allowed))
    if set(await db.scalars(stmt)) != ids:
        raise NotFound("Knowledge point not found")


def _reject_ai_grading(patch: Optional[AssessmentSessionSettingsPatch]) -> None:
    if patch is not None and patch.ai_grading:
        raise Invalid("这份作业没有题目内容,不能使用 AI 阅卷")


async def _create_session_rows(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    version_row: AssessmentVersion,
    items: Sequence[AssessmentItem],
    purpose: str,
    audience: Sequence[Tuple[Student, Optional[Classroom]]],
    session_name: str,
    settings_patch: Optional[AssessmentSessionSettingsPatch],
    actor: User,
    event_payload: Dict[str, Any],
    event_summary: str,
) -> AssessmentSession:
    """写入一次投放:session(purpose + settings)→ 参与者(冻结分组)→ 每人一个 offline attempt → event。

    不 commit,由调用方负责事务。
    """
    if purpose not in assessment_common.PURPOSE_ATTEMPT_LIMIT:
        raise Invalid("不支持的类型,只能是考试或作业")

    # settings:按标签推导的默认排除条目 + 教师覆盖
    item_keys = [item.item_key for item in items]
    default_excluded = await _default_excluded_item_keys(
        db, [(item.item_key, item.source_question_id) for item in items]
    )
    base = AssessmentSessionSettings(mistake_excluded_item_keys=default_excluded)
    settings = assessment_common.merge_settings(base, settings_patch, item_keys=item_keys)

    session = AssessmentSession(
        version_id=version_row.id,
        owner_type=owner.owner_type,
        owner_id=owner.owner_id,
        purpose=purpose,
        name=session_name,
        delivery_status=DeliveryStatus.CLOSED.value,
        grading_status=GradingStatus.NOT_STARTED.value,
        attempt_limit=assessment_common.PURPOSE_ATTEMPT_LIMIT[purpose],
        settings=assessment_common.settings_json(settings),
        revision=1,
        created_by=actor.id,
        updated_by=actor.id,
    )
    db.add(session)
    await db.flush()

    for student, classroom in audience:
        participation = AssessmentParticipation(
            session_id=session.id,
            participant_key=str(student.id),
            student_id=student.id,
            display_name=student.name,
            identifier=student.student_no,
            attendance_status=AttendanceStatus.PRESENT.value,
            status=ParticipationStatus.ACTIVE.value,
            source_classroom_id=classroom.id if classroom is not None else None,
            group_label=classroom.name if classroom is not None else None,
        )
        db.add(participation)
        await db.flush()
        db.add(
            AssessmentAttempt(
                participation_id=participation.id,
                attempt_no=1,
                mode=AttemptMode.OFFLINE.value,
                status=AttemptStatus.NOT_STARTED.value,
                revision=1,
                max_score=version_row.total_score,
                answered_count=0,
                graded_count=0,
            )
        )

    await assessment_common.write_event(
        db,
        session_id=session.id,
        actor_id=actor.id,
        event_type="created",
        summary=event_summary,
        payload={
            **event_payload,
            "version_id": version_row.id,
            "purpose": purpose,
            "item_count": len(items),
            "participation_count": len(audience),
            "total_score": str(version_row.total_score),
        },
    )
    return session

# endregion
