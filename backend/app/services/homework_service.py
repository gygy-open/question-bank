"""平时作业:题目原件(照片 / PDF),以及把其中的题与题库题目关联。

题目原件与题目关联都是标注,不属于冻结内容,完成批改后也可以修改。
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import List, Optional, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Conflict, Invalid, NotFound, Unprocessable
from app.core import storage
from app.core.api_errors import ErrorCode
from app.crud.crud_question import is_question_visible
from app.models.assessment import (
    MARK_ITEM_TYPE,
    AssessmentAttachment,
    AssessmentItem,
    AssessmentParticipation,
    AssessmentSession,
    AssessmentVersion,
    LearningRecord,
)
from app.models.question import Question
from app.models.user import User
from app.services import assessment_common, learning_record_service, media_service
from app.services.importing.pdf_ingest import render_pdf_pages

# 一份作业最多保留的原件页数。
MAX_ATTACHMENTS = 30


@dataclass(frozen=True)
class _Page:
    data: bytes
    mime: str
    width: Optional[int]
    height: Optional[int]


# region 题目原件

async def list_attachments(
    db: AsyncSession, *, session: AssessmentSession
) -> List[AssessmentAttachment]:
    rows = await db.scalars(
        select(AssessmentAttachment)
        .where(AssessmentAttachment.assessment_id == await _assessment_id(db, session))
        .order_by(AssessmentAttachment.position, AssessmentAttachment.id)
    )
    return list(rows.all())


async def add_attachment(
    db: AsyncSession, *, session: AssessmentSession, filename: str, data: bytes, actor: User
) -> List[AssessmentAttachment]:
    """保存一张照片或一份 PDF(按页拆成图片),返回新增的各页。"""
    assessment_id = await _assessment_id(db, session)
    count, last = (
        await db.execute(
            select(func.count(AssessmentAttachment.id), func.max(AssessmentAttachment.position)).where(
                AssessmentAttachment.assessment_id == assessment_id
            )
        )
    ).one()
    pages = await _to_pages(data, remaining=MAX_ATTACHMENTS - count)
    start = 0 if last is None else last + 1
    rows: List[AssessmentAttachment] = []
    for offset, page in enumerate(pages):
        rows.append(
            AssessmentAttachment(
                assessment_id=assessment_id,
                position=start + offset,
                filename=filename[:255],
                sha256=await asyncio.to_thread(storage.put_bytes, page.data),
                mime=page.mime,
                byte_size=len(page.data),
                width=page.width,
                height=page.height,
                uploaded_by=actor.id,
            )
        )
    db.add_all(rows)
    await db.commit()
    return rows


async def get_attachment(
    db: AsyncSession, *, session: AssessmentSession, attachment_id: int
) -> AssessmentAttachment:
    row = await db.scalar(
        select(AssessmentAttachment).where(
            AssessmentAttachment.id == attachment_id,
            AssessmentAttachment.assessment_id == await _assessment_id(db, session),
        )
    )
    if row is None:
        raise NotFound("Attachment not found")
    return row


async def delete_attachment(
    db: AsyncSession, *, session: AssessmentSession, attachment_id: int
) -> None:
    """删除一页原件;图片文件由存储回收任务在宽限期后清理。"""
    await db.delete(await get_attachment(db, session=session, attachment_id=attachment_id))
    await db.commit()

# endregion


# region 关联题库题目

async def link_question(
    db: AsyncSession,
    *,
    session: AssessmentSession,
    item_id: int,
    question_id: Optional[int],
    record_mistakes: bool,
    actor: User,
) -> int:
    """把作业里的一道题关联到题库题目(question_id 为空表示取消),返回因此进入错题本的学生数。

    同一份作业的各次布置共用题目,因此全部同步。record_mistakes 为 False 时把该题加入
    “不计入错题本”,之后重建学习记录也保持不变;学情不受影响。
    """
    item = await db.scalar(
        select(AssessmentItem).where(
            AssessmentItem.id == item_id, AssessmentItem.version_id == session.version_id
        )
    )
    if item is None:
        raise NotFound("Assessment item not found")
    if item.item_type != MARK_ITEM_TYPE:
        raise Invalid("从稿件布置的题目已有来源,不能更改")
    question: Optional[Question] = None
    if question_id is not None:
        question = await db.get(Question, question_id)
        if question is None or question.deleted_at is not None or not is_question_visible(question, actor):
            raise NotFound("Question not found")

    try:
        item.source_question_id = question.id if question is not None else None
        item.source_question_revision = question.content_revision if question is not None else None
        sessions = (
            await db.scalars(
                select(AssessmentSession).where(AssessmentSession.version_id == session.version_id)
            )
        ).all()
        for row in sessions:
            _set_excluded(row, item.item_key, excluded=not record_mistakes, actor=actor)
        await assessment_common.write_event(
            db,
            session_id=session.id,
            actor_id=actor.id,
            event_type="question_linked",
            summary="Linked a homework question to the question bank",
            payload={"question_id": question_id, "record_mistakes": record_mistakes},
            target_type="assessment_item",
            target_id=str(item.id),
        )
        await _sync_sessions(db, [row.id for row in sessions])
        added = 0
        if question is not None:
            added = await db.scalar(
                select(func.count(LearningRecord.student_id.distinct())).where(
                    LearningRecord.item_id == item.id, LearningRecord.is_mistake.is_(True)
                )
            )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return int(added or 0)

# endregion


# region 私有方法

async def _assessment_id(db: AsyncSession, session: AssessmentSession) -> int:
    assessment_id = await db.scalar(
        select(AssessmentVersion.assessment_id).where(AssessmentVersion.id == session.version_id)
    )
    assert assessment_id is not None
    return assessment_id


async def _to_pages(data: bytes, *, remaining: int) -> List[_Page]:
    if remaining <= 0:
        raise _too_many()
    if not data.startswith(b"%PDF"):
        info = media_service.sniff(data)
        return [_Page(data, info.mime, info.width, info.height)]
    try:
        images = await asyncio.to_thread(render_pdf_pages, data, max_pages=MAX_ATTACHMENTS)
    except ValueError as exc:
        raise Unprocessable(
            f"PDF 打不开、有密码,或超过 {MAX_ATTACHMENTS} 页",
            ErrorCode.HOMEWORK_PDF_UNREADABLE,
            {"limit": MAX_ATTACHMENTS},
        ) from exc
    if len(images) > remaining:
        raise _too_many()
    pages: List[_Page] = []
    for image in images:
        info = media_service.sniff(image)
        pages.append(_Page(image, info.mime, info.width, info.height))
    return pages


def _too_many() -> Conflict:
    return Conflict(
        f"一份作业最多保存 {MAX_ATTACHMENTS} 页原件",
        ErrorCode.HOMEWORK_TOO_MANY_ATTACHMENTS,
        {"limit": MAX_ATTACHMENTS},
    )


def _set_excluded(session: AssessmentSession, item_key: str, *, excluded: bool, actor: User) -> None:
    """改动某次布置的“不计入错题本”清单;revision +1 使并发中的设置修改失败而不是互相覆盖。"""
    settings = assessment_common.settings_for(session)
    keys = [key for key in settings.mistake_excluded_item_keys if key != item_key]
    if excluded:
        keys.append(item_key)
    if keys == settings.mistake_excluded_item_keys:
        return
    settings.mistake_excluded_item_keys = keys
    session.settings = assessment_common.settings_json(settings)
    session.revision += 1
    session.updated_by = actor.id


async def _sync_sessions(db: AsyncSession, session_ids: Sequence[int]) -> None:
    participation_ids = await db.scalars(
        select(AssessmentParticipation.id).where(
            AssessmentParticipation.session_id.in_(session_ids),
            AssessmentParticipation.student_id.is_not(None),
        )
    )
    for participation_id in participation_ids.all():
        await learning_record_service.sync_participation(db, participation_id)

# endregion
