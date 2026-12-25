"""布置、评分、统计与学情共用的读取函数和规则(不含流程编排)。

处于依赖最底层:不导入其他教学服务。
"""
from __future__ import annotations

import json
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Invalid
from app.models.assessment import (
    SCORE_SCALE,
    AssessmentAttempt,
    AssessmentEvent,
    AssessmentItem,
    AssessmentParticipation,
    AssessmentPurpose,
    AssessmentResponse,
    AssessmentSession,
    AttendanceStatus,
    GradeOutcome,
    GradeStatus,
    ParticipationStatus,
    ResponseGrade,
    assessment_item_knowledge_points,
)
from app.models.knowledge_point import KnowledgePoint
from app.models.question import question_knowledge_points
from app.schemas.assessment import (
    AssessmentSessionSettings,
    AssessmentSessionSettingsPatch,
)

# 各场景的默认作答次数:考试仅一次,作业不限。
PURPOSE_ATTEMPT_LIMIT: Dict[str, Optional[int]] = {
    AssessmentPurpose.EXAM.value: 1,
    AssessmentPurpose.HOMEWORK.value: None,
}

# 不参与评分的出席状态:缺席 / 请假 / 未交。不计入任何得分统计,也不阻塞完成批改。
UNGRADED_ATTENDANCE = frozenset(
    {
        AttendanceStatus.ABSENT.value,
        AttendanceStatus.EXCUSED.value,
        AttendanceStatus.NOT_SUBMITTED.value,
    }
)


# region 公开方法

def settings_for(session: AssessmentSession) -> AssessmentSessionSettings:
    """读取投放生效 settings;缺省字段回落到默认值,保证调用方总拿到完整对象。"""
    raw = session.settings if isinstance(session.settings, dict) else {}
    return AssessmentSessionSettings.model_validate(raw)


def settings_json(settings: AssessmentSessionSettings) -> Dict[str, Any]:
    """settings → 可写入 JSON 列的字典(Decimal 以字符串持久化,避免精度丢失)。"""
    return {
        "record_mistakes": settings.record_mistakes,
        "mistake_threshold": str(settings.mistake_threshold),
        "mistake_excluded_item_keys": list(settings.mistake_excluded_item_keys),
        "ai_grading": settings.ai_grading,
    }


def merge_settings(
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


def latest_grade(response: AssessmentResponse) -> Optional[ResponseGrade]:
    if not response.grades:
        return None
    return max(response.grades, key=lambda g: g.revision)


def attempt_graded_count(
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
        latest = latest_grade(response) if response is not None else None
        if (
            latest is not None
            and latest.status == GradeStatus.GRADED.value
            and latest.score is not None
        ):
            graded += 1
    return graded


def is_counted(participation: AssessmentParticipation) -> bool:
    """是否为应评参与者:排除缺席 / 请假 / 未交 / 已退出。"""
    if participation.attendance_status in UNGRADED_ATTENDANCE:
        return False
    return participation.status != ParticipationStatus.WITHDRAWN.value


def validate_score(score: Decimal, max_score: Decimal) -> Decimal:
    if score < 0:
        raise Invalid("分值不能为负")
    if score > max_score:
        raise Invalid(f"分值不能超过该条目满分 {max_score}")
    exponent = score.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -SCORE_SCALE:
        raise Invalid("分值精度最多两位小数")
    return score


def default_outcome(score: Optional[Decimal], max_score: Decimal) -> str:
    """默认判定:full=correct、zero=incorrect、middle=partial、无分/满分为0=unscored。"""
    if score is None or max_score <= 0:
        return GradeOutcome.UNSCORED.value
    if score >= max_score:
        return GradeOutcome.CORRECT.value
    if score <= 0:
        return GradeOutcome.INCORRECT.value
    return GradeOutcome.PARTIAL.value


def attempt_read(
    attempt: AssessmentAttempt, items: List[AssessmentItem]
) -> Dict[str, Any]:
    item_ids = {item.id for item in items}
    responses = {r.item_id: r for r in attempt.responses if r.item_id in item_ids}
    grade_rows: List[Dict[str, Any]] = []
    for item in items:
        response = responses.get(item.id)
        grade = latest_grade(response) if response is not None else None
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


def item_stem(item: AssessmentItem, max_len: int = 60) -> str:
    """条目题干的纯文本摘要(取自冻结的 prompt_snapshot,不含答案解析),供列表 / 统计展示。"""
    prompt = item.prompt_snapshot if isinstance(item.prompt_snapshot, dict) else {}
    content = prompt.get("content")
    if content is None:
        return ""
    raw = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    return extract_stem_preview(raw, max_len=max_len)


def item_label(item: AssessmentItem) -> Optional[str]:
    """老师填写的题目编号(只记对错的作业);从稿件布置的条目没有,按顺序显示。"""
    prompt = item.prompt_snapshot if isinstance(item.prompt_snapshot, dict) else {}
    label = prompt.get("label")
    return label if isinstance(label, str) else None


def item_read(item: AssessmentItem) -> Dict[str, Any]:
    """公开条目投影 —— 不含私有 scoring_spec。"""
    return {
        "id": item.id,
        "item_key": item.item_key,
        "position": item.position,
        "label": item_label(item),
        "item_type": item.item_type,
        "stem_preview": item_stem(item),
        "max_score": item.max_score,
        "parent_item_id": item.parent_item_id,
        "source_question_id": item.source_question_id,
        "source_question_revision": item.source_question_revision,
    }


def extract_stem_preview(raw_content: Optional[str], max_len: int = 120) -> str:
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


def group_labels(participations: Sequence[AssessmentParticipation]) -> List[str]:
    """按参与者顺序(即布置时班级顺序)去重得到分组标签,不含“未分班”(NULL)。"""
    return list(
        dict.fromkeys(p.group_label for p in participations if p.group_label is not None)
    )


def filter_participations(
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


async def knowledge_points_by_item(
    db: AsyncSession, items: Sequence[Tuple[int, Optional[int]]]
) -> Dict[int, List[KnowledgePoint]]:
    """各条目的知识点(items 为 (item_id, question_id)):条目自己标注了就用条目的,否则用所关联题目的。"""
    if not items:
        return {}
    out: Dict[int, List[KnowledgePoint]] = {}
    own = await db.execute(
        select(assessment_item_knowledge_points.c.item_id, KnowledgePoint)
        .join(
            KnowledgePoint,
            KnowledgePoint.id == assessment_item_knowledge_points.c.knowledge_point_id,
        )
        .where(assessment_item_knowledge_points.c.item_id.in_({item_id for item_id, _ in items}))
        .order_by(KnowledgePoint.id)
    )
    for item_id, kp in own.all():
        out.setdefault(int(item_id), []).append(kp)

    inherited = {item_id: qid for item_id, qid in items if item_id not in out and qid is not None}
    if inherited:
        by_question: Dict[int, List[KnowledgePoint]] = {}
        rows = await db.execute(
            select(question_knowledge_points.c.question_id, KnowledgePoint)
            .join(
                KnowledgePoint,
                KnowledgePoint.id == question_knowledge_points.c.knowledge_point_id,
            )
            .where(question_knowledge_points.c.question_id.in_(set(inherited.values())))
            .order_by(KnowledgePoint.id)
        )
        for qid, kp in rows.all():
            by_question.setdefault(int(qid), []).append(kp)
        out.update({i: by_question[q] for i, q in inherited.items() if q in by_question})
    return out


async def write_event(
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

# endregion
