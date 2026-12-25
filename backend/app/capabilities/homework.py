"""平时作业能力:题目原件与题库关联。

按作业所属空间判权(assessment_authz):查看原件需 VIEW,增删与关联需 EDIT。
关联的题目另须对操作人可读,由服务层校验。
"""
from __future__ import annotations

from typing import Any, List, Optional

from pydantic import BaseModel

from app.crud import crud_assessment
from app.models.assessment import AssessmentAttachment, AssessmentSession, OwnerRef
from app.services import assessment_authz, homework_service
from app.services.assessment_authz import AssessmentAccess

from .base import Authz, Capability, Scope
from .context import ExecutionContext
from .errors import NotFound
from .registry import register


# region 输入

class HomeworkInput(BaseModel):
    session_id: int


class AttachmentAddInput(HomeworkInput):
    filename: str
    data: bytes


class AttachmentInput(HomeworkInput):
    attachment_id: int


class QuestionLinkInput(HomeworkInput):
    item_id: int
    question_id: Optional[int] = None
    record_mistakes: bool = True

# endregion


# region 能力

class _HomeworkCapability(Capability[Any, Any]):
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    minimum: AssessmentAccess = AssessmentAccess.EDIT

    async def load(self, ctx: ExecutionContext, inp: HomeworkInput) -> AssessmentSession:
        session = await crud_assessment.assessment.get_session_unscoped(
            ctx.db, session_id=inp.session_id
        )
        if session is None:
            raise NotFound("Assessment session not found")
        return session

    async def authorize(self, ctx: ExecutionContext, inp: Any, target: AssessmentSession) -> None:
        await assessment_authz.require_owner_access(
            ctx.db,
            ctx.actor,
            OwnerRef.of(target),
            self.minimum,
            not_found_detail="Assessment session not found",
        )


@register
class ListAttachments(_HomeworkCapability):
    name = "homework.list_attachments"
    description = "List the original question pages (photos or PDF pages) attached to homework."
    input_model = HomeworkInput
    minimum = AssessmentAccess.VIEW
    mutating = False

    async def execute(
        self, ctx: ExecutionContext, inp: HomeworkInput, target: AssessmentSession
    ) -> List[AssessmentAttachment]:
        return await homework_service.list_attachments(ctx.db, session=target)


@register
class AddAttachment(_HomeworkCapability):
    name = "homework.add_attachment"
    description = "Attach a photo or PDF of the original questions to homework."
    input_model = AttachmentAddInput
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: AttachmentAddInput, target: AssessmentSession
    ) -> List[AssessmentAttachment]:
        return await homework_service.add_attachment(
            ctx.db, session=target, filename=inp.filename, data=inp.data, actor=ctx.actor
        )


@register
class ReadAttachment(_HomeworkCapability):
    name = "homework.read_attachment"
    description = "Read one original question page."
    input_model = AttachmentInput
    minimum = AssessmentAccess.VIEW
    mutating = False

    async def execute(
        self, ctx: ExecutionContext, inp: AttachmentInput, target: AssessmentSession
    ) -> AssessmentAttachment:
        return await homework_service.get_attachment(
            ctx.db, session=target, attachment_id=inp.attachment_id
        )


@register
class DeleteAttachment(_HomeworkCapability):
    name = "homework.delete_attachment"
    description = "Remove one original question page."
    input_model = AttachmentInput
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: AttachmentInput, target: AssessmentSession
    ) -> None:
        await homework_service.delete_attachment(
            ctx.db, session=target, attachment_id=inp.attachment_id
        )


@register
class LinkQuestion(_HomeworkCapability):
    name = "homework.link_question"
    description = "Link a homework question to a question bank question, optionally recording mistakes."
    input_model = QuestionLinkInput
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: QuestionLinkInput, target: AssessmentSession
    ) -> int:
        return await homework_service.link_question(
            ctx.db,
            session=target,
            item_id=inp.item_id,
            question_id=inp.question_id,
            record_mistakes=inp.record_mistakes,
            actor=ctx.actor,
        )

# endregion
