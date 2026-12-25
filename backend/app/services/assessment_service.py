"""通用评测 (Assessment) 域领域服务。

所有资源归属个人或团队空间(`OwnerRef`),判权在 capability 层经 `assessment_authz` 完成;
本模块的 scoped 查询再按 owner 过滤一次,跨空间定位统一回落 404。

覆盖纵向能力:
1. 名册:学生(含批量导入)/ 班级 / 班级成员整体替换。
2. **一键布置**(单事务冻结):Assessment → v1 → items → session(线下 closed + not_started,
   携带 purpose 与 settings)→ 多态受众展平去重(classroom_ids + student_ids,冻结
   source_classroom_id / group_label)→ 每人一个 offline attempt → event。任一步失败全回滚。
   同一份定稿可**再布置**为新的 session(其他班级 / 补考学生)。
3. 评分状态机:not_started(未录分)→ in_progress(录分中)→ finalized(已完成批改,只读)。
   首次录分 / 导分时自动进入 in_progress,无需手动“开始评分”(grading/start 仅为兼容保留);
   finalize 只锁定成绩并校验完整性,统计 / 诊断 / 错题本 / 学情均随录分实时更新,与定稿无关。
4. **追加式评分**:PATCH attempt grades —— attempt.revision CAS;逐条 item 懒建 Response +
   追加 ResponseGrade(不 UPDATE 历史);重算 attempt 缓存;finalized 只读。
5. gradebook 分页读取、item / 知识点统计(均支持按班级分组筛选)与多班对比。
6. 错题本按 settings(开关 / 阈值 / 排除条目)沉淀;学生个人学情跨场次实时聚合,不受错题本设置影响。

错误约定(app.capabilities.errors 的 DomainError):
- 版本/班级/学生/session/attempt 不可见(跨空间)→ 404(防枚举)。
- personal 组稿版本 / 未启用评分 / 无题 / 缺分或分值非法 → 400。
- snapshot 结构损坏 → 422。
- 状态/版本冲突、finalized 只读 → 409。
"""

from datetime import datetime
from decimal import Decimal
import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import and_, delete, false, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.capabilities.errors import Conflict, Invalid, NotFound, Unprocessable
from app.core.api_errors import ErrorCode
from app.core.permissions import accessible_subject_ids
from app.crud import crud_assessment
from app.models.knowledge_point import KnowledgePoint
from app.models.question import (
    Question,
    QuestionVisibility,
    question_knowledge_points,
    question_tags,
)
from app.models.tag import Tag
from app.models.assessment import (
    SCORE_SCALE,
    Assessment,
    AssessmentAttempt,
    AssessmentEvent,
    AssessmentItem,
    AssessmentParticipation,
    AssessmentPurpose,
    AssessmentResponse,
    AssessmentSession,
    AssessmentStatus,
    AssessmentVersion,
    AttemptMode,
    AttemptStatus,
    AttendanceStatus,
    Classroom,
    ClassroomStudent,
    DeliveryStatus,
    GradeOutcome,
    GradeStatus,
    GradingMethod,
    GradingStatus,
    MistakeStatus,
    OwnerRef,
    ParticipationStatus,
    ResponseGrade,
    ResponseStatus,
    Student,
    StudentMistake,
)
from app.models.submission import GradeSuggestion, SuggestionStatus
from app.models.user import User
from app.schemas.assessment import AssessmentSessionSettings, AssessmentSessionSettingsPatch
from app.services import assessment_authz, assessment_excel, composition_authz

# provenance 里 prompt_snapshot 不携带的私密字段(答案/解析)。
_PRIVATE_QUESTION_KEYS = ("answer", "analysis", "solution")

# 各投放场景的默认预设(教师可在“更多设置”中覆盖 settings)。
# - record_mistakes:练习默认不沉淀错题,避免污染正式错题本(个人学情仍全部计入);
# - attempt_limit:考试默认仅一次作答。
_PURPOSE_PRESETS: Dict[str, Dict[str, Any]] = {
    AssessmentPurpose.EXAM.value: {"record_mistakes": True, "attempt_limit": 1},
    AssessmentPurpose.HOMEWORK.value: {"record_mistakes": True, "attempt_limit": None},
    AssessmentPurpose.PRACTICE.value: {"record_mistakes": False, "attempt_limit": None},
}

# 来源题目带这些标签(名称包含即可)时,布置时默认不计入错题本(如作文,重做原题无意义)。
_DEFAULT_MISTAKE_EXCLUDED_TAG_KEYWORDS = ("作文", "写作")


# --------------------------------------------------------------------------- #
# 投放 settings:预设 / 合并 / 解析
# --------------------------------------------------------------------------- #
def _settings_for(session: AssessmentSession) -> AssessmentSessionSettings:
    """读取投放生效 settings;历史/缺省数据回落到 purpose 预设,保证调用方总拿到完整对象。"""
    raw = session.settings if isinstance(session.settings, dict) else {}
    preset = _PURPOSE_PRESETS.get(session.purpose or "", _PURPOSE_PRESETS["exam"])
    merged = {"record_mistakes": preset["record_mistakes"], **raw}
    return AssessmentSessionSettings.model_validate(merged)


def _settings_json(settings: AssessmentSessionSettings) -> Dict[str, Any]:
    """settings → 可写入 JSON 列的字典(Decimal 以字符串持久化,避免精度丢失)。"""
    return {
        "record_mistakes": settings.record_mistakes,
        "mistake_threshold": str(settings.mistake_threshold),
        "mistake_excluded_item_keys": list(settings.mistake_excluded_item_keys),
        "ai_grading": settings.ai_grading,
    }


def _merge_settings(
    base: AssessmentSessionSettings,
    patch: Optional[AssessmentSessionSettingsPatch],
    *,
    item_keys: Sequence[str],
) -> AssessmentSessionSettings:
    """把局部覆盖合并到 base 上,并校验排除条目必须属于本版本。"""
    data = base.model_dump()
    if patch is not None:
        for key, value in patch.model_dump(exclude_unset=True).items():
            if value is not None:
                data[key] = value
    merged = AssessmentSessionSettings.model_validate(data)
    valid_keys = set(item_keys)
    unknown = [k for k in merged.mistake_excluded_item_keys if k not in valid_keys]
    if unknown:
        raise Invalid("不计入错题本的条目不属于该评测版本")
    # 去重并按版本条目顺序稳定排列,便于前端比对。
    excluded = set(merged.mistake_excluded_item_keys)
    merged.mistake_excluded_item_keys = [k for k in item_keys if k in excluded]
    return merged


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


# --------------------------------------------------------------------------- #
# 分值 / snapshot 提取
# --------------------------------------------------------------------------- #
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


def _item_stem(item: AssessmentItem, max_len: int = 60) -> str:
    """条目题干的纯文本摘要(取自冻结的 prompt_snapshot,不含答案解析),供列表 / 统计展示。"""
    prompt = item.prompt_snapshot if isinstance(item.prompt_snapshot, dict) else {}
    content = prompt.get("content")
    if content is None:
        return ""
    raw = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    return _extract_stem_preview(raw, max_len=max_len)


def _item_read(item: AssessmentItem) -> Dict[str, Any]:
    """公开条目投影 —— 不含私有 scoring_spec。"""
    return {
        "id": item.id,
        "item_key": item.item_key,
        "position": item.position,
        "item_type": item.item_type,
        "stem_preview": _item_stem(item),
        "max_score": item.max_score,
        "parent_item_id": item.parent_item_id,
        "source_question_id": item.source_question_id,
        "source_question_revision": item.source_question_revision,
    }


def _composition_read(version: Optional[AssessmentVersion]) -> Optional[Dict[str, Any]]:
    """投放所引用的稿件定稿;稿件彻底删除后外键置空,返回 None。"""
    source = version.composition_version if version is not None else None
    if source is None:
        return None
    return {"id": source.composition_id, "title": source.title, "version_no": source.version_no}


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
        "settings": _settings_for(session),
        "group_labels": audience.get("group_labels", []),
        "ungrouped_count": audience.get("ungrouped_count", 0),
        "participant_count": audience.get("participant_count", 0),
        "graded_participant_count": audience.get("graded_participant_count", 0),
        "created_at": session.created_at,
        "updated_at": session.updated_at,
    }


def _group_labels(participations: Sequence[AssessmentParticipation]) -> List[str]:
    """按参与者顺序(即布置时班级顺序)去重得到分组标签,不含“未分班”(NULL)。"""
    return list(
        dict.fromkeys(p.group_label for p in participations if p.group_label is not None)
    )


def _session_detail(session: AssessmentSession) -> Dict[str, Any]:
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
        "settings": _settings_for(session),
        "group_labels": _group_labels(session.participations),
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
        "items": [_item_read(item) for item in version.items],
        "participants": participants,
    }


