"""答卷采集能力:收卷凭证、答卷页与收卷进度(docs/specs/assessment-grading.md)。

判权与教学闭环一致,按作业所属空间经 assessment_authz 判定:查看答卷需 VIEW,其余需 EDIT。
手机端没有登录态,由端点把收卷凭证还原成创建者身份,并以 `session_id` / `ticket_id`
收窄到凭证对应的作业与该凭证上传的页面,再走同一套能力。
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

from app.crud import crud_assessment
from app.models.assessment import AssessmentSession, OwnerRef
from app.models.submission import SubmissionPage, SubmissionSource
from app.schemas.submission import AnswerContent
from app.services import assessment_authz, recognition_service, submission_service
from app.services.assessment_authz import AssessmentAccess

from .base import Authz, Capability, Scope
from .context import ExecutionContext
from .errors import NotFound
from .registry import register


# region 输入模型

class SessionInput(BaseModel):
    session_id: int


class SuggestionConfirmInput(SessionInput):
    # 为空表示全部已识别的答卷。
    attempt_id: Optional[int] = None
    through_id: int = Field(ge=0)


class AttemptInput(BaseModel):
    attempt_id: int
    # 限定作答必须属于该作业(手机端凭证使用)。
    session_id: Optional[int] = None


class PageAddInput(AttemptInput):
    data: bytes
    client_upload_id: str = Field(min_length=8, max_length=64)
    source: SubmissionSource = SubmissionSource.UPLOAD
    ticket_id: Optional[int] = None


class PageInput(BaseModel):
    page_id: int
    # 限定页面必须由该凭证上传(手机端只能删自己拍的)。
    ticket_id: Optional[int] = None


class PageUpdateInput(PageInput):
    attempt_id: Optional[int] = None
    position: Optional[int] = Field(default=None, ge=0)
    rotation: Optional[int] = None


class AnswerSetInput(AttemptInput):
    item_id: int
    expected_revision: int
    # 为空表示撤销老师的更正,恢复识别结果。
    answer: Optional[AnswerContent] = None
    # 为真时按 score 写分(score 为空即清除分数);否则能按规则判分的题按新作答自动改分。
    set_score: bool = False
    score: Optional[Decimal] = Field(default=None, ge=0)

# endregion


# region 能力基类

async def _require(
    ctx: ExecutionContext, session: AssessmentSession, minimum: AssessmentAccess, detail: str
) -> None:
    await assessment_authz.require_owner_access(
        ctx.db, ctx.actor, OwnerRef.of(session), minimum, not_found_detail=detail
    )


class _SessionCapability(Capability[Any, Any]):
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    minimum: AssessmentAccess = AssessmentAccess.EDIT

    async def load(self, ctx: ExecutionContext, inp: SessionInput) -> AssessmentSession:
        session = await crud_assessment.assessment.get_session_unscoped(
            ctx.db, session_id=inp.session_id
        )
        if session is None:
            raise NotFound("Assessment session not found")
        return session

    async def authorize(self, ctx: ExecutionContext, inp: Any, target: AssessmentSession) -> None:
        await _require(ctx, target, self.minimum, "Assessment session not found")


class _AttemptCapability(Capability[Any, Any]):
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    minimum: AssessmentAccess = AssessmentAccess.EDIT

    async def load(self, ctx: ExecutionContext, inp: AttemptInput) -> AssessmentSession:
        session = await crud_assessment.assessment.get_attempt_session(
            ctx.db, attempt_id=inp.attempt_id
        )
        if session is None or (inp.session_id is not None and session.id != inp.session_id):
            raise NotFound("Assessment attempt not found")
        return session

    async def authorize(self, ctx: ExecutionContext, inp: Any, target: AssessmentSession) -> None:
        await _require(ctx, target, self.minimum, "Assessment attempt not found")


@dataclass(frozen=True)
class _PageTarget:
    page: SubmissionPage
    session: AssessmentSession


class _PageCapability(Capability[Any, Any]):
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    minimum: AssessmentAccess = AssessmentAccess.EDIT

    async def load(self, ctx: ExecutionContext, inp: PageInput) -> _PageTarget:
        found = await submission_service.get_page_with_session(ctx.db, inp.page_id)
        if found is None:
            raise NotFound("Answer sheet page not found")
        page, session = found
        if inp.ticket_id is not None and page.capture_ticket_id != inp.ticket_id:
            raise NotFound("Answer sheet page not found")
        return _PageTarget(page=page, session=session)

    async def authorize(self, ctx: ExecutionContext, inp: Any, target: _PageTarget) -> None:
        await _require(ctx, target.session, self.minimum, "Answer sheet page not found")

# endregion


# region 作业级能力

@register
class CreateTicket(_SessionCapability):
    name = "submission.create_ticket"
    description = "Issue a short-lived ticket for collecting answer sheet photos on a phone."
    input_model = SessionInput
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: SessionInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await submission_service.create_ticket(ctx.db, session=target, actor=ctx.actor)


@register
class RevokeTickets(_SessionCapability):
    name = "submission.revoke_tickets"
    description = "Stop photo collection by revoking every active ticket of a session."
    input_model = SessionInput
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: SessionInput, target: AssessmentSession
    ) -> int:
        return await submission_service.revoke_tickets(ctx.db, session=target)


@register
class SubmissionOverview(_SessionCapability):
    name = "submission.overview"
    description = "Collection and grading progress of every participant in a session."
    input_model = SessionInput
    mutating = False
    minimum = AssessmentAccess.VIEW

    async def execute(
        self, ctx: ExecutionContext, inp: SessionInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await submission_service.get_overview(ctx.db, session=target)


@register
class ClearSubmissions(_SessionCapability):
    name = "submission.clear"
    description = "Delete every answer sheet photo of a session; grades are kept."
    input_model = SessionInput
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: SessionInput, target: AssessmentSession
    ) -> int:
        return await submission_service.clear_pages(ctx.db, session=target, actor=ctx.actor)



@register
class RecognizeSession(_SessionCapability):
    name = "submission.recognize_session"
    description = "Queue AI recognition for every collected answer sheet that has not been read yet."
    input_model = SessionInput
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: SessionInput, target: AssessmentSession
    ) -> int:
        return await recognition_service.request_recognition(
            ctx.db, session=target, attempt_id=None, actor=ctx.actor
        )


@register
class StopRecognition(_SessionCapability):
    name = "submission.stop_recognition"
    description = "Cancel queued AI recognition of a session; finished results are kept."
    input_model = SessionInput
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: SessionInput, target: AssessmentSession
    ) -> int:
        return await recognition_service.stop_queued(ctx.db, session=target)


@register
class ConfirmSuggestions(_SessionCapability):
    name = "submission.confirm_suggestions"
    description = "Turn suggested scores that need no individual review into grades."
    input_model = SuggestionConfirmInput
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: SuggestionConfirmInput, target: AssessmentSession
    ) -> Dict[str, int]:
        return await recognition_service.confirm(
            ctx.db,
            session=target,
            attempt_id=inp.attempt_id,
            through_id=inp.through_id,
            actor=ctx.actor,
        )

# endregion


# region 作答级能力

@register
class GetSubmission(_AttemptCapability):
    name = "submission.get"
    description = "Answer sheet pages and current grades of one attempt."
    input_model = AttemptInput
    mutating = False
    minimum = AssessmentAccess.VIEW

    async def execute(
        self, ctx: ExecutionContext, inp: AttemptInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await submission_service.get_submission(
            ctx.db, session=target, attempt_id=inp.attempt_id
        )


@register
class SetAnswer(_AttemptCapability):
    name = "submission.set_answer"
    description = (
        "Correct the recorded answer of one item, re-scoring objective items by the answer key; "
        "an empty answer restores the recognized one."
    )
    input_model = AnswerSetInput
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: AnswerSetInput, target: AssessmentSession
    ) -> Dict[str, Any]:
        return await submission_service.set_answer(
            ctx.db,
            session=target,
            attempt_id=inp.attempt_id,
            item_id=inp.item_id,
            expected_revision=inp.expected_revision,
            answer=inp.answer.model_dump() if inp.answer is not None else None,
            set_score=inp.set_score,
            score=inp.score,
            actor=ctx.actor,
        )


@register
class SubmitAttempt(_AttemptCapability):
    name = "submission.submit"
    description = "Mark photo collection as complete for one attempt."
    input_model = AttemptInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: AttemptInput, target: AssessmentSession) -> Any:
        return await submission_service.submit(
            ctx.db, session=target, attempt_id=inp.attempt_id, actor=ctx.actor
        )


@register
class RecognizeAttempt(_AttemptCapability):
    name = "submission.recognize_attempt"
    description = "Queue AI recognition for one attempt, replacing its unconfirmed suggestions."
    input_model = AttemptInput
    mutating = True

    async def execute(
        self, ctx: ExecutionContext, inp: AttemptInput, target: AssessmentSession
    ) -> int:
        return await recognition_service.request_recognition(
            ctx.db, session=target, attempt_id=inp.attempt_id, actor=ctx.actor
        )


@register
class AddPage(_AttemptCapability):
    name = "submission.add_page"
    description = "Add one answer sheet photo to an attempt (idempotent by client upload id)."
    input_model = PageAddInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: PageAddInput, target: AssessmentSession) -> Any:
        return await submission_service.add_page(
            ctx.db,
            session=target,
            attempt_id=inp.attempt_id,
            data=inp.data,
            client_upload_id=inp.client_upload_id,
            source=inp.source,
            ticket_id=inp.ticket_id,
            actor=ctx.actor,
        )

# endregion


# region 页面级能力

@register
class UpdatePage(_PageCapability):
    name = "submission.update_page"
    description = "Move an answer sheet page to another student or reorder it."
    input_model = PageUpdateInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: PageUpdateInput, target: _PageTarget) -> Any:
        return await submission_service.update_page(
            ctx.db,
            session=target.session,
            page=target.page,
            attempt_id=inp.attempt_id,
            position=inp.position,
            rotation=inp.rotation,
            actor=ctx.actor,
        )


@register
class DeletePage(_PageCapability):
    name = "submission.delete_page"
    description = "Delete one answer sheet page."
    input_model = PageInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: PageInput, target: _PageTarget) -> None:
        await submission_service.delete_page(
            ctx.db, session=target.session, page=target.page, actor=ctx.actor
        )


@register
class ReadPage(_PageCapability):
    name = "submission.read_page"
    description = "Locate the stored photo of one answer sheet page."
    input_model = PageInput
    mutating = False
    minimum = AssessmentAccess.VIEW

    async def execute(
        self, ctx: ExecutionContext, inp: PageInput, target: _PageTarget
    ) -> SubmissionPage:
        return target.page

# endregion
