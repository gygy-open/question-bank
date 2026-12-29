"""评分:状态机、录分、出席状态与成绩册导入导出。

- 状态机:not_started(未录分)→ in_progress(录分中)→ finalized(已完成批改,只读)。
  首次录分 / 导分时自动进入 in_progress(grading/start 仅为兼容保留);finalize 只锁定成绩并校验完整性,
  统计与学情均随录分实时更新,与定稿无关。
- **追加式评分**:attempt.revision CAS;逐条 item 懒建 Response + 追加 ResponseGrade(不 UPDATE 历史)。
  逐题录分、一键确认与 Excel 导入都经由 `apply_grades`,它是唯一的写分入口。
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Conflict, Invalid, NotFound, Unprocessable
from app.crud import crud_assessment
from app.models.assessment import (
    AssessmentAttempt,
    AssessmentItem,
    AssessmentParticipation,
    AssessmentResponse,
    AssessmentSession,
    AssessmentVersion,
    AttemptStatus,
    AttendanceStatus,
    GradeStatus,
    GradingMethod,
    GradingStatus,
    OwnerRef,
    ParticipationStatus,
    ResponseGrade,
    ResponseStatus,
)
from app.models.submission import GradeSuggestion, SuggestionStatus
from app.models.user import User
from app.services import (
    assessment_common,
    assessment_excel,
    assessment_service,
    learning_record_service,
    student_answers,
)

# region 公开方法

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
        await assessment_common.write_event(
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
    return assessment_service.session_detail(detail)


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
        if participation.attendance_status in assessment_common.UNGRADED_ATTENDANCE:
            continue
        if participation.status == ParticipationStatus.WITHDRAWN.value:
            continue
        attempt = participation.attempts[-1] if participation.attempts else None
        if assessment_common.attempt_graded_count(attempt, items) < item_count:
            incomplete.append(participation.participant_key)
    if incomplete:
        raise Conflict(f"还有 {len(incomplete)} 名学生没有录完分,无法完成批改。没有参加或没交的学生请标为缺席、请假或未交")

    new_revision = session.revision + 1
    try:
        await _transition_grading(
            db,
            session=session,
            from_status=GradingStatus.IN_PROGRESS,
            to_status=GradingStatus.FINALIZED,
            actor=actor,
        )
        await assessment_common.write_event(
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
    return assessment_service.session_detail(detail)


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
        await assessment_common.write_event(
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
    return assessment_service.session_detail(detail)


async def set_attendance(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    participation_id: int,
    attendance_status: AttendanceStatus,
    actor: User,
) -> AssessmentParticipation:
    """设置出席 / 缺席 / 请假 / 未交。后三者不参与得分统计,也不影响完成批改。

    已有的分数保留:误标后改回出席即可恢复。学习记录(学情与错题)随之更新。
    """
    if session.grading_status == GradingStatus.FINALIZED.value:
        raise Conflict("已完成批改,不能再修改出席状态")
    loaded = await crud_assessment.assessment.get_gradebook_session(
        db, session_id=session.id, owner=OwnerRef.of(session)
    )
    assert loaded is not None
    participation = next((p for p in loaded.participations if p.id == participation_id), None)
    if participation is None:
        raise NotFound("Participation not found")
    previous = participation.attendance_status
    if previous == attendance_status.value:
        return participation

    try:
        participation.attendance_status = attendance_status.value
        await learning_record_service.sync_participation(db, participation.id)
        await assessment_common.write_event(
            db,
            session_id=loaded.id,
            actor_id=actor.id,
            event_type="attendance_changed",
            summary="Changed attendance",
            payload={"from": previous, "to": attendance_status.value},
            target_type="assessment_participation",
            target_id=str(participation.id),
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return participation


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
            score = assessment_common.validate_score(Decimal(str(score)), item.max_score)
        outcome = raw.get("outcome") or assessment_common.default_outcome(score, item.max_score)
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
            return assessment_common.attempt_read(attempt, version.items)

    try:
        # 未录分的任务在第一笔成绩写入时自动进入“录分中”
        if session.grading_status == GradingStatus.NOT_STARTED.value:
            await ensure_grading_started(db, session=session, actor=actor, reason="grades")
        changes = await apply_grades(
            db,
            attempt=attempt,
            version=version,
            expected_revision=expected_revision,
            normalized=normalized,
            actor=actor,
        )

        await assessment_common.write_event(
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
    return assessment_common.attempt_read(refreshed, refreshed.participation.session.version.items)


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
    participations = assessment_common.filter_participations(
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
            grade = assessment_common.latest_grade(response) if response is not None else None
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
        "items": [assessment_common.item_read(item) for item in items],
        "participants": rows,
        "page": page,
        "page_size": page_size,
        "total": total,
        "group_labels": assessment_common.group_labels(session.participations),
    }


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
                latest = assessment_common.latest_grade(response)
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
                outcome = assessment_common.default_outcome(score, item.max_score)
                normalized.append(
                    (item_id, score, outcome, None, GradingMethod.IMPORTED.value)
                )
            if not normalized:
                continue
            await apply_grades(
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
            await ensure_grading_started(db, session=session, actor=actor, reason="import")

        await assessment_common.write_event(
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


async def ensure_grading_started(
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
        await assessment_common.write_event(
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


async def apply_grades(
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
            prev = assessment_common.latest_grade(response)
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
        db,
        attempt_id=attempt.id,
        grades=new_grade_by_item,
        responses=responses,
        items=item_map,
        actor=actor,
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
            latest = assessment_common.latest_grade(response)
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

    # 学情与错题只读学习记录,成绩变化后在同一事务内更新
    await learning_record_service.sync_participation(db, attempt.participation_id)
    return changes

# endregion


# region 私有方法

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


async def _resolve_suggestions(
    db: AsyncSession,
    *,
    attempt_id: int,
    grades: Dict[int, ResponseGrade],
    responses: Dict[int, AssessmentResponse],
    items: Dict[int, AssessmentItem],
    actor: User,
) -> None:
    """成绩写入后了结对应的 AI 建议:分数一致记为采纳,不同记为修改。

    放在唯一的写分路径里,一键确认、逐题录分、Excel 导入都能统计到建议的采纳情况。
    识别出的作答随成绩一起成为正式作答;老师更正过的作答不覆盖。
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
        response = responses[suggestion.item_id]
        current = student_answers.formal(response.answer_payload)
        if current is not None and current["source"] == student_answers.SOURCE_TEACHER:
            continue
        content = student_answers.suggestion_content(suggestion, items[suggestion.item_id])
        if content is not None:
            response.answer_payload = student_answers.recognized(content)
    await db.flush()


def _import_errors_payload(
    errors: List[assessment_excel.ScoreImportIssue],
) -> List[Dict[str, Any]]:
    return [{"row": e.row, "field": e.field, "message": e.message} for e in errors]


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

# endregion
