"""学习记录:把成绩推导为统一的学习记录,供学情与错题本读取。

- 记录是推导结果,原始数据是 ResponseGrade。成绩、出席状态或题目关联变化后,由调用方在同一事务内
  调用 `sync_participation`;重复执行结果不变,`rebuild` 可从头重建。
- 本模块不 commit。
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Dict, List, NamedTuple, Optional

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assessment import (
    AssessmentAttempt,
    AssessmentItem,
    AssessmentParticipation,
    AssessmentResponse,
    AssessmentSession,
    GradeStatus,
    LearningRecord,
    ResponseGrade,
    StudentMistake,
)
from app.services import assessment_common


class _Result(NamedTuple):
    """一条作答当前有效的得分。"""

    response_id: int
    item_id: int
    item_key: str
    question_id: Optional[int]
    score: Decimal
    max_score: Decimal
    grading_method: str
    recorded_at: datetime


# region 公开方法

async def sync_participation(db: AsyncSession, participation_id: int) -> None:
    """按当前成绩更新一名学生在一次任务中的学习记录,并为新出现的错题建立错题本条目。"""
    await db.flush()
    participation = await db.get(AssessmentParticipation, participation_id)
    if participation is None:
        return

    records = {r.response_id: r for r in await _existing_records(db, participation_id)}
    results: List[_Result] = []
    if participation.student_id is not None and assessment_common.is_counted(participation):
        results = await _current_results(db, participation_id)

    # 1. 不再有效的记录(清空分数、标为缺席等)直接删除
    valid_ids = {r.response_id for r in results}
    for response_id, record in records.items():
        if response_id not in valid_ids:
            await db.delete(record)
    if not results:
        await db.flush()
        return

    # 2. 新增或更新
    session = await db.get(AssessmentSession, participation.session_id)
    assert session is not None
    settings = assessment_common.settings_for(session)
    excluded = set(settings.mistake_excluded_item_keys)
    mistake_question_ids: set[int] = set()
    for result in results:
        record = records.get(result.response_id)
        if record is None:
            record = LearningRecord(response_id=result.response_id)
            db.add(record)
        record.student_id = participation.student_id
        record.session_id = session.id
        record.item_id = result.item_id
        record.question_id = result.question_id
        record.score = result.score
        record.max_score = result.max_score
        record.grading_method = result.grading_method
        record.recorded_at = result.recorded_at
        # 得分率 < 阈值 ⇔ score < max_score × 阈值(避免除法精度问题)
        record.is_mistake = (
            settings.record_mistakes
            and result.item_key not in excluded
            and result.score < result.max_score * settings.mistake_threshold
        )
        if record.is_mistake and result.question_id is not None:
            mistake_question_ids.add(result.question_id)

    # 3. 错题本条目只在第一次做错时建立,之后不随改分删除
    await _ensure_mistakes(db, participation.student_id, mistake_question_ids)
    await db.flush()


async def rebuild(db: AsyncSession, *, student_id: Optional[int] = None) -> None:
    """从成绩重建学习记录(可只重建一名学生),结果与逐次更新一致。"""
    stmt = select(AssessmentParticipation.id).where(AssessmentParticipation.student_id.is_not(None))
    if student_id is not None:
        stmt = stmt.where(AssessmentParticipation.student_id == student_id)
    for participation_id in (await db.scalars(stmt.order_by(AssessmentParticipation.id))).all():
        await sync_participation(db, participation_id)

# endregion


# region 私有方法

async def _existing_records(db: AsyncSession, participation_id: int) -> List[LearningRecord]:
    rows = await db.scalars(
        select(LearningRecord)
        .join(AssessmentResponse, AssessmentResponse.id == LearningRecord.response_id)
        .join(AssessmentAttempt, AssessmentAttempt.id == AssessmentResponse.attempt_id)
        .where(AssessmentAttempt.participation_id == participation_id)
    )
    return list(rows.all())


async def _current_results(db: AsyncSession, participation_id: int) -> List[_Result]:
    """最近一次作答中,最新一版评分有效且有分的条目。"""
    attempt_id = await db.scalar(
        select(AssessmentAttempt.id)
        .where(AssessmentAttempt.participation_id == participation_id)
        .order_by(AssessmentAttempt.attempt_no.desc())
        .limit(1)
    )
    if attempt_id is None:
        return []
    # 每条作答的最新版本号,以及第一次得分的时间
    latest = (
        select(
            ResponseGrade.response_id,
            func.max(ResponseGrade.revision).label("revision"),
        )
        .join(AssessmentResponse, AssessmentResponse.id == ResponseGrade.response_id)
        .where(AssessmentResponse.attempt_id == attempt_id)
        .group_by(ResponseGrade.response_id)
        .subquery()
    )
    first_scored: Dict[int, datetime] = {
        int(response_id): graded_at
        for response_id, graded_at in (
            await db.execute(
                select(ResponseGrade.response_id, func.min(ResponseGrade.graded_at))
                .join(AssessmentResponse, AssessmentResponse.id == ResponseGrade.response_id)
                .where(
                    AssessmentResponse.attempt_id == attempt_id,
                    ResponseGrade.score.is_not(None),
                )
                .group_by(ResponseGrade.response_id)
            )
        ).all()
    }
    rows = await db.execute(
        select(
            ResponseGrade.response_id,
            AssessmentItem.id,
            AssessmentItem.item_key,
            AssessmentItem.source_question_id,
            ResponseGrade.score,
            AssessmentItem.max_score,
            ResponseGrade.grading_method,
        )
        .join(
            latest,
            and_(
                latest.c.response_id == ResponseGrade.response_id,
                latest.c.revision == ResponseGrade.revision,
            ),
        )
        .join(AssessmentResponse, AssessmentResponse.id == ResponseGrade.response_id)
        .join(AssessmentItem, AssessmentItem.id == AssessmentResponse.item_id)
        .where(
            ResponseGrade.status == GradeStatus.GRADED.value,
            ResponseGrade.score.is_not(None),
        )
        .order_by(AssessmentItem.position)
    )
    return [_Result(*row, first_scored[int(row[0])]) for row in rows.all()]


async def _ensure_mistakes(db: AsyncSession, student_id: int, question_ids: set[int]) -> None:
    if not question_ids:
        return
    existing = set(
        (
            await db.scalars(
                select(StudentMistake.question_id).where(
                    StudentMistake.student_id == student_id,
                    StudentMistake.question_id.in_(question_ids),
                )
            )
        ).all()
    )
    for question_id in sorted(question_ids - existing):
        db.add(StudentMistake(student_id=student_id, question_id=question_id))

# endregion
