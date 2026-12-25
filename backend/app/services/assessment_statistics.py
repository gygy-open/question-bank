"""单次任务的统计:题目统计、知识点统计与各班对比。"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import NotFound
from app.crud import crud_assessment
from app.models.assessment import (
    AssessmentItem,
    AssessmentParticipation,
    AssessmentSession,
    GradeStatus,
    OwnerRef,
)
from app.services import (
    assessment_common,
)

# region 公开方法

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

    items, graded_by_item, counted = collect_session_item_scores(
        session,
        assessment_common.filter_participations(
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
                    "label": assessment_common.item_label(item),
                    "item_type": item.item_type,
                    "stem_preview": assessment_common.item_stem(item),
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
                    "label": assessment_common.item_label(item),
                    "item_type": item.item_type,
                    "stem_preview": assessment_common.item_stem(item),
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
    """按知识点聚合场次学情:知识点取条目标注或所关联题目的,按得分率升序返回。

    可按班级筛选;多班联考(>1 个分组)时附带全员口径的各班对比 group_comparisons。
    """
    session = await crud_assessment.assessment.get_gradebook_session(
        db, session_id=session_id, owner=owner
    )
    if session is None:
        raise NotFound("Assessment session not found")

    items, graded_by_item, counted = collect_session_item_scores(
        session,
        assessment_common.filter_participations(
            session.participations, group_label=group_label, ungrouped=ungrouped
        ),
    )

    kps_by_item = await assessment_common.knowledge_points_by_item(
        db, [(item.id, item.source_question_id) for item in items]
    )

    # 按知识点累加各关联条目的得分与满分
    buckets: Dict[int, Dict[str, Any]] = {}
    untagged_item_count = 0

    for item in items:
        kps = kps_by_item.get(item.id, [])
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
                "subject_id": kp.subject_id,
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


def collect_session_item_scores(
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
        if not assessment_common.is_counted(participation):
            continue
        counted += 1
        attempt = participation.attempts[-1] if participation.attempts else None
        if attempt is None:
            continue
        for response in attempt.responses:
            if response.item_id not in graded_by_item:
                continue
            latest = assessment_common.latest_grade(response)
            if (
                latest is not None
                and latest.status == GradeStatus.GRADED.value
                and latest.score is not None
            ):
                graded_by_item[response.item_id].append(latest.score)
    return items, graded_by_item, counted

# endregion


# region 私有方法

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
        counted = [p for p in groups[key] if assessment_common.is_counted(p)]
        # 只用“全部条目都已评分”的作答计算均分,避免半录分拉低平均值。
        totals: List[Decimal] = []
        for participation in counted:
            attempt = participation.attempts[-1] if participation.attempts else None
            if attempt is None or assessment_common.attempt_graded_count(attempt, items) < len(items):
                continue
            totals.append(
                sum(
                    (
                        g.score
                        for g in (
                            assessment_common.latest_grade(r) for r in attempt.responses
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

# endregion