async def get_session_detail(
    db: AsyncSession, *, owner: OwnerRef, session_id: int
) -> Dict[str, Any]:
    session = await crud_assessment.assessment.get_session_detail(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")
    return _session_detail(session)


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


async def _session_audience_summaries(
    db: AsyncSession, session_ids: Sequence[int]
) -> Dict[int, Dict[str, Any]]:
    """批量聚合投放的受众摘要:分组标签、未分班人数、参与人数、已完整评分人数(两次聚合查询)。"""
    if not session_ids:
        return {}
    out: Dict[int, Dict[str, Any]] = {
        sid: {
            "group_labels": [],
            "ungrouped_count": 0,
            "participant_count": 0,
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
    # 2. 已完整评分(attempt.status == graded)的参与者数。
    graded_rows = await db.execute(
        select(
            AssessmentParticipation.session_id,
            func.count(func.distinct(AssessmentParticipation.id)),
        )
        .join(
            AssessmentAttempt,
            AssessmentAttempt.participation_id == AssessmentParticipation.id,
        )
        .where(
            AssessmentParticipation.session_id.in_(list(session_ids)),
            AssessmentAttempt.status == AttemptStatus.GRADED.value,
        )
        .group_by(AssessmentParticipation.session_id)
    )
    for sid, cnt in graded_rows.all():
        out[int(sid)]["graded_participant_count"] = int(cnt)
    return out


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
            _item_read(item) for item in (current.items if current else [])
        ],
    }


async def _write_event(
    db: AsyncSession,
    *,
    session_id: int,
    actor_id: int,
    event_type: str,
    summary: str,
    payload: Dict[str, Any],
    target_type: str = "assessment_session",
    target_id: Optional[str] = None,
    batch_id: Optional[str] = None,
) -> None:
    db.add(
        AssessmentEvent(
            session_id=session_id,
            event_type=event_type,
            target_type=target_type,
            target_id=target_id if target_id is not None else str(session_id),
            summary=summary,
            payload=payload,
            batch_id=batch_id,
            actor_id=actor_id,
        )
    )


# --------------------------------------------------------------------------- #
# 布置:一键布置 / 再布置 / 布置预览(单事务冻结)
# --------------------------------------------------------------------------- #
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
            composition_version_id=version.id,
            source_type="composition",
            source_ref={
                "composition_id": version.composition_id,
                "composition_version_id": version.id,
                "version_no": version.version_no,
            },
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
                "composition_version_id": version.id,
                "classroom_ids": list(dict.fromkeys(classroom_ids)),
                "student_ids": list(dict.fromkeys(student_ids)),
            },
            event_summary=f"Assigned composition version {version.version_no}",
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    detail = await crud_assessment.assessment.get_session_detail(
        db, session_id=session.id, owner=owner
    )
    assert detail is not None
    return _session_detail(detail)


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
    return _session_detail(detail)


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

    merged = _merge_settings(
        _settings_for(session),
        settings_patch,
        item_keys=[item.item_key for item in session.version.items],
    )
    try:
        # 条件更新:与 start_grading 的 revision CAS 互斥,避免批改开始后错题设置仍被改写
        upd = await db.execute(
            update(AssessmentSession)
            .where(
                AssessmentSession.id == session.id,
                AssessmentSession.revision == session.revision,
                AssessmentSession.grading_status == session.grading_status,
            )
            .values(
                settings=_settings_json(merged),
                revision=AssessmentSession.revision + 1,
                updated_by=actor.id,
            )
        )
        if upd.rowcount == 0:
            raise Conflict("批改状态已变更,请刷新后重试")
        await _write_event(
            db,
            session_id=session.id,
            actor_id=actor.id,
            event_type="settings_updated",
            summary="Updated session settings",
            payload={"settings": _settings_json(merged)},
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
    return _session_detail(detail)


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
    if purpose not in _PURPOSE_PRESETS:
        raise Invalid("不支持的类型,只能是考试、作业或练习")
    preset = _PURPOSE_PRESETS[purpose]

    # settings:purpose 预设 + 按标签推导的默认排除条目 + 教师覆盖
    item_keys = [item.item_key for item in items]
    default_excluded = await _default_excluded_item_keys(
        db, [(item.item_key, item.source_question_id) for item in items]
    )
    base = AssessmentSessionSettings(
        record_mistakes=preset["record_mistakes"],
        mistake_excluded_item_keys=default_excluded,
    )
    settings = _merge_settings(base, settings_patch, item_keys=item_keys)

    session = AssessmentSession(
        version_id=version_row.id,
        owner_type=owner.owner_type,
        owner_id=owner.owner_id,
        purpose=purpose,
        name=session_name,
        delivery_status=DeliveryStatus.CLOSED.value,
        grading_status=GradingStatus.NOT_STARTED.value,
        attempt_limit=preset["attempt_limit"],
        settings=_settings_json(settings),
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

    await _write_event(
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


# --------------------------------------------------------------------------- #
# 学生 / 班级名册
# --------------------------------------------------------------------------- #
async def create_student(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    student_no: str,
    name: str,
    user_id: Optional[int],
    actor: User,
) -> Student:
    """在空间名册中新建学生(学号空间内唯一;可选绑定系统用户,空间内一人一档)。"""
    if await crud_assessment.assessment.get_student_by_no(
        db, owner=owner, student_no=student_no
    ):
        raise Conflict("学号已存在", ErrorCode.ASSESSMENT_STUDENT_NO_EXISTS)
    if user_id is not None:
        if await db.get(User, user_id) is None:
            raise Invalid("绑定的用户不存在")
        if await crud_assessment.assessment.get_student_by_user(
            db, owner=owner, user_id=user_id
        ):
            raise Conflict("该用户已在该空间绑定学生")
    student = Student(
        owner_type=owner.owner_type,
        owner_id=owner.owner_id,
        student_no=student_no,
        name=name,
        user_id=user_id,
        created_by=actor.id,
        updated_by=actor.id,
    )
    db.add(student)
    await db.commit()
    await db.refresh(student)
    return student


async def list_students(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    keyword: Optional[str] = None,
    classroom_id: Optional[int] = None,
    unassigned: bool = False,
    page: int = 1,
    page_size: int = 50,
) -> Dict[str, Any]:
    """分页列出空间内学生,并附上每名学生所在的班级。"""
    students, total = await crud_assessment.assessment.list_students(
        db,
        owner=owner,
        keyword=keyword,
        classroom_id=classroom_id,
        unassigned=unassigned,
        page=page,
        page_size=page_size,
    )
    classrooms = await crud_assessment.assessment.classrooms_by_student(
        db, student_ids=[s.id for s in students]
    )
    return {
        "items": [
            {
                "id": s.id,
                "owner_type": s.owner_type,
                "owner_id": s.owner_id,
                "user_id": s.user_id,
                "student_no": s.student_no,
                "name": s.name,
                "classrooms": [{"id": c.id, "name": c.name} for c in classrooms.get(s.id, [])],
            }
            for s in students
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


async def update_student(
    db: AsyncSession,
    *,
    student: Student,
    student_no: Optional[str],
    name: Optional[str],
    actor: User,
) -> Student:
    """修改学号 / 姓名。已布置的作业和考试保留布置时冻结的姓名学号,不随之改变。"""
    if student_no is not None:
        student_no = student_no.strip()
        if not student_no:
            raise Invalid("学号不能为空")
        if student_no != student.student_no:
            if await crud_assessment.assessment.get_student_by_no(
                db, owner=OwnerRef.of(student), student_no=student_no
            ):
                raise Conflict("学号已存在", ErrorCode.ASSESSMENT_STUDENT_NO_EXISTS)
            student.student_no = student_no
    if name is not None:
        name = name.strip()
        if not name:
            raise Invalid("姓名不能为空")
        student.name = name
    student.updated_by = actor.id
    await db.commit()
    await db.refresh(student)
    return student


async def delete_student(db: AsyncSession, *, student: Student) -> None:
    """删除学生档案(班级成员关系随之级联删除)。

    只要布置过作业 / 考试 / 练习就拒绝:删除会让历史成绩失去归属、错题本丢失,
    这类学生应当移出班级而不是删除。
    """
    if await crud_assessment.assessment.student_has_participations(db, student_id=student.id):
        raise Conflict(
            "该学生已有作业或考试记录,不能删除", ErrorCode.ASSESSMENT_STUDENT_HAS_RECORDS
        )
    await db.delete(student)
    await db.commit()


async def create_students_batch(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    students: Sequence[Dict[str, Any]],
    classroom_id: Optional[int],
    actor: User,
) -> Dict[str, Any]:
    """批量导入 / 粘贴名单(单事务):

    - 同一批内学号重复时以第一次出现为准;
    - 空间内已存在的学号直接复用原档案(不改名、不报错),便于重复粘贴同一份名单;
    - 指定 classroom_id 时把本批全部学生(含复用的)追加进该班级,已在班内的跳过。
    """
    classroom: Optional[Classroom] = None
    if classroom_id is not None:
        classroom = await crud_assessment.assessment.get_classroom(db, classroom_id=classroom_id)
        if classroom is None or not owner.matches(classroom):
            raise NotFound("Classroom not found")

    # 1. 批内去重(保留首次出现的顺序)
    unique_rows: Dict[str, Dict[str, Any]] = {}
    for row in students:
        no = str(row["student_no"]).strip()
        name = str(row["name"]).strip()
        if not no or not name:
            raise Invalid("学号和姓名不能为空")
        unique_rows.setdefault(no, {"student_no": no, "name": name})

    # 2. 复用空间内已存在的学号
    existing = {
        s.student_no: s
        for s in await crud_assessment.assessment.list_students_by_nos(
            db, owner=owner, student_nos=list(unique_rows.keys())
        )
    }

    try:
        ordered: List[Student] = []
        created_count = 0
        for no, row in unique_rows.items():
            student = existing.get(no)
            if student is None:
                student = Student(
                    owner_type=owner.owner_type,
                    owner_id=owner.owner_id,
                    student_no=no,
                    name=row["name"],
                    created_by=actor.id,
                    updated_by=actor.id,
                )
                db.add(student)
                created_count += 1
            ordered.append(student)
        await db.flush()

        # 3. 可选:加入班级(跳过已是成员的学生)
        if classroom is not None:
            member_ids = {
                m.student_id
                for m in await crud_assessment.assessment.list_classroom_members(
                    db, classroom_id=classroom.id
                )
            }
            for student in ordered:
                if student.id not in member_ids:
                    db.add(ClassroomStudent(classroom_id=classroom.id, student_id=student.id))
                    member_ids.add(student.id)
            classroom.updated_by = actor.id
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    for student in ordered:
        await db.refresh(student)
    return {
        "created_count": created_count,
        "existing_count": len(ordered) - created_count,
        "items": ordered,
    }


async def create_classroom(
    db: AsyncSession, *, owner: OwnerRef, name: str, actor: User
) -> Dict[str, Any]:
    """在空间内新建班级 / 分组(名称空间内唯一)。"""
    if await crud_assessment.assessment.get_classroom_by_name(db, owner=owner, name=name):
        raise Conflict("班级名称已存在", ErrorCode.ASSESSMENT_CLASSROOM_NAME_EXISTS)
    classroom = Classroom(
        owner_type=owner.owner_type,
        owner_id=owner.owner_id,
        name=name,
        created_by=actor.id,
        updated_by=actor.id,
    )
    db.add(classroom)
    await db.commit()
    await db.refresh(classroom)
    return _classroom_read(classroom, 0)


async def list_classrooms(db: AsyncSession, *, owner: OwnerRef) -> List[Dict[str, Any]]:
    """列出空间内班级(附成员人数)。"""
    classrooms = await crud_assessment.assessment.list_classrooms(db, owner=owner)
    counts = await crud_assessment.assessment.classroom_member_counts(
        db, classroom_ids=[c.id for c in classrooms]
    )
    return [_classroom_read(c, counts.get(c.id, 0)) for c in classrooms]


def _classroom_read(classroom: Classroom, member_count: int) -> Dict[str, Any]:
    return {
        "id": classroom.id,
        "owner_type": classroom.owner_type,
        "owner_id": classroom.owner_id,
        "name": classroom.name,
        "member_count": member_count,
    }


async def update_classroom(
    db: AsyncSession, *, classroom: Classroom, name: str, actor: User
) -> Dict[str, Any]:
    """班级改名(名称空间内唯一)。已布置的作业和考试保留布置时冻结的班级名。"""
    name = name.strip()
    if not name:
        raise Invalid("班级名称不能为空")
    if name != classroom.name and await crud_assessment.assessment.get_classroom_by_name(
        db, owner=OwnerRef.of(classroom), name=name
    ):
        raise Conflict("班级名称已存在", ErrorCode.ASSESSMENT_CLASSROOM_NAME_EXISTS)
    classroom.name = name
    classroom.updated_by = actor.id
    await db.commit()
    await db.refresh(classroom)
    return await _classroom_read_with_count(db, classroom)


async def delete_classroom(db: AsyncSession, *, classroom: Classroom) -> None:
    """删除班级:只解除成员关系,学生档案与历史成绩(含冻结的班级名)都保留。"""
    await db.delete(classroom)
    await db.commit()


async def add_classroom_students(
    db: AsyncSession, *, classroom: Classroom, student_ids: Sequence[int], actor: User
) -> Dict[str, Any]:
    """把已有学生加入班级(已在班内的跳过);学生必须与班级属于同一空间(不变量)。"""
    owner = OwnerRef.of(classroom)
    unique_ids = list(dict.fromkeys(student_ids))
    found = {
        s.id: s
        for s in await crud_assessment.assessment.list_students_by_ids(db, student_ids=unique_ids)
    }
    for sid in unique_ids:
        student = found.get(sid)
        if student is None or not owner.matches(student):
            raise Unprocessable("学生不存在或不属于该空间")
    member_ids = {
        m.student_id
        for m in await crud_assessment.assessment.list_classroom_members(
            db, classroom_id=classroom.id
        )
    }
    for sid in unique_ids:
        if sid not in member_ids:
            db.add(ClassroomStudent(classroom_id=classroom.id, student_id=sid))
    classroom.updated_by = actor.id
    await db.commit()
    await db.refresh(classroom)
    return await _classroom_read_with_count(db, classroom)


async def remove_classroom_student(
    db: AsyncSession, *, classroom: Classroom, student_id: int, actor: User
) -> None:
    """把学生移出班级(幂等);学生档案与成绩不受影响。"""
    await db.execute(
        delete(ClassroomStudent).where(
            ClassroomStudent.classroom_id == classroom.id,
            ClassroomStudent.student_id == student_id,
        )
    )
    classroom.updated_by = actor.id
    await db.commit()


async def _classroom_read_with_count(db: AsyncSession, classroom: Classroom) -> Dict[str, Any]:
    counts = await crud_assessment.assessment.classroom_member_counts(
        db, classroom_ids=[classroom.id]
    )
    return _classroom_read(classroom, counts.get(classroom.id, 0))


# --------------------------------------------------------------------------- #
# 评分状态机(session.revision 乐观锁)
# --------------------------------------------------------------------------- #
async def _transition_grading(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    from_status: GradingStatus,
    to_status: GradingStatus,
    actor: User,
) -> None:
    upd = await db.execute(
        update(AssessmentSession)
        .where(
            AssessmentSession.id == session.id,
            AssessmentSession.grading_status == from_status.value,
            AssessmentSession.revision == session.revision,
        )
        .values(
            grading_status=to_status.value,
            revision=AssessmentSession.revision + 1,
            updated_by=actor.id,
        )
    )
    if upd.rowcount == 0:
        raise Conflict("批改状态已变更,请刷新后重试")


async def _ensure_grading_started(
    db: AsyncSession, *, session: AssessmentSession, actor: User, reason: str
) -> None:
    """首次录分 / 导分时自动 not_started → in_progress(教师无需手动“开始评分”)。

    - 条件更新只看状态不看 revision:两位老师同时录第一笔分时,后到者 rowcount=0 但状态
      已是 in_progress,属于正常情况,不报冲突;
    - revision 仍 +1,使并发中的 settings 修改(CAS revision + not_started)必然失败,
      从而保证“录入第一个分数后错题设置锁定”;
    - 状态已是 finalized 时拒绝(调用方通常已先拦截,这里兜底并发定稿)。
    不 commit,由调用方负责事务。
    """
    upd = await db.execute(
        update(AssessmentSession)
        .where(
            AssessmentSession.id == session.id,
            AssessmentSession.grading_status == GradingStatus.NOT_STARTED.value,
        )
        .values(
            grading_status=GradingStatus.IN_PROGRESS.value,
            revision=AssessmentSession.revision + 1,
            updated_by=actor.id,
        )
    )
    if upd.rowcount:
        await _write_event(
            db,
            session_id=session.id,
            actor_id=actor.id,
            event_type="grading_started",
            summary="Started grading automatically on first grade entry",
            payload={"from": "not_started", "to": "in_progress", "auto": True, "reason": reason},
        )
        return
    current = (
        await db.execute(
            select(AssessmentSession.grading_status).where(AssessmentSession.id == session.id)
        )
    ).scalar_one()
    if current == GradingStatus.FINALIZED.value:
        raise Conflict("已完成批改,不能再修改成绩")


async def start_grading(
    db: AsyncSession, *, owner: OwnerRef, session_id: int, actor: User
) -> AssessmentSession:
    """not_started → in_progress:要求至少一个参与者与一个条目。"""
    session = await crud_assessment.assessment.get_session_detail(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")
    if session.grading_status != GradingStatus.NOT_STARTED.value:
        raise Conflict("只有未开始评分的投放可以开始录分")
    if not session.participations:
        raise Invalid("投放没有参与者,无法开始录分")
    if not session.version.items:
        raise Invalid("投放没有条目,无法开始录分")

    new_revision = session.revision + 1
    try:
        await _transition_grading(
            db,
            session=session,
            from_status=GradingStatus.NOT_STARTED,
            to_status=GradingStatus.IN_PROGRESS,
            actor=actor,
        )
        await _write_event(
            db,
            session_id=session.id,
            actor_id=actor.id,
            event_type="grading_started",
            summary="Started grading",
            payload={
                "from": "not_started",
                "to": "in_progress",
                "revision": new_revision,
            },
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    detail = await crud_assessment.assessment.get_session_detail(
        db, session_id=session_id, owner=owner
    )
    assert detail is not None
    return _session_detail(detail)


def _attempt_graded_count(
    attempt: Optional[AssessmentAttempt], items: List[AssessmentItem]
) -> int:
    """某次作答中「已完整评分(GRADED 且有分)」的条目数,直接从评分历史重算。"""
    if attempt is None:
        return 0
    item_ids = {item.id for item in items}
    responses = {r.item_id: r for r in attempt.responses if r.item_id in item_ids}
    graded = 0
    for item in items:
        response = responses.get(item.id)
        latest = _latest_grade(response) if response is not None else None
        if (
            latest is not None
            and latest.status == GradeStatus.GRADED.value
            and latest.score is not None
        ):
            graded += 1
    return graded


# 定稿完整性校验时排除的出勤状态:缺考 / 请假不参与评分。
_UNGRADED_ATTENDANCE = frozenset(
    {AttendanceStatus.ABSENT.value, AttendanceStatus.EXCUSED.value}
)


async def finalize_grading(
    db: AsyncSession, *, owner: OwnerRef, session_id: int, actor: User
) -> AssessmentSession:
    """in_progress → finalized。要求每个应评参与者已完整评分;finalized 之后写入被拒。"""
    session = await crud_assessment.assessment.get_gradebook_session(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")
    if session.grading_status != GradingStatus.IN_PROGRESS.value:
        raise Conflict("尚未录入任何成绩,无法完成批改")

    items = list(session.version.items)
    item_count = len(items)
    incomplete: List[str] = []
    for participation in session.participations:
        if participation.attendance_status in _UNGRADED_ATTENDANCE:
            continue
        if participation.status == ParticipationStatus.WITHDRAWN.value:
            continue
        attempt = participation.attempts[-1] if participation.attempts else None
        if _attempt_graded_count(attempt, items) < item_count:
            incomplete.append(participation.participant_key)
    if incomplete:
        raise Conflict(f"还有 {len(incomplete)} 名学生没有录完分,无法完成批改")

    new_revision = session.revision + 1
    try:
        await _transition_grading(
            db,
            session=session,
            from_status=GradingStatus.IN_PROGRESS,
            to_status=GradingStatus.FINALIZED,
            actor=actor,
        )
        await _write_event(
            db,
            session_id=session.id,
            actor_id=actor.id,
            event_type="grading_finalized",
            summary="Finalized grading",
            payload={
                "from": "in_progress",
                "to": "finalized",
                "revision": new_revision,
            },
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    detail = await crud_assessment.assessment.get_session_detail(
        db, session_id=session_id, owner=owner
    )
    assert detail is not None
    return _session_detail(detail)


async def reopen_grading(
    db: AsyncSession, *, owner: OwnerRef, session_id: int, actor: User
) -> Dict[str, Any]:
    """finalized → in_progress:撤销“完成批改”,允许继续修改成绩(如录错、申诉改分)。

    以 session.revision 做乐观锁;每次重开写一条 grading_reopened 事件,留存操作人与时间。
    错题设置仍保持锁定(状态回到 in_progress,不会回到 not_started)。
    """
    session = await crud_assessment.assessment.get_session_scoped(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")
    if session.grading_status != GradingStatus.FINALIZED.value:
        raise Conflict("只有完成批改后才能重新打开")

    new_revision = session.revision + 1
    try:
        await _transition_grading(
            db,
            session=session,
            from_status=GradingStatus.FINALIZED,
            to_status=GradingStatus.IN_PROGRESS,
            actor=actor,
        )
        await _write_event(
            db,
            session_id=session.id,
            actor_id=actor.id,
            event_type="grading_reopened",
            summary="Reopened grading",
            payload={"from": "finalized", "to": "in_progress", "revision": new_revision},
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
    return _session_detail(detail)


# --------------------------------------------------------------------------- #
# 追加式评分(attempt.revision 乐观锁)
# --------------------------------------------------------------------------- #
def _validate_score(score: Decimal, max_score: Decimal) -> Decimal:
    if score < 0:
        raise Invalid("分值不能为负")
    if score > max_score:
        raise Invalid(f"分值不能超过该条目满分 {max_score}")
    exponent = score.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -SCORE_SCALE:
        raise Invalid("分值精度最多两位小数")
    return score


def _default_outcome(score: Optional[Decimal], max_score: Decimal) -> str:
    """默认判定:full=correct、zero=incorrect、middle=partial、无分/满分为0=unscored。"""
    if score is None or max_score <= 0:
        return GradeOutcome.UNSCORED.value
    if score >= max_score:
        return GradeOutcome.CORRECT.value
    if score <= 0:
        return GradeOutcome.INCORRECT.value
    return GradeOutcome.PARTIAL.value


def _latest_grade(response: AssessmentResponse) -> Optional[ResponseGrade]:
    if not response.grades:
        return None
    return max(response.grades, key=lambda g: g.revision)


def _attempt_read(
    attempt: AssessmentAttempt, items: List[AssessmentItem]
) -> Dict[str, Any]:
    item_ids = {item.id for item in items}
    responses = {r.item_id: r for r in attempt.responses if r.item_id in item_ids}
    grade_rows: List[Dict[str, Any]] = []
    for item in items:
        response = responses.get(item.id)
        grade = _latest_grade(response) if response is not None else None
        grade_rows.append(
            {
                "item_id": item.id,
                "item_key": item.item_key,
                "max_score": item.max_score,
                "response_id": response.id if response is not None else None,
                "score": grade.score if grade is not None else None,
                "outcome": grade.outcome if grade is not None else None,
                "grade_revision": grade.revision if grade is not None else 0,
                "status": response.status if response is not None else "unanswered",
            }
        )
    return {
        "attempt_id": attempt.id,
        "participation_id": attempt.participation_id,
        "attempt_no": attempt.attempt_no,
        "status": attempt.status,
        "revision": attempt.revision,
        "total_score": attempt.total_score,
        "max_score": attempt.max_score,
        "answered_count": attempt.answered_count,
        "graded_count": attempt.graded_count,
        "grades": grade_rows,
    }


async def _apply_grades_to_attempt(
    db: AsyncSession,
    *,
    attempt: AssessmentAttempt,
    version: AssessmentVersion,
    expected_revision: int,
    normalized: List[
        Tuple[int, Optional[Decimal], Optional[str], Optional[Dict[str, Any]], str]
    ],
    actor: User,
) -> List[Dict[str, Any]]:
    """低层录分工作单元:attempt.revision CAS + 逐条懒建 Response + 追加 ResponseGrade +
    重算 attempt 缓存。**不写事件、不 commit**,由调用方负责事务与审计。"""
    cas = await db.execute(
        update(AssessmentAttempt)
        .where(
            AssessmentAttempt.id == attempt.id,
            AssessmentAttempt.revision == expected_revision,
        )
        .values(revision=AssessmentAttempt.revision + 1)
    )
    if cas.rowcount == 0:
        raise Conflict("成绩版本冲突,请刷新后重试")

    item_map = {item.id: item for item in version.items}
    responses = {r.item_id: r for r in attempt.responses}
    changes: List[Dict[str, Any]] = []
    # 本轮新增评分按 item 记录,重算缓存时优先取它,避免对新建 Response 触发懒加载。
    new_grade_by_item: Dict[int, ResponseGrade] = {}
    for item_id, score, outcome, feedback, method in normalized:
        item = item_map[item_id]
        response = responses.get(item_id)
        if response is None:
            # 线下懒建空 Response。
            response = AssessmentResponse(
                attempt_id=attempt.id,
                item_id=item_id,
                status=ResponseStatus.ANSWERED.value,
                revision=1,
            )
            db.add(response)
            await db.flush()
            responses[item_id] = response
            prev_grade_id = None
            next_rev = 1
        else:
            prev = _latest_grade(response)
            prev_grade_id = prev.id if prev is not None else None
            next_rev = (prev.revision + 1) if prev is not None else 1
            response.status = ResponseStatus.ANSWERED.value
            response.revision = response.revision + 1

        grade = ResponseGrade(
            response_id=response.id,
            revision=next_rev,
            status=GradeStatus.GRADED.value
            if score is not None
            else GradeStatus.PENDING.value,
            outcome=outcome,
            score=score,
            max_score=item.max_score,
            grading_method=method,
            grader_id=actor.id,
            feedback=feedback,
            supersedes_grade_id=prev_grade_id,
        )
        db.add(grade)
        new_grade_by_item[item_id] = grade

        # 同步维护学生个人错题本(仅当参与者绑定了名册学生且条目可追溯原题时;
        # 是否沉淀、阈值与排除条目由投放 settings 决定,见 _sync_student_mistake)
        participation = attempt.participation
        if (
            participation is not None
            and participation.student_id is not None
            and item.source_question_id is not None
            and score is not None
        ):
            session_obj = participation.session
            if session_obj is not None:
                await _sync_student_mistake(
                    db,
                    settings=_settings_for(session_obj),
                    item=item,
                    student_id=participation.student_id,
                    session_id=session_obj.id,
                    score=score,
                )

        changes.append(
            {
                "item_id": item_id,
                "score": str(score) if score is not None else None,
                "outcome": outcome,
                "revision": next_rev,
            }
        )

    await db.flush()
    await _resolve_suggestions(
        db, attempt_id=attempt.id, grades=new_grade_by_item, actor=actor
    )

    # 重算 attempt 缓存:仅统计已 GRADED 且有分的最新评分。
    graded_total = Decimal("0")
    graded_count = 0
    answered_count = 0
    for item in version.items:
        response = responses.get(item.id)
        if response is None:
            continue
        if response.status == ResponseStatus.ANSWERED.value:
            answered_count += 1
        # 本轮改动的 item 用新评分;未改动的 item 走 eager 加载的历史(不触发 IO)。
        latest = new_grade_by_item.get(item.id)
        if latest is None:
            latest = _latest_grade(response)
        if (
            latest is not None
            and latest.status == GradeStatus.GRADED.value
            and latest.score is not None
        ):
            graded_total += latest.score
            graded_count += 1

    item_count = len(version.items)
    # version.total_score 理论上为 NOT NULL;若遇损坏行则拒绝录分,绝不把 max_score 覆盖为 None。
    if version.total_score is None:
        raise Unprocessable("评测版本满分缺失,数据损坏,无法录分")
    attempt.total_score = graded_total if graded_count > 0 else None
    attempt.max_score = version.total_score
    attempt.answered_count = answered_count
    attempt.graded_count = graded_count
    attempt.revision = expected_revision + 1
    if graded_count >= item_count and item_count > 0:
        attempt.status = AttemptStatus.GRADED.value
        attempt.graded_at = datetime.utcnow()
    elif graded_count > 0:
        attempt.status = AttemptStatus.GRADING.value
    else:
        attempt.status = AttemptStatus.IN_PROGRESS.value

    return changes


async def _resolve_suggestions(
    db: AsyncSession,
    *,
    attempt_id: int,
    grades: Dict[int, ResponseGrade],
    actor: User,
) -> None:
    """成绩写入后了结对应的 AI 建议:分数一致记为采纳,不同记为修改。

    放在唯一的写分路径里,一键确认、逐题录分、Excel 导入都能统计到建议的采纳情况。
    清除分数(score 为空)不算处理,建议保留待用。
    """
    scored = {item_id: grade for item_id, grade in grades.items() if grade.score is not None}
    if not scored:
        return
    suggestions = await db.scalars(
        select(GradeSuggestion).where(
            GradeSuggestion.attempt_id == attempt_id,
            GradeSuggestion.status == SuggestionStatus.PENDING.value,
            GradeSuggestion.item_id.in_(scored),
        )
    )
    now = datetime.utcnow()
    for suggestion in suggestions:
        grade = scored[suggestion.item_id]
        same = suggestion.score is not None and suggestion.score == grade.score
        suggestion.status = (SuggestionStatus.ACCEPTED if same else SuggestionStatus.MODIFIED).value
        suggestion.grade_id = grade.id
        suggestion.resolved_by = actor.id
        suggestion.resolved_at = now
    await db.flush()


async def append_grades(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    attempt_id: int,
    expected_revision: int,
    batch_id: Optional[str],
    items: List[Dict[str, Any]],
    actor: User,
) -> Dict[str, Any]:
    """追加式录分:attempt.revision CAS + 逐条懒建 Response + 追加 ResponseGrade + 重算缓存。"""
    attempt = await crud_assessment.assessment.get_attempt_for_grading(
        db, attempt_id=attempt_id, owner=owner
    )
    if attempt is None:
        raise NotFound("Assessment attempt not found")

    session = attempt.participation.session
    version = session.version
    if session.grading_status == GradingStatus.FINALIZED.value:
        raise Conflict("已完成批改,不能再修改成绩")

    item_map = {item.id: item for item in version.items}

    # 校验 items:去重、条目须属于本版本、分值范围与精度。
    seen: set[int] = set()
    normalized: List[
        Tuple[int, Optional[Decimal], Optional[str], Optional[Dict[str, Any]], str]
    ] = []
    for raw in items:
        item_id = raw["item_id"]
        if item_id in seen:
            raise Invalid("同一次录分中条目 id 不能重复")
        seen.add(item_id)
        item = item_map.get(item_id)
        if item is None:
            raise Unprocessable("条目不属于该评测版本")
        score = raw.get("score")
        if score is not None:
            score = _validate_score(Decimal(str(score)), item.max_score)
        outcome = raw.get("outcome") or _default_outcome(score, item.max_score)
        method = raw.get("grading_method") or GradingMethod.MANUAL.value
        feedback = raw.get("feedback")
        normalized.append((item_id, score, outcome, feedback, method))

    requested = [
        {"item_id": iid, "score": str(s) if s is not None else None, "outcome": o}
        for iid, s, o, _f, _m in normalized
    ]

    # batch_id 只允许重放完全相同的请求。
    if batch_id is not None:
        existing = await crud_assessment.assessment.get_event_by_batch(
            db, session_id=session.id, batch_id=batch_id
        )
        if existing is not None:
            payload = existing.payload or {}
            if (
                existing.target_type != "assessment_attempt"
                or existing.target_id != str(attempt.id)
                or payload.get("expected_revision") != expected_revision
                or payload.get("requested_items") != requested
            ):
                raise Conflict("batch_id 已用于其他录分请求")
            return _attempt_read(attempt, version.items)

    try:
        # 未录分的任务在第一笔成绩写入时自动进入“录分中”
        if session.grading_status == GradingStatus.NOT_STARTED.value:
            await _ensure_grading_started(db, session=session, actor=actor, reason="grades")
        changes = await _apply_grades_to_attempt(
            db,
            attempt=attempt,
            version=version,
            expected_revision=expected_revision,
            normalized=normalized,
            actor=actor,
        )

        await _write_event(
            db,
            session_id=session.id,
            actor_id=actor.id,
            event_type="grades_appended",
            summary=f"Appended grades for attempt {attempt.id}",
            payload={
                "batch_id": batch_id,
                "expected_revision": expected_revision,
                "new_revision": attempt.revision,
                "total_score": str(attempt.total_score)
                if attempt.total_score is not None
                else None,
                "requested_items": requested,
                "changes": changes,
            },
            target_type="assessment_attempt",
            target_id=str(attempt.id),
            batch_id=batch_id,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    # 起始加载时 attempt.responses 已被 eager 载入(可能为空);清出身份映射,
    # 确保重新读取拿到刚追加的 Response / Grade(不依赖 expire_on_commit 行为)。
    db.expunge_all()
    refreshed = await crud_assessment.assessment.get_attempt_for_grading(
        db, attempt_id=attempt_id, owner=owner
    )
    assert refreshed is not None
    return _attempt_read(refreshed, refreshed.participation.session.version.items)


# --------------------------------------------------------------------------- #
# gradebook 读取 / item 统计
# --------------------------------------------------------------------------- #
async def get_gradebook(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    session_id: int,
    page: int = 1,
    page_size: int = 50,
    group_label: Optional[str] = None,
    ungrouped: bool = False,
) -> Dict[str, Any]:
    session = await crud_assessment.assessment.get_gradebook_session(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")

    items = list(session.version.items)
    # 多班联考时按班级(group_label)或“未分班”筛选;分页基于筛选后的名单。
    participations = _filter_participations(
        session.participations, group_label=group_label, ungrouped=ungrouped
    )
    total = len(participations)
    start = (page - 1) * page_size
    page_slice = participations[start : start + page_size]

    rows: List[Dict[str, Any]] = []
    for participation in page_slice:
        attempt = participation.attempts[-1] if participation.attempts else None
        responses = (
            {r.item_id: r for r in attempt.responses} if attempt is not None else {}
        )
        scores: List[Dict[str, Any]] = []
        for item in items:
            response = responses.get(item.id)
            grade = _latest_grade(response) if response is not None else None
            scores.append(
                {
                    "item_id": item.id,
                    "score": grade.score if grade is not None else None,
                    "outcome": grade.outcome if grade is not None else None,
                }
            )
        rows.append(
            {
                "participation_id": participation.id,
                "participant_key": participation.participant_key,
                "display_name": participation.display_name,
                "identifier": participation.identifier,
                "group_label": participation.group_label,
                "attendance_status": participation.attendance_status,
                "participation_status": participation.status,
                "attempt_id": attempt.id if attempt is not None else None,
                "attempt_revision": attempt.revision if attempt is not None else 0,
                "attempt_status": attempt.status if attempt is not None else None,
                "total_score": attempt.total_score if attempt is not None else None,
                "graded_count": attempt.graded_count if attempt is not None else 0,
                "scores": scores,
            }
        )

    return {
        "session_id": session.id,
        "grading_status": session.grading_status,
        "delivery_status": session.delivery_status,
        "revision": session.revision,
        "total_score": session.version.total_score,
        "item_count": len(items),
        "items": [_item_read(item) for item in items],
        "participants": rows,
        "page": page,
        "page_size": page_size,
        "total": total,
        "group_labels": _group_labels(session.participations),
    }


def _filter_participations(
    participations: Sequence[AssessmentParticipation],
    *,
    group_label: Optional[str] = None,
    ungrouped: bool = False,
) -> List[AssessmentParticipation]:
    """按分组筛选参与者:ungrouped=True 只取“未分班”;否则 group_label 非空时只取该班;都没给则全员。"""
    if ungrouped:
        return [p for p in participations if p.group_label is None]
    if group_label is not None:
        return [p for p in participations if p.group_label == group_label]
    return list(participations)


def _is_counted(participation: AssessmentParticipation) -> bool:
    """是否为应评参与者:排除缺考 / 请假 / 已退出。"""
    if participation.attendance_status in _UNGRADED_ATTENDANCE:
        return False
    return participation.status != ParticipationStatus.WITHDRAWN.value


def _collect_session_item_scores(
    session: AssessmentSession,
    participations: Optional[Sequence[AssessmentParticipation]] = None,
) -> Tuple[List[AssessmentItem], Dict[int, List[Decimal]], int]:
    """收集场次内各条目的有效最新评分列表与应评参与人数。

    口径:排除缺考/请假/已退出参与者,且只计状态为 GRADED 且有分的最新评分。
    participations 传入时只统计该子集(按班级筛选),否则统计全员。
    """
    items = list(session.version.items)
    graded_by_item: Dict[int, List[Decimal]] = {item.id: [] for item in items}
    counted = 0
    for participation in (
        session.participations if participations is None else participations
    ):
        if not _is_counted(participation):
            continue
        counted += 1
        attempt = participation.attempts[-1] if participation.attempts else None
        if attempt is None:
            continue
        for response in attempt.responses:
            if response.item_id not in graded_by_item:
                continue
            latest = _latest_grade(response)
            if (
                latest is not None
                and latest.status == GradeStatus.GRADED.value
                and latest.score is not None
            ):
                graded_by_item[response.item_id].append(latest.score)
    return items, graded_by_item, counted


async def get_item_statistics(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    session_id: int,
    group_label: Optional[str] = None,
    ungrouped: bool = False,
) -> Dict[str, Any]:
    """按条目聚合:分母为该条目已评分(有分)的作答数;可按班级筛选。"""
    session = await crud_assessment.assessment.get_gradebook_session(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")

    items, graded_by_item, counted = _collect_session_item_scores(
        session,
        _filter_participations(
            session.participations, group_label=group_label, ungrouped=ungrouped
        ),
    )

    stats: List[Dict[str, Any]] = []
    for item in items:
        scores = graded_by_item[item.id]
        denominator = len(scores)
        if denominator:
            avg = (sum(scores, Decimal("0")) / Decimal(denominator)).quantize(
                Decimal("0.01")
            )
            full_marks = sum(1 for s in scores if s >= item.max_score)
            incorrect = sum(1 for s in scores if s <= 0)
            # 失分率:未拿满分的比例(相对已评分作答)。
            error_rate = (
                Decimal(denominator - full_marks) / Decimal(denominator)
            ).quantize(Decimal("0.0001"))
            stats.append(
                {
                    "item_id": item.id,
                    "item_key": item.item_key,
                    "position": item.position,
                    "item_type": item.item_type,
                    "stem_preview": _item_stem(item),
                    "max_score": item.max_score,
                    "graded_count": denominator,
                    "average_score": avg,
                    "min_score": min(scores),
                    "max_score_awarded": max(scores),
                    "full_marks_count": full_marks,
                    "incorrect_count": incorrect,
                    "error_rate": error_rate,
                }
            )
        else:
            stats.append(
                {
                    "item_id": item.id,
                    "item_key": item.item_key,
                    "position": item.position,
                    "item_type": item.item_type,
                    "stem_preview": _item_stem(item),
                    "max_score": item.max_score,
                    "graded_count": 0,
                    "average_score": None,
                    "min_score": None,
                    "max_score_awarded": None,
                    "full_marks_count": 0,
                    "incorrect_count": 0,
                    "error_rate": None,
                }
            )

    return {
        "session_id": session.id,
        "grading_status": session.grading_status,
        "participation_count": counted,
        "items": stats,
    }


async def get_knowledge_point_statistics(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    session_id: int,
    group_label: Optional[str] = None,
    ungrouped: bool = False,
) -> Dict[str, Any]:
    """按知识点聚合场次学情:通过 item.source_question_id 关联知识点,按得分率升序返回。

    可按班级筛选;多班联考(>1 个分组)时附带全员口径的各班对比 group_comparisons。
    """
    session = await crud_assessment.assessment.get_gradebook_session(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")

    items, graded_by_item, counted = _collect_session_item_scores(
        session,
        _filter_participations(
            session.participations, group_label=group_label, ungrouped=ungrouped
        ),
    )

    # 批量加载题目 -> 知识点映射,避免逐题 N+1 查询
    question_ids = sorted(
        {item.source_question_id for item in items if item.source_question_id is not None}
    )
    kps_by_question: Dict[int, List[KnowledgePoint]] = {}
    if question_ids:
        rows = await db.execute(
            select(question_knowledge_points.c.question_id, KnowledgePoint)
            .join(
                KnowledgePoint,
                KnowledgePoint.id == question_knowledge_points.c.knowledge_point_id,
            )
            .where(question_knowledge_points.c.question_id.in_(question_ids))
            .order_by(KnowledgePoint.id)
        )
        for qid, kp in rows.all():
            kps_by_question.setdefault(int(qid), []).append(kp)

    # 按知识点累加各关联条目的得分与满分
    buckets: Dict[int, Dict[str, Any]] = {}
    untagged_item_count = 0

    for item in items:
        kps = (
            kps_by_question.get(item.source_question_id, [])
            if item.source_question_id is not None
            else []
        )
        if not kps:
            untagged_item_count += 1
            continue

        scores = graded_by_item[item.id]
        graded_n = len(scores)
        earned = sum(scores, Decimal("0"))
        possible = item.max_score * Decimal(graded_n)
        full_marks = sum(1 for s in scores if s >= item.max_score)
        incorrect = sum(1 for s in scores if s <= 0)

        for kp in kps:
            bucket = buckets.get(kp.id)
            if bucket is None:
                bucket = {
                    "kp": kp,
                    "item_ids": [],
                    "source_question_ids": set(),
                    "graded_instances": 0,
                    "earned_score": Decimal("0"),
                    "possible_score": Decimal("0"),
                    "full_marks_instances": 0,
                    "incorrect_instances": 0,
                }
                buckets[kp.id] = bucket
            bucket["item_ids"].append(item.id)
            if item.source_question_id is not None:
                bucket["source_question_ids"].add(item.source_question_id)
            bucket["graded_instances"] += graded_n
            bucket["earned_score"] += earned
            bucket["possible_score"] += possible
            bucket["full_marks_instances"] += full_marks
            bucket["incorrect_instances"] += incorrect

    kp_rows: List[Dict[str, Any]] = []
    for kp_id, b in buckets.items():
        kp = b["kp"]
        graded_instances = b["graded_instances"]
        earned_score = b["earned_score"].quantize(Decimal("0.01"))
        possible_score = b["possible_score"].quantize(Decimal("0.01"))
        if graded_instances > 0 and possible_score > 0:
            score_rate = (earned_score / possible_score).quantize(Decimal("0.0001"))
            error_rate = (
                Decimal(graded_instances - b["full_marks_instances"])
                / Decimal(graded_instances)
            ).quantize(Decimal("0.0001"))
        else:
            score_rate = None
            error_rate = None

        kp_rows.append(
            {
                "knowledge_point_id": kp_id,
                "name": kp.name,
                "slug": kp.slug,
                "parent_id": kp.parent_id,
                "question_count": len(b["item_ids"]),
                "item_ids": b["item_ids"],
                "source_question_ids": sorted(b["source_question_ids"]),
                "graded_instances": graded_instances,
                "earned_score": earned_score,
                "possible_score": possible_score,
                "score_rate": score_rate,
                "full_marks_instances": b["full_marks_instances"],
                "incorrect_instances": b["incorrect_instances"],
                "error_rate": error_rate,
            }
        )

    # 最薄弱(得分率最低)排最前面;无评分的知识点排末尾
    kp_rows.sort(
        key=lambda row: (
            row["score_rate"] is None,
            row["score_rate"] if row["score_rate"] is not None else Decimal("999"),
            row["knowledge_point_id"],
        )
    )

    return {
        "session_id": session.id,
        "grading_status": session.grading_status,
        "participation_count": counted,
        "untagged_item_count": untagged_item_count,
        "knowledge_points": kp_rows,
        "group_comparisons": _group_comparisons(session),
    }


def _group_comparisons(session: AssessmentSession) -> List[Dict[str, Any]]:
    """多班联考横向对比:按分组(布置时班级顺序,未分班排最后)聚合应评人数、已完整评分人数、
    平均总分、平均得分率与满分率。只有一个分组(单班 / 个人任务)时返回空列表。"""
    groups: Dict[Optional[str], List[AssessmentParticipation]] = {}
    for participation in session.participations:
        groups.setdefault(participation.group_label, []).append(participation)
    if len(groups) <= 1:
        return []

    version = session.version
    items = list(version.items)
    total_score = version.total_score
    ordered_keys = [k for k in groups if k is not None] + ([None] if None in groups else [])

    out: List[Dict[str, Any]] = []
    for key in ordered_keys:
        counted = [p for p in groups[key] if _is_counted(p)]
        # 只用“全部条目都已评分”的作答计算均分,避免半录分拉低平均值。
        totals: List[Decimal] = []
        for participation in counted:
            attempt = participation.attempts[-1] if participation.attempts else None
            if attempt is None or _attempt_graded_count(attempt, items) < len(items):
                continue
            totals.append(
                sum(
                    (
                        g.score
                        for g in (
                            _latest_grade(r) for r in attempt.responses
                        )
                        if g is not None and g.score is not None
                    ),
                    Decimal("0"),
                )
            )
        average = (
            (sum(totals, Decimal("0")) / Decimal(len(totals))).quantize(Decimal("0.01"))
            if totals
            else None
        )
        out.append(
            {
                "group_label": key,
                "participant_count": len(counted),
                "graded_count": len(totals),
                "average_score": average,
                "average_rate": (average / total_score).quantize(Decimal("0.0001"))
                if average is not None and total_score
                else None,
                "full_marks_rate": (
                    Decimal(sum(1 for t in totals if t >= total_score)) / Decimal(len(totals))
                ).quantize(Decimal("0.0001"))
                if totals and total_score
                else None,
            }
        )
    return out


# --------------------------------------------------------------------------- #
# 学生个人错题本:自动沉淀 / 查询 / 状态流转
# --------------------------------------------------------------------------- #
async def _sync_student_mistake(
    db: AsyncSession,
    *,
    settings: AssessmentSessionSettings,
    item: AssessmentItem,
    student_id: int,
    session_id: int,
    score: Decimal,
) -> None:
    """根据最新评分与投放 settings 同步学生个人错题记录(错题本 = 订正清单)。

    前置过滤(满足任一则完全不触碰错题本):
    - settings.record_mistakes 为 False(如练习默认关闭);
    - 条目在 settings.mistake_excluded_item_keys 中(如作文)。
    判定:得分率 score / max_score **低于** mistake_threshold 记为错题(默认阈值 1 = 未满分)。
    - 记为错题:新增或刷新;跨场次再错或曾标记已掌握时 mistake_count + 1 并重置为 active;
      同场次内改分仍为错题仅更新分数,不虚增次数。
    - 更正为不再是错题:若该记录仅来自本场次(mistake_count == 1 且 last_session_id ==
      session_id),视为误录更正,直接删除该记录。
    这些设置在开始批改后锁定,因此同一场次内的判定口径始终一致。
    """
    if not settings.record_mistakes:
        return
    if item.item_key in settings.mistake_excluded_item_keys:
        return
    question_id = item.source_question_id
    if question_id is None:
        return
    max_score = item.max_score

    existing = (
        await db.execute(
            select(StudentMistake).where(
                StudentMistake.student_id == student_id,
                StudentMistake.question_id == question_id,
            )
        )
    ).scalars().first()

    # 得分率 < 阈值 ⇔ score < max_score × 阈值(避免除法精度问题)
    is_mistake = score < max_score * settings.mistake_threshold
    now = datetime.utcnow()
    if is_mistake:
        if existing is None:
            db.add(
                StudentMistake(
                    student_id=student_id,
                    question_id=question_id,
                    status=MistakeStatus.ACTIVE.value,
                    mistake_count=1,
                    last_session_id=session_id,
                    last_score=score,
                    last_max_score=max_score,
                    last_mistake_at=now,
                )
            )
        else:
            if (
                existing.last_session_id != session_id
                or existing.status == MistakeStatus.MASTERED.value
            ):
                existing.mistake_count += 1
                existing.status = MistakeStatus.ACTIVE.value
                existing.mastered_at = None
            existing.last_session_id = session_id
            existing.last_score = score
            existing.last_max_score = max_score
            existing.last_mistake_at = now
    else:
        if (
            existing is not None
            and existing.last_session_id == session_id
            and existing.mistake_count <= 1
        ):
            await db.delete(existing)


def _extract_stem_preview(raw_content: Optional[str], max_len: int = 120) -> str:
    """从题目 RichDoc JSON 提取简短纯文本摘要,用于错题列表预览。"""
    if not raw_content:
        return ""
    parts: List[str] = []

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            ntype = node.get("type")
            if ntype == "text" and isinstance(node.get("text"), str):
                parts.append(node["text"])
            elif ntype in ("math", "inlineMath", "blockMath"):
                latex = (node.get("attrs") or {}).get("latex") or node.get("latex")
                if isinstance(latex, str):
                    parts.append(f"${latex}$")
            for child in node.get("content") or []:
                _walk(child)
        elif isinstance(node, list):
            for child in node:
                _walk(child)

    try:
        parsed = json.loads(raw_content)
        _walk(parsed)
        text = " ".join(" ".join(parts).split())
    except Exception:
        text = " ".join(raw_content.split())

    if len(text) > max_len:
        return text[: max_len - 1] + "…"
    return text


def _subject_visible(viewer: User, subject_id: Optional[int]) -> bool:
    """查看者是否可读该题库(None 表示非入库题,恒可见;超管不受限)。"""
    if subject_id is None:
        return True
    allowed = accessible_subject_ids(viewer)
    return allowed is None or subject_id in allowed


async def list_student_mistakes(
    db: AsyncSession,
    *,
    student: Student,
    viewer: User,
    status: Optional[str] = None,
    subject_id: Optional[int] = None,
    knowledge_point_id: Optional[int] = None,
) -> Dict[str, Any]:
    """查询学生跨题库错题本(附题目摘要、知识点名称与来源场次名)。

    可见性(docs/specs/teaching-loop.md §7.2):查看者无权访问的题库中的错题不返回明细,只计入 hidden_count。
    subject_id 给出时只返回该题库的错题(用于按题库筛选)。
    knowledge_point_id 给出时只返回直接关联该知识点的错题,不含下级知识点,
    与个人学情按知识点聚合的口径一致(从学情的薄弱知识点跳转过来时两边对得上)。
    """
    stmt = (
        select(StudentMistake, Question)
        .join(Question, Question.id == StudentMistake.question_id)
        .where(StudentMistake.student_id == student.id)
    )
    if status is not None:
        stmt = stmt.where(StudentMistake.status == status)
    if subject_id is not None:
        stmt = stmt.where(Question.subject_id == subject_id)
    if knowledge_point_id is not None:
        # 用子查询而非 join,避免一题多知识点时产生重复行
        stmt = stmt.where(
            StudentMistake.question_id.in_(
                select(question_knowledge_points.c.question_id).where(
                    question_knowledge_points.c.knowledge_point_id == knowledge_point_id
                )
            )
        )
    stmt = stmt.order_by(StudentMistake.last_mistake_at.desc(), StudentMistake.id.desc())

    pairs: List[Tuple[StudentMistake, Question]] = []
    hidden_count = 0
    for mistake, question in (await db.execute(stmt)).all():
        if _subject_visible(viewer, question.subject_id):
            pairs.append((mistake, question))
        else:
            hidden_count += 1
    if not pairs:
        return {"items": [], "hidden_count": hidden_count}

    q_ids = sorted({m.question_id for m, _q in pairs})
    sess_ids = sorted({m.last_session_id for m, _q in pairs if m.last_session_id is not None})

    sess_map: Dict[int, str] = {}
    if sess_ids:
        for sid_val, sname in (
            await db.execute(
                select(AssessmentSession.id, AssessmentSession.name).where(
                    AssessmentSession.id.in_(sess_ids)
                )
            )
        ).all():
            sess_map[int(sid_val)] = sname

    kp_names_by_q: Dict[int, List[str]] = {}
    for qid, kp_name in (
        await db.execute(
            select(question_knowledge_points.c.question_id, KnowledgePoint.name)
            .join(
                KnowledgePoint,
                KnowledgePoint.id == question_knowledge_points.c.knowledge_point_id,
            )
            .where(question_knowledge_points.c.question_id.in_(q_ids))
            .order_by(KnowledgePoint.id)
        )
    ).all():
        kp_names_by_q.setdefault(int(qid), []).append(kp_name)

    items: List[Dict[str, Any]] = []
    for m, q in pairs:
        q_type_val = q.q_type.value if hasattr(q.q_type, "value") else str(q.q_type)
        items.append(
            {
                "id": m.id,
                "subject_id": q.subject_id,
                "student_id": m.student_id,
                "question_id": m.question_id,
                "status": m.status,
                "mistake_count": m.mistake_count,
                "last_session_id": m.last_session_id,
                "last_session_name": sess_map.get(m.last_session_id) if m.last_session_id else None,
                "last_score": m.last_score,
                "last_max_score": m.last_max_score,
                "last_mistake_at": m.last_mistake_at,
                "mastered_at": m.mastered_at,
                "notes": m.notes,
                "q_type": q_type_val,
                "difficulty": q.difficulty,
                "stem_preview": _extract_stem_preview(q.content),
                "knowledge_point_names": kp_names_by_q.get(m.question_id, []),
                "created_at": m.created_at,
                "updated_at": m.updated_at,
            }
        )
    return {"items": items, "hidden_count": hidden_count}


async def update_student_mistake(
    db: AsyncSession,
    *,
    student: Student,
    viewer: User,
    mistake_id: int,
    status: Optional[str] = None,
    notes: Optional[str] = None,
    notes_provided: bool = False,
) -> Dict[str, Any]:
    """更新单条学生错题的状态(active/practicing/mastered)与教师备注。

    查看者不可见的题库中的错题按不存在处理(404),避免越权修改。
    """
    row = (
        await db.execute(
            select(StudentMistake, Question.subject_id)
            .join(Question, Question.id == StudentMistake.question_id)
            .where(
                StudentMistake.id == mistake_id,
                StudentMistake.student_id == student.id,
            )
        )
    ).first()
    if row is None or not _subject_visible(viewer, row[1]):
        raise NotFound("Student mistake not found")
    mistake: StudentMistake = row[0]

    if status is not None:
        if status not in {s.value for s in MistakeStatus}:
            raise Invalid("非法的错题状态")
        mistake.status = status
        mistake.mastered_at = (
            datetime.utcnow() if status == MistakeStatus.MASTERED.value else None
        )
    if notes_provided:
        mistake.notes = notes

    await db.commit()
    page = await list_student_mistakes(db, student=student, viewer=viewer)
    for item in page["items"]:
        if item["id"] == mistake_id:
            return item
    raise NotFound("Student mistake not found")


# --------------------------------------------------------------------------- #
# 学生个人学情:跨场次实时聚合(全部条目计入,不受错题本设置影响,docs/specs/teaching-loop.md §7.10)
# --------------------------------------------------------------------------- #
def _rate(earned: Decimal, possible: Decimal) -> Optional[Decimal]:
    """得分率(四位小数);满分为 0 时返回 None。"""
    if possible <= 0:
        return None
    return (earned / possible).quantize(Decimal("0.0001"))


async def get_student_learning_profile(
    db: AsyncSession,
    *,
    student: Student,
    viewer: User,
    subject_id: Optional[int] = None,
    purpose: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
) -> Dict[str, Any]:
    """学生个人学情:汇总该学生跨场次的最新评分,按知识点 / 场次 / 题型 / 解答题趋势返回。

    口径:
    - 默认统计全部 purpose(考试、作业、练习做错的题都反映学习情况),可按 purpose 筛选;
    - 只统计已开始批改(grading_status != not_started)的场次;排除缺考 / 请假 / 已退出;
    - 每个作答条目取最新一版、状态为 GRADED 且有分的评分;
    - 来源题目所在题库对查看者不可见的条目不计入任何维度,只计入 hidden_count(同 §7.2);
    - subject_id 给出时只统计来源题目属于该题库的条目(非入库题不计入)。
    """
    entries = await _collect_student_grade_entries(
        db,
        student_id=student.id,
        purpose=purpose,
        date_from=date_from,
        date_to=date_to,
    )

    # 来源题目 → 题库 / 知识点映射(一次批量查询)
    q_ids = sorted({e["item"].source_question_id for e in entries if e["item"].source_question_id})
    subject_by_q: Dict[int, Optional[int]] = {}
    kps_by_q: Dict[int, List[KnowledgePoint]] = {}
    if q_ids:
        for qid, sid in (
            await db.execute(select(Question.id, Question.subject_id).where(Question.id.in_(q_ids)))
        ).all():
            # 题库删除后题目保留但 subject_id 置空:按“非入库题”处理,而不是崩溃
            subject_by_q[int(qid)] = int(sid) if sid is not None else None
        for qid, kp in (
            await db.execute(
                select(question_knowledge_points.c.question_id, KnowledgePoint)
                .join(
                    KnowledgePoint,
                    KnowledgePoint.id == question_knowledge_points.c.knowledge_point_id,
                )
                .where(question_knowledge_points.c.question_id.in_(q_ids))
                .order_by(KnowledgePoint.id)
            )
        ).all():
            kps_by_q.setdefault(int(qid), []).append(kp)

    hidden_count = 0
    kept: List[Dict[str, Any]] = []
    for entry in entries:
        qid = entry["item"].source_question_id
        item_subject = subject_by_q.get(qid) if qid is not None else None
        if not _subject_visible(viewer, item_subject):
            hidden_count += 1
            continue
        if subject_id is not None and item_subject != subject_id:
            continue
        kept.append(entry)

    # 1. 场次走势(按布置时间升序)
    session_buckets: Dict[int, Dict[str, Any]] = {}
    for entry in kept:
        session = entry["session"]
        bucket = session_buckets.setdefault(
            session.id,
            {
                "session_id": session.id,
                "session_name": session.name,
                "purpose": session.purpose,
                "created_at": session.created_at,
                "earned_score": Decimal("0"),
                "possible_score": Decimal("0"),
            },
        )
        bucket["earned_score"] += entry["score"]
        bucket["possible_score"] += entry["item"].max_score
    sessions = sorted(session_buckets.values(), key=lambda b: (b["created_at"], b["session_id"]))
    for bucket in sessions:
        bucket["score_rate"] = _rate(bucket["earned_score"], bucket["possible_score"])
    session_order = {b["session_id"]: idx for idx, b in enumerate(sessions)}

    # 2. 知识点(累计得分率 + 最近一次场次得分率),按累计得分率升序(最薄弱在前)
    kp_buckets: Dict[int, Dict[str, Any]] = {}
    for entry in kept:
        qid = entry["item"].source_question_id
        for kp in kps_by_q.get(qid, []) if qid is not None else []:
            bucket = kp_buckets.setdefault(
                kp.id,
                {
                    "knowledge_point_id": kp.id,
                    "name": kp.name,
                    "subject_id": kp.subject_id,
                    "item_count": 0,
                    "earned_score": Decimal("0"),
                    "possible_score": Decimal("0"),
                    "per_session": {},
                },
            )
            bucket["item_count"] += 1
            bucket["earned_score"] += entry["score"]
            bucket["possible_score"] += entry["item"].max_score
            per = bucket["per_session"].setdefault(
                entry["session"].id, [Decimal("0"), Decimal("0")]
            )
            per[0] += entry["score"]
            per[1] += entry["item"].max_score
    knowledge_points: List[Dict[str, Any]] = []
    for bucket in kp_buckets.values():
        per_session: Dict[int, List[Decimal]] = bucket.pop("per_session")
        latest_sid = max(per_session, key=lambda sid: session_order.get(sid, -1))
        latest = per_session[latest_sid]
        bucket["score_rate"] = _rate(bucket["earned_score"], bucket["possible_score"])
        bucket["latest_score_rate"] = _rate(latest[0], latest[1])
        knowledge_points.append(bucket)
    knowledge_points.sort(
        key=lambda b: (
            b["score_rate"] is None,
            b["score_rate"] if b["score_rate"] is not None else Decimal("999"),
            b["knowledge_point_id"],
        )
    )

    # 3. 按题型
    type_buckets: Dict[str, Dict[str, Any]] = {}
    for entry in kept:
        item = entry["item"]
        bucket = type_buckets.setdefault(
            item.item_type,
            {
                "item_type": item.item_type,
                "item_count": 0,
                "earned_score": Decimal("0"),
                "possible_score": Decimal("0"),
            },
        )
        bucket["item_count"] += 1
        bucket["earned_score"] += entry["score"]
        bucket["possible_score"] += item.max_score
    items_by_type = sorted(type_buckets.values(), key=lambda b: b["item_type"])
    for bucket in items_by_type:
        bucket["score_rate"] = _rate(bucket["earned_score"], bucket["possible_score"])

    # 4. 解答题(如作文)逐次得分率曲线:即便不计入错题本,也在这里完整呈现
    free_response_trend = [
        {
            "session_id": entry["session"].id,
            "session_name": entry["session"].name,
            "created_at": entry["session"].created_at,
            "item_key": entry["item"].item_key,
            "position": entry["item"].position,
            "score": entry["score"],
            "max_score": entry["item"].max_score,
            "score_rate": _rate(entry["score"], entry["item"].max_score) or Decimal("0"),
        }
        for entry in kept
        if entry["item"].item_type == "free_response"
    ]
    free_response_trend.sort(
        key=lambda p: (session_order.get(p["session_id"], 0), p["position"])
    )

    return {
        "student_id": student.id,
        "session_count": len(sessions),
        "knowledge_points": knowledge_points,
        "sessions": sessions,
        "items_by_type": items_by_type,
        "free_response_trend": free_response_trend,
        "hidden_count": hidden_count,
    }


async def _subjects_shared_by_team(db: AsyncSession, team_id: int) -> List[int]:
    """团队全体(非超管)成员都能访问的题库交集;团队无成员时返回空列表。"""
    from app.models.subject_member import SubjectMember

    member_ids = await composition_authz.team_member_user_ids(db, team_id)
    if not member_ids:
        return []
    shared: Optional[set[int]] = None
    for uid in member_ids:
        subjects = set(
            (
                await db.execute(
                    select(SubjectMember.subject_id).where(SubjectMember.user_id == uid)
                )
            ).scalars().all()
        )
        shared = subjects if shared is None else shared & subjects
    return sorted(shared or set())


async def _collect_student_grade_entries(
    db: AsyncSession,
    *,
    student_id: int,
    purpose: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """取学生在各场次中“应评且已评分”的条目最新得分:[{session, item, score}]。"""
    stmt = (
        select(AssessmentParticipation)
        .join(AssessmentSession, AssessmentSession.id == AssessmentParticipation.session_id)
        .where(
            AssessmentParticipation.student_id == student_id,
            AssessmentSession.grading_status != GradingStatus.NOT_STARTED.value,
        )
        .options(
            selectinload(AssessmentParticipation.session)
            .selectinload(AssessmentSession.version)
            .selectinload(AssessmentVersion.items),
            selectinload(AssessmentParticipation.attempts)
            .selectinload(AssessmentAttempt.responses)
            .selectinload(AssessmentResponse.grades),
        )
    )
    if purpose is not None:
        stmt = stmt.where(AssessmentSession.purpose == purpose)
    if date_from is not None:
        stmt = stmt.where(AssessmentSession.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(AssessmentSession.created_at <= date_to)

    entries: List[Dict[str, Any]] = []
    for participation in (await db.execute(stmt)).scalars().all():
        if not _is_counted(participation):
            continue
        attempt = participation.attempts[-1] if participation.attempts else None
        if attempt is None:
            continue
        session = participation.session
        item_map = {item.id: item for item in session.version.items}
        for response in attempt.responses:
            item = item_map.get(response.item_id)
            latest = _latest_grade(response)
            if (
                item is None
                or latest is None
                or latest.status != GradeStatus.GRADED.value
                or latest.score is None
            ):
                continue
            entries.append({"session": session, "item": item, "score": latest.score})
    return entries


# --------------------------------------------------------------------------- #
# 一键生成巩固/变式卷
# --------------------------------------------------------------------------- #
async def generate_remedial_composition(
    ctx: Any,
    *,
    owner: OwnerRef,
    session_id: Optional[int] = None,
    student_id: Optional[int] = None,
    group_label: Optional[str] = None,
    ungrouped: bool = False,
    title: Optional[str] = None,
    max_questions: int = 10,
    score_rate_threshold: Decimal = Decimal("0.8"),
    knowledge_point_ids: Optional[List[int]] = None,
    include_variants: bool = True,
    include_originals: Optional[bool] = None,
) -> Dict[str, Any]:
    """根据场次(可限定某个班级)薄弱点或学生错题本 + 个人学情,一键生成巩固/变式组稿草稿。

    候选来源:
    - 场次:单题得分率低于阈值的薄弱题(group_label / ungrouped 时只看该班);
    - 学生:错题本中 active / practicing 的原题 + 个人学情中得分率低于阈值的薄弱知识点
      (作文这类不适合重做原题的条目,由知识点补充同类题)。
    配题优先级:
    1. 若 include_originals=True, 先纳入目标原薄弱/错题;
    2. 若 include_variants=True, 优先从 question_relations 中拉取关联变式/派生题;
    3. 仍未满 max_questions 时, 按涉及的知识点从查看者全部可读题库中补充题目;
    4. 若上述变式与补充题均为空, 自动回退纳入原薄弱题, 确保只要存在薄弱题即可产出有效草稿。
    落点(docs/specs/teaching-loop.md §7.9):默认生成到任务 / 学生所属空间;操作人在该团队无写权限时回落个人空间。
    """
    from app import capabilities
    from app.capabilities import compositions as composition_caps
    from app.core.api_errors import ApiError
    from app.crud.crud_question import visible_questions_filter
    from app.models.composition import OwnerType
    from app.models.question_relation import QuestionRelation
    from app.services.composition_authoring import build_nodes

    db: AsyncSession = ctx.db
    actor: User = ctx.actor

    if (session_id is None) == (student_id is None):
        raise Invalid("必须且只能指定 session_id 或 student_id 之一")

    weak_question_ids: List[int] = []
    target_kp_ids: List[int] = list(dict.fromkeys(knowledge_point_ids or []))
    default_title: str

    if session_id is not None:
        session = await crud_assessment.assessment.get_gradebook_session(
            db, session_id=session_id, owner=owner
        )
        if session is None:
            raise NotFound("Assessment session not found")
        default_title = (
            f"{session.name} · {group_label} · 巩固练习"
            if group_label
            else f"{session.name} · 巩固练习"
        )

        items, graded_by_item, _ = _collect_session_item_scores(
            session,
            _filter_participations(
                session.participations, group_label=group_label, ungrouped=ungrouped
            ),
        )
        # 按单题得分率升序挑选低于阈值的薄弱题
        scored_weak: List[Tuple[Decimal, int]] = []
        for item in items:
            if item.source_question_id is None:
                continue
            scores = graded_by_item[item.id]
            if not scores or item.max_score <= 0:
                continue
            rate = sum(scores, Decimal("0")) / (item.max_score * Decimal(len(scores)))
            if rate < score_rate_threshold:
                scored_weak.append((rate, item.source_question_id))
        scored_weak.sort(key=lambda pair: (pair[0], pair[1]))
        weak_question_ids = list(dict.fromkeys(qid for _, qid in scored_weak))

        # 若显式指定了 knowledge_point_ids, 过滤只保留对应知识点的薄弱题(若无则直接按知识点抽题)
        if target_kp_ids and weak_question_ids:
            matched = set(
                (
                    await db.execute(
                        select(question_knowledge_points.c.question_id).where(
                            question_knowledge_points.c.question_id.in_(weak_question_ids),
                            question_knowledge_points.c.knowledge_point_id.in_(target_kp_ids),
                        )
                    )
                ).scalars().all()
            )
            weak_question_ids = [qid for qid in weak_question_ids if qid in matched]
    else:
        assert student_id is not None
        student = await crud_assessment.assessment.get_student(db, student_id=student_id)
        if student is None or not owner.matches(student):
            raise NotFound("Student not found")
        default_title = f"{student.name} · 个人错题巩固卷"
        mistake_rows = (
            await db.execute(
                select(StudentMistake)
                .where(
                    StudentMistake.student_id == student_id,
                    StudentMistake.status.in_(
                        [MistakeStatus.ACTIVE.value, MistakeStatus.PRACTICING.value]
                    ),
                )
                .order_by(
                    StudentMistake.mistake_count.desc(),
                    StudentMistake.last_mistake_at.desc(),
                )
            )
        ).scalars().all()
        weak_question_ids = list(dict.fromkeys(m.question_id for m in mistake_rows))

        # 未显式指定知识点时,并入个人学情中的薄弱知识点(覆盖不进错题本的作文等条目)
        if not target_kp_ids:
            profile = await get_student_learning_profile(db, student=student, viewer=actor)
            profile_weak_kps = [
                kp["knowledge_point_id"]
                for kp in profile["knowledge_points"]
                if kp["score_rate"] is not None and kp["score_rate"] < score_rate_threshold
            ]
            mistake_kps = (
                list(
                    (
                        await db.execute(
                            select(question_knowledge_points.c.knowledge_point_id).where(
                                question_knowledge_points.c.question_id.in_(weak_question_ids)
                            )
                        )
                    ).scalars().all()
                )
                if weak_question_ids
                else []
            )
            target_kp_ids = list(dict.fromkeys([*mistake_kps, *profile_weak_kps]))

    # 落点:团队任务 → 该团队空间(需团队写权限);否则 → 操作人个人空间。
    # 落在团队空间时,入选题目必须对全体团队成员可读(组稿不变量 I),因此只从
    # “全体成员都能访问的题库中的公开题”里选,避免写入节点时被拒并留下空草稿。
    target_owner_type, target_owner_id = OwnerType.USER, actor.id
    candidate_filter = visible_questions_filter(actor)
    if owner.owner_type == OwnerType.TEAM.value:
        try:
            await composition_authz.require_target_owner_write(
                db, actor, OwnerType.TEAM.value, owner.owner_id
            )
            target_owner_type, target_owner_id = OwnerType.TEAM, owner.owner_id
        except ApiError:
            pass
    if target_owner_type == OwnerType.TEAM:
        shared_subjects = await _subjects_shared_by_team(db, owner.owner_id)
        candidate_filter = and_(
            candidate_filter,
            Question.visibility == QuestionVisibility.PUBLIC.value,
            Question.subject_id.in_(shared_subjects) if shared_subjects else false(),
        )

    # 仅保留未软删且对当前用户(及团队落点的全体成员)可读的原题
    readable_weak: List[int] = []
    # 题库删除后 subject_id 可能为 NULL,值允许为 None
    subject_by_q: Dict[int, Optional[int]] = {}
    if weak_question_ids:
        for qid, sid in (
            await db.execute(
                select(Question.id, Question.subject_id).where(
                    Question.id.in_(weak_question_ids),
                    Question.deleted_at.is_(None),
                    candidate_filter,
                )
            )
        ).all():
            subject_by_q[int(qid)] = int(sid) if sid is not None else None
        readable_weak = [qid for qid in weak_question_ids if qid in subject_by_q]

    # 补全涉及的知识点集合
    if not target_kp_ids and readable_weak:
        target_kp_ids = list(
            dict.fromkeys(
                (
                    await db.execute(
                        select(question_knowledge_points.c.knowledge_point_id).where(
                            question_knowledge_points.c.question_id.in_(readable_weak)
                        )
                    )
                ).scalars().all()
            )
        )

    if not readable_weak and not target_kp_ids:
        raise Invalid("暂无可用于生成巩固卷的薄弱题或错题")

    # 个人错题默认包含原错题;班级巩固卷默认优先变式
    use_originals = (student_id is not None) if include_originals is None else include_originals

    selected_ids: List[int] = []
    seen: set[int] = set()
    original_count = 0
    variant_count = 0
    kp_supplement_count = 0

    def _add(qid: int) -> bool:
        if qid in seen or len(selected_ids) >= max_questions:
            return False
        seen.add(qid)
        selected_ids.append(qid)
        return True

    if use_originals:
        for qid in readable_weak:
            if _add(qid):
                original_count += 1

    # 变式/派生题候选(双向查 question_relations)
    if include_variants and readable_weak and len(selected_ids) < max_questions:
        rel_rows = (
            await db.execute(
                select(
                    QuestionRelation.source_question_id,
                    QuestionRelation.target_question_id,
                ).where(
                    (QuestionRelation.source_question_id.in_(readable_weak))
                    | (QuestionRelation.target_question_id.in_(readable_weak))
                )
            )
        ).all()
        weak_set = set(readable_weak)
        candidate_variants: List[int] = []
        for src_id, tgt_id in rel_rows:
            if src_id in weak_set and tgt_id not in weak_set:
                candidate_variants.append(tgt_id)
            elif tgt_id in weak_set and src_id not in weak_set:
                candidate_variants.append(src_id)
        candidate_variants = list(dict.fromkeys(candidate_variants))
        if candidate_variants:
            for vid, sid in (
                await db.execute(
                    select(Question.id, Question.subject_id).where(
                        Question.id.in_(candidate_variants),
                        Question.deleted_at.is_(None),
                        candidate_filter,
                    )
                )
            ).all():
                subject_by_q[int(vid)] = int(sid) if sid is not None else None
            for vid in candidate_variants:
                if vid in subject_by_q and _add(vid):
                    variant_count += 1

    # 按薄弱知识点从查看者全部可读题库补充新题(知识点本身归属题库,无需再按题库限定)
    if include_variants and target_kp_ids and len(selected_ids) < max_questions:
        exclude_ids = seen | set(readable_weak)
        kp_stmt = (
            select(Question.id, Question.subject_id)
            .join(
                question_knowledge_points,
                question_knowledge_points.c.question_id == Question.id,
            )
            .where(
                Question.deleted_at.is_(None),
                candidate_filter,
                question_knowledge_points.c.knowledge_point_id.in_(target_kp_ids),
            )
            .order_by(Question.difficulty.asc(), Question.id.desc())
            .limit(max_questions * 3)
        )
        for cand_id, cand_subject in (await db.execute(kp_stmt)).all():
            if cand_id in exclude_ids:
                continue
            subject_by_q[int(cand_id)] = int(cand_subject) if cand_subject is not None else None
            if _add(int(cand_id)):
                kp_supplement_count += 1

    # 回退策略: 若变式与知识点补充均不足, 直接纳入原薄弱题确保有题可练
    if len(selected_ids) == 0:
        for qid in readable_weak:
            if _add(qid):
                original_count += 1

    if not selected_ids:
        raise Invalid("题库中暂无匹配的可读题目可用于生成巩固卷")

    # 主题库取入选题目中出现最多的题库(仅作为选题器默认值)
    subject_counts: Dict[int, int] = {}
    for qid in selected_ids:
        sid = subject_by_q.get(qid)
        if sid is not None:
            subject_counts[sid] = subject_counts.get(sid, 0) + 1
    default_subject_id = (
        max(subject_counts, key=lambda sid: (subject_counts[sid], -sid))
        if subject_counts
        else None
    )

    comp_title = (title or "").strip() or default_title
    comp = await capabilities.run(
        "composition.create",
        ctx,
        composition_caps.CompositionCreateInput(
            owner_type=target_owner_type,
            owner_id=target_owner_id,
            default_subject_id=default_subject_id,
            title=comp_title,
        ),
    )

    # 开启题号显示并写入题目节点
    updated_comp = await capabilities.run(
        "composition.update",
        ctx,
        composition_caps.CompositionUpdateInput(
            composition_id=comp.id,
            expected_revision=comp.revision,
            numbering_enabled=True,
        ),
    )
    node_specs = [{"type": "question", "question_id": qid} for qid in selected_ids]
    built_nodes = build_nodes(node_specs)
    try:
        await capabilities.run(
            "composition.replace_nodes",
            ctx,
            composition_caps.CompositionReplaceNodesInput(
                composition_id=comp.id,
                expected_revision=updated_comp.revision,
                nodes=built_nodes,
            ),
        )
    except Exception:
        # 写入题目失败(如来源授权校验未通过)时,清理刚创建的空草稿,避免每次重试留下垃圾稿件
        await db.rollback()
        await capabilities.run(
            "composition.delete",
            ctx,
            composition_caps.CompositionRevisionInput(
                composition_id=comp.id, expected_revision=updated_comp.revision
            ),
        )
        raise

    scope_segment = "shared" if target_owner_type == OwnerType.TEAM else "personal"
    return {
        "composition_id": comp.id,
        "title": comp_title,
        "question_count": len(selected_ids),
        "variant_count": variant_count,
        "kp_supplement_count": kp_supplement_count,
        "original_count": original_count,
        "owner_type": target_owner_type.value,
        "owner_id": target_owner_id,
        "edit_path": f"/compositions/{scope_segment}/{comp.id}",
    }


# --------------------------------------------------------------------------- #
# 成绩册 Excel:导出 / 预览 / 应用
# --------------------------------------------------------------------------- #
async def export_gradebook(
    db: AsyncSession, *, owner: OwnerRef, session_id: int
) -> bytes:
    """导出教师成绩册(当前最新评分快照)。"""
    session = await crud_assessment.assessment.get_gradebook_session(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")
    return assessment_excel.generate_gradebook(session)


def _import_errors_payload(
    errors: List[assessment_excel.ScoreImportIssue],
) -> List[Dict[str, Any]]:
    return [{"row": e.row, "field": e.field, "message": e.message} for e in errors]


async def preview_grade_import(
    db: AsyncSession, *, owner: OwnerRef, session_id: int, file_bytes: bytes
) -> Dict[str, Any]:
    """预览成绩册导入:验证结构、聚合行错误、计算变更统计,不写库。"""
    session = await crud_assessment.assessment.get_gradebook_session(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")

    parsed = assessment_excel.parse_gradebook(file_bytes, session)
    return {
        "session_id": session.id,
        "valid": not parsed.errors,
        "total_rows": len(parsed.rows),
        "changed_rows": parsed.changed_rows,
        "changed_scores": parsed.changed_scores,
        "unchanged_rows": parsed.unchanged_rows,
        "errors": _import_errors_payload(parsed.errors),
    }


def _import_result(
    session_id: int,
    batch_id: Optional[str],
    *,
    changed_rows: int,
    changed_scores: int,
    unchanged_rows: int,
    applied_attempts: int,
    replayed: bool,
) -> Dict[str, Any]:
    return {
        "session_id": session_id,
        "batch_id": batch_id,
        "changed_rows": changed_rows,
        "changed_scores": changed_scores,
        "unchanged_rows": unchanged_rows,
        "applied_attempts": applied_attempts,
        "replayed": replayed,
    }


async def apply_grade_import(
    db: AsyncSession,
    *,
    owner: OwnerRef,
    session_id: int,
    file_bytes: bytes,
    batch_id: Optional[str],
    actor: User,
) -> Dict[str, Any]:
    """应用成绩册导入:先 parse,任一错误全拒绝;单事务逐 attempt 追加评分,只写一条导入事件。

    幂等:同 session + batch_id + 同文件 sha256 的重放返回原结果;不同文件复用 batch_id → 409。
    """
    session = await crud_assessment.assessment.get_gradebook_session(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")
    if session.grading_status == GradingStatus.FINALIZED.value:
        raise Conflict("已完成批改,不能再修改成绩")

    file_sha256 = hashlib.sha256(file_bytes).hexdigest()

    # batch_id 幂等:同文件重放返回原结果;不同文件复用同一 batch_id → 冲突。
    if batch_id is not None:
        existing = await crud_assessment.assessment.get_event_by_batch(
            db, session_id=session.id, batch_id=batch_id
        )
        if existing is not None:
            payload = existing.payload or {}
            if (
                payload.get("kind") != "grade_import"
                or payload.get("file_sha256") != file_sha256
            ):
                raise Conflict("batch_id 已用于其他成绩导入请求")
            return _import_result(
                session.id,
                batch_id,
                changed_rows=int(payload.get("changed_rows", 0)),
                changed_scores=int(payload.get("changed_scores", 0)),
                unchanged_rows=int(payload.get("unchanged_rows", 0)),
                applied_attempts=int(payload.get("applied_attempts", 0)),
                replayed=True,
            )

    parsed = assessment_excel.parse_gradebook(file_bytes, session)
    if parsed.errors:
        raise Unprocessable(
            f"成绩册存在 {len(parsed.errors)} 处错误,请先预览并修正后再导入"
        )

    version = session.version
    item_by_id = {item.id: item for item in version.items}
    attempts_by_id: Dict[int, AssessmentAttempt] = {}
    for participation in session.participations:
        for attempt in participation.attempts:
            attempts_by_id[attempt.id] = attempt

    try:
        applied_attempts = 0
        for row in parsed.rows:
            attempt = attempts_by_id[row.attempt_id]
            existing: Dict[int, Optional[Decimal]] = {}
            for response in attempt.responses:
                latest = _latest_grade(response)
                if (
                    latest is not None
                    and latest.status == GradeStatus.GRADED.value
                    and latest.score is not None
                ):
                    existing[response.item_id] = latest.score
            normalized: List[
                Tuple[
                    int, Optional[Decimal], Optional[str], Optional[Dict[str, Any]], str
                ]
            ] = []
            for item_id, score in row.scores.items():
                if existing.get(item_id) == score:
                    continue  # 未变更的条目不追加新评分,避免噪声历史。
                item = item_by_id[item_id]
                outcome = _default_outcome(score, item.max_score)
                normalized.append(
                    (item_id, score, outcome, None, GradingMethod.IMPORTED.value)
                )
            if not normalized:
                continue
            await _apply_grades_to_attempt(
                db,
                attempt=attempt,
                version=version,
                expected_revision=row.attempt_revision,
                normalized=normalized,
                actor=actor,
            )
            applied_attempts += 1

        # 导入确有成绩写入时,未录分的任务自动进入“录分中”
        if applied_attempts > 0 and session.grading_status == GradingStatus.NOT_STARTED.value:
            await _ensure_grading_started(db, session=session, actor=actor, reason="import")

        await _write_event(
            db,
            session_id=session.id,
            actor_id=actor.id,
            event_type="grades_imported",
            summary=f"Imported gradebook ({applied_attempts} attempts)",
            payload={
                "kind": "grade_import",
                "file_sha256": file_sha256,
                "changed_rows": parsed.changed_rows,
                "changed_scores": parsed.changed_scores,
                "unchanged_rows": parsed.unchanged_rows,
                "applied_attempts": applied_attempts,
            },
            batch_id=batch_id,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    return _import_result(
        session.id,
        batch_id,
        changed_rows=parsed.changed_rows,
        changed_scores=parsed.changed_scores,
        unchanged_rows=parsed.unchanged_rows,
        applied_attempts=applied_attempts,
        replayed=False,
    )
