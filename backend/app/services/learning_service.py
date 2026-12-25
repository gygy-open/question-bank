"""学情:学生错题本与跨任务的个人学情。

只读学习记录(`learning_records`),不直接查询成绩表,因此不关心记录来自哪种活动。
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, NamedTuple, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.capabilities.errors import Invalid, NotFound
from app.core.permissions import accessible_subject_ids
from app.models.assessment import (
    AssessmentSession,
    LearningRecord,
    MistakeStatus,
    Student,
    StudentMistake,
)
from app.models.knowledge_point import KnowledgePoint
from app.models.question import Question
from app.models.user import User
from app.services import assessment_common


class _Mistake(NamedTuple):
    """一道错题:错题本条目 + 由学习记录推导的次数、最近一次做错的记录与当前状态。"""

    entry: StudentMistake
    question: Question
    records: List[LearningRecord]
    count: int
    last: LearningRecord
    status: str


# region 公开方法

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
    mistakes = [
        m
        for m in await _load_mistakes(db, student.id)
        if (status is None or m.status == status)
        and (subject_id is None or m.question.subject_id == subject_id)
    ]
    kps_by_item = await assessment_common.knowledge_points_by_item(
        db, list({(r.item_id, r.question_id) for m in mistakes for r in m.records})
    )

    items: List[Dict[str, Any]] = []
    hidden_count = 0
    for m in mistakes:
        kps = {kp.id: kp.name for r in m.records for kp in kps_by_item.get(r.item_id, [])}
        if knowledge_point_id is not None and knowledge_point_id not in kps:
            continue
        if not _subject_visible(viewer, m.question.subject_id):
            hidden_count += 1
            continue
        items.append(_mistake_read(m, [kps[kp_id] for kp_id in sorted(kps)]))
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
    mistake = next((m for m in await _load_mistakes(db, student.id) if m.entry.id == mistake_id), None)
    if mistake is None or not _subject_visible(viewer, mistake.question.subject_id):
        raise NotFound("Student mistake not found")

    if status is not None:
        if status not in {s.value for s in MistakeStatus}:
            raise Invalid("非法的错题状态")
        mistake.entry.status = status
        mistake.entry.status_changed_at = datetime.utcnow()
    if notes_provided:
        mistake.entry.notes = notes

    await db.commit()
    page = await list_student_mistakes(db, student=student, viewer=viewer)
    for item in page["items"]:
        if item["id"] == mistake_id:
            return item
    raise NotFound("Student mistake not found")


async def open_mistake_question_ids(db: AsyncSession, *, student_id: int) -> List[int]:
    """尚未掌握的错题题目 id:错得多的在前,次数相同时最近做错的在前(供生成巩固卷)。"""
    mistakes = [
        m for m in await _load_mistakes(db, student_id) if m.status != MistakeStatus.MASTERED.value
    ]
    # _load_mistakes 已按最近做错排序,稳定排序即可保留次序
    mistakes.sort(key=lambda m: -m.count)
    return [m.question.id for m in mistakes]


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
    """学生个人学情:汇总该学生跨场次的学习记录,按知识点 / 场次 / 题型 / 解答题趋势返回。

    口径:
    - 默认统计全部 purpose(考试、作业做错的题都反映学习情况),可按 purpose 筛选;
    - 所关联题目的题库对查看者不可见时,该条目不计入任何维度,只计入 hidden_count(同 §7.2);
    - subject_id 给出时只统计属于该题库的条目:有关联题目的看题目,没有的看条目标注的知识点。
    """
    records = await _load_records(
        db, student_id=student.id, purpose=purpose, date_from=date_from, date_to=date_to
    )

    # 关联题目 → 题库;题库删除后题目保留但 subject_id 置空:按“非入库题”处理,而不是崩溃
    q_ids = {r.question_id for r in records if r.question_id is not None}
    subject_by_q: Dict[int, Optional[int]] = {}
    if q_ids:
        for qid, sid in (
            await db.execute(select(Question.id, Question.subject_id).where(Question.id.in_(q_ids)))
        ).all():
            subject_by_q[int(qid)] = int(sid) if sid is not None else None
    # 看不到的题库里的知识点也不展示
    kps_by_item: Dict[int, List[KnowledgePoint]] = {
        item_id: [kp for kp in kps if _subject_visible(viewer, kp.subject_id)]
        for item_id, kps in (
            await assessment_common.knowledge_points_by_item(
                db, list({(r.item_id, r.question_id) for r in records})
            )
        ).items()
    }

    hidden_count = 0
    kept: List[LearningRecord] = []
    for record in records:
        item_subject = subject_by_q.get(record.question_id) if record.question_id is not None else None
        if not _subject_visible(viewer, item_subject):
            hidden_count += 1
            continue
        if subject_id is not None:
            subjects = (
                {item_subject}
                if record.question_id is not None
                else {kp.subject_id for kp in kps_by_item.get(record.item_id, [])}
            )
            if subject_id not in subjects:
                continue
        kept.append(record)

    # 1. 场次走势(按布置时间升序)
    session_buckets: Dict[int, Dict[str, Any]] = {}
    for record in kept:
        session = record.session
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
        bucket["earned_score"] += record.score
        bucket["possible_score"] += record.max_score
    sessions = sorted(session_buckets.values(), key=lambda b: (b["created_at"], b["session_id"]))
    for bucket in sessions:
        bucket["score_rate"] = _rate(bucket["earned_score"], bucket["possible_score"])
    session_order = {b["session_id"]: idx for idx, b in enumerate(sessions)}

    # 2. 知识点(累计得分率 + 最近一次场次得分率),按累计得分率升序(最薄弱在前)
    kp_buckets: Dict[int, Dict[str, Any]] = {}
    for record in kept:
        for kp in kps_by_item.get(record.item_id, []):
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
            bucket["earned_score"] += record.score
            bucket["possible_score"] += record.max_score
            per = bucket["per_session"].setdefault(
                record.session_id, [Decimal("0"), Decimal("0")]
            )
            per[0] += record.score
            per[1] += record.max_score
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
    for record in kept:
        item = record.item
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
        bucket["earned_score"] += record.score
        bucket["possible_score"] += record.max_score
    items_by_type = sorted(type_buckets.values(), key=lambda b: b["item_type"])
    for bucket in items_by_type:
        bucket["score_rate"] = _rate(bucket["earned_score"], bucket["possible_score"])

    # 4. 解答题(如作文)逐次得分率曲线:即便不计入错题本,也在这里完整呈现
    free_response_trend = [
        {
            "session_id": record.session_id,
            "session_name": record.session.name,
            "created_at": record.session.created_at,
            "item_key": record.item.item_key,
            "position": record.item.position,
            "score": record.score,
            "max_score": record.max_score,
            "score_rate": _rate(record.score, record.max_score) or Decimal("0"),
        }
        for record in kept
        if record.item.item_type == "free_response"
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

# endregion


# region 私有方法

async def _load_records(
    db: AsyncSession,
    *,
    student_id: int,
    purpose: Optional[str],
    date_from: Optional[datetime],
    date_to: Optional[datetime],
) -> List[LearningRecord]:
    """学生的全部学习记录(附任务与条目,仅用于展示名称和题型),日期按布置时间筛选。"""
    stmt = (
        select(LearningRecord)
        .join(AssessmentSession, AssessmentSession.id == LearningRecord.session_id)
        .where(LearningRecord.student_id == student_id)
        .options(selectinload(LearningRecord.session), selectinload(LearningRecord.item))
        .order_by(LearningRecord.id)
    )
    if purpose is not None:
        stmt = stmt.where(AssessmentSession.purpose == purpose)
    if date_from is not None:
        stmt = stmt.where(AssessmentSession.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(AssessmentSession.created_at <= date_to)
    return list((await db.scalars(stmt)).all())


async def _load_mistakes(db: AsyncSession, student_id: int) -> List[_Mistake]:
    """学生当前的全部错题,最近做错的在前。没有做错记录的条目(已更正为做对)不返回。"""
    records_by_question: Dict[int, List[LearningRecord]] = {}
    for record in await db.scalars(
        select(LearningRecord)
        .where(
            LearningRecord.student_id == student_id,
            LearningRecord.is_mistake.is_(True),
            LearningRecord.question_id.is_not(None),
        )
        .options(selectinload(LearningRecord.session))
        .order_by(LearningRecord.recorded_at, LearningRecord.id)
    ):
        records_by_question.setdefault(record.question_id, []).append(record)
    if not records_by_question:
        return []

    mistakes: List[_Mistake] = []
    for entry, question in (
        await db.execute(
            select(StudentMistake, Question)
            .join(Question, Question.id == StudentMistake.question_id)
            .where(
                StudentMistake.student_id == student_id,
                StudentMistake.question_id.in_(records_by_question),
            )
        )
    ).all():
        records = records_by_question[entry.question_id]
        last = records[-1]
        # 改过状态之后又做错,重新视为未掌握
        outdated = entry.status_changed_at is None or last.recorded_at > entry.status_changed_at
        mistakes.append(
            _Mistake(
                entry=entry,
                question=question,
                records=records,
                # 同一次任务里重复出现的题只算一次
                count=len({r.session_id for r in records}),
                last=last,
                status=MistakeStatus.ACTIVE.value if outdated else entry.status,
            )
        )
    mistakes.sort(key=lambda m: (m.last.recorded_at, m.last.id), reverse=True)
    return mistakes


def _mistake_read(mistake: _Mistake, knowledge_point_names: List[str]) -> Dict[str, Any]:
    entry, question, last = mistake.entry, mistake.question, mistake.last
    q_type = question.q_type.value if hasattr(question.q_type, "value") else str(question.q_type)
    return {
        "id": entry.id,
        "subject_id": question.subject_id,
        "student_id": entry.student_id,
        "question_id": entry.question_id,
        "status": mistake.status,
        "mistake_count": mistake.count,
        "last_session_id": last.session_id,
        "last_session_name": last.session.name,
        "last_score": last.score,
        "last_max_score": last.max_score,
        "last_mistake_at": last.recorded_at,
        "mastered_at": entry.status_changed_at
        if mistake.status == MistakeStatus.MASTERED.value
        else None,
        "notes": entry.notes,
        "q_type": q_type,
        "difficulty": question.difficulty,
        "stem_preview": assessment_common.extract_stem_preview(question.content),
        "knowledge_point_names": knowledge_point_names,
        "created_at": entry.created_at,
        "updated_at": entry.updated_at,
    }


def _subject_visible(viewer: User, subject_id: Optional[int]) -> bool:
    """查看者是否可读该题库(None 表示非入库题,恒可见;超管不受限)。"""
    if subject_id is None:
        return True
    allowed = accessible_subject_ids(viewer)
    return allowed is None or subject_id in allowed


def _rate(earned: Decimal, possible: Decimal) -> Optional[Decimal]:
    """得分率(四位小数);满分为 0 时返回 None。"""
    if possible <= 0:
        return None
    return (earned / possible).quantize(Decimal("0.0001"))

# endregion
