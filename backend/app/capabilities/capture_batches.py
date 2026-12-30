"""整叠收卷能力(docs/specs/assessment-grading.md §6)。

老师端一律要求作业所属空间的 EDIT 权限。手机端凭证只能新建批次、向自己的批次追加页面:
`session_id` 收窄到凭证对应的作业,`ticket_id` 收窄到该凭证建立的批次。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from app.crud import crud_assessment
from app.models.assessment import AssessmentSession
from app.models.submission import CaptureBatch, CaptureBatchPage, SubmissionSource
from app.schemas.capture import CapturePageLayout
from app.services import capture_batch_service, capture_naming, submission_service
from app.services.assessment_authz import AssessmentAccess

from .base import Authz, Capability, Scope
from .context import ExecutionContext
from .errors import NotFound
from .registry import register
from .submissions import SessionInput, _require, _SessionCapability


# region 输入模型

class BatchCreateInput(SessionInput):
    expected_pages: int
    source: SubmissionSource = SubmissionSource.UPLOAD
    ticket_id: Optional[int] = None


class PdfBatchCreateInput(SessionInput):
    # 二进制文件对象;上传实现不一定是 BinaryIO 的子类,不做类型校验。
    stream: Any
    name: str = Field(max_length=1000)


class BatchInput(BaseModel):
    batch_id: int
    # 手机端凭证使用。
    session_id: Optional[int] = None
    ticket_id: Optional[int] = None


class BatchPageAddInput(BatchInput):
    data: bytes
    client_upload_id: str = Field(min_length=8, max_length=64)
    source_seq: int = Field(ge=0)


class LayoutInput(BatchInput):
    revision: int
    pages: List[CapturePageLayout]


class MergeInput(BatchInput):
    revision: int
    other_batch_id: Optional[int] = None
    other_revision: Optional[int] = None
    back_reversed: bool = False


class RevisionInput(BatchInput):
    revision: int


class ConfirmInput(BatchInput):
    revision: int
    page_ids: List[int]
    modes: Dict[int, str] = Field(default_factory=dict)
    existing: Dict[int, List[int]] = Field(default_factory=dict)


class BatchPageInput(BaseModel):
    page_id: int


class ReassignSheetInput(SessionInput):
    from_attempt_id: int
    to_attempt_id: int
    mode: Literal["move", "swap", "append"]
    expected_from: List[int]
    expected_to: List[int]


class ShiftSheetsInput(SessionInput):
    attempt_id: int
    direction: Literal["forward", "backward"]
    token: Optional[str] = None

# endregion


# region 能力基类

@dataclass(frozen=True)
class _BatchTarget:
    batch: CaptureBatch
    session: AssessmentSession


async def _load_session(ctx: ExecutionContext, session_id: int) -> AssessmentSession:
    session = await crud_assessment.assessment.get_session_unscoped(ctx.db, session_id=session_id)
    if session is None:
        raise NotFound("Capture batch not found")
    return session


class _BatchCapability(Capability[Any, Any]):
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL

    async def load(self, ctx: ExecutionContext, inp: BatchInput) -> _BatchTarget:
        batch = await capture_batch_service.get_batch(ctx.db, inp.batch_id)
        if (inp.session_id is not None and batch.session_id != inp.session_id) or (
            inp.ticket_id is not None and batch.capture_ticket_id != inp.ticket_id
        ):
            raise NotFound("Capture batch not found")
        return _BatchTarget(batch=batch, session=await _load_session(ctx, batch.session_id))

    async def authorize(self, ctx: ExecutionContext, inp: Any, target: _BatchTarget) -> None:
        await _require(ctx, target.session, AssessmentAccess.EDIT, "Capture batch not found")


@dataclass(frozen=True)
class _BatchPageTarget:
    page: CaptureBatchPage
    session: AssessmentSession

# endregion


# region 作业级能力

@register
class ListBatches(_SessionCapability):
    name = "capture_batch.list"
    description = "Answer sheet stacks of a session that are not fully processed."
    input_model = SessionInput
    mutating = False

    async def execute(self, ctx: ExecutionContext, inp: SessionInput, target: AssessmentSession) -> Any:
        return await capture_batch_service.list_batches(ctx.db, target.id)


@register
class CreateImageBatch(_SessionCapability):
    name = "capture_batch.create_images"
    description = "Start an answer sheet stack that will receive photos one by one."
    input_model = BatchCreateInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: BatchCreateInput, target: AssessmentSession) -> Any:
        return await capture_batch_service.create_image_batch(
            ctx.db,
            session=target,
            expected_pages=inp.expected_pages,
            source=inp.source,
            ticket_id=inp.ticket_id,
            actor=ctx.actor,
        )


@register
class CreatePdfBatch(_SessionCapability):
    name = "capture_batch.create_pdf"
    description = "Upload a scanned PDF as an answer sheet stack."
    input_model = PdfBatchCreateInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: PdfBatchCreateInput, target: AssessmentSession) -> Any:
        return await capture_batch_service.create_pdf_batch(
            ctx.db, session=target, stream=inp.stream, name=inp.name, actor=ctx.actor
        )


@register
class ReassignSheet(_SessionCapability):
    name = "submission.reassign_sheet"
    description = "Move, swap or append one student's whole answer sheet to another student."
    input_model = ReassignSheetInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: ReassignSheetInput, target: AssessmentSession) -> None:
        await submission_service.reassign_sheet(
            ctx.db,
            session=target,
            from_attempt_id=inp.from_attempt_id,
            to_attempt_id=inp.to_attempt_id,
            mode=inp.mode,
            expected_from=inp.expected_from,
            expected_to=inp.expected_to,
            actor=ctx.actor,
        )


@register
class ShiftSheets(_SessionCapability):
    name = "submission.shift_sheets"
    description = "Preview or apply shifting answer sheets by one student into an empty slot."
    input_model = ShiftSheetsInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: ShiftSheetsInput, target: AssessmentSession) -> Any:
        return await submission_service.shift_sheets(
            ctx.db,
            session=target,
            attempt_id=inp.attempt_id,
            direction=inp.direction,
            token=inp.token,
            actor=ctx.actor,
        )

# endregion


# region 批次级能力

@register
class GetBatch(_BatchCapability):
    name = "capture_batch.get"
    description = "Pages, sheet boundaries and roster of one answer sheet stack."
    input_model = BatchInput
    mutating = False

    async def execute(self, ctx: ExecutionContext, inp: BatchInput, target: _BatchTarget) -> Any:
        return await capture_batch_service.get_detail(ctx.db, target.batch)


@register
class AddBatchPage(_BatchCapability):
    name = "capture_batch.add_page"
    description = "Add one photo to an answer sheet stack (idempotent by client upload id)."
    input_model = BatchPageAddInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: BatchPageAddInput, target: _BatchTarget) -> Any:
        return await capture_batch_service.add_batch_page(
            ctx.db,
            session=target.session,
            batch=target.batch,
            data=inp.data,
            client_upload_id=inp.client_upload_id,
            source_seq=inp.source_seq,
        )


@register
class FinishUpload(_BatchCapability):
    name = "capture_batch.finish_upload"
    description = "Continue with the pages that arrived when some are missing."
    input_model = BatchInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: BatchInput, target: _BatchTarget) -> None:
        await capture_batch_service.finish_upload(ctx.db, session=target.session, batch=target.batch)


@register
class UpdateLayout(_BatchCapability):
    name = "capture_batch.update_layout"
    description = "Save page order, sheet boundaries, student assignment and exclusions of a stack."
    input_model = LayoutInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: LayoutInput, target: _BatchTarget) -> int:
        return await capture_batch_service.update_layout(
            ctx.db,
            session=target.session,
            batch=target.batch,
            revision=inp.revision,
            layout=[capture_batch_service.PageLayout(**page.model_dump()) for page in inp.pages],
        )


@register
class MergeDuplex(_BatchCapability):
    name = "capture_batch.merge_duplex"
    description = "Interleave front sides with back sides scanned separately."
    input_model = MergeInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: MergeInput, target: _BatchTarget) -> int:
        return await capture_batch_service.merge_duplex(
            ctx.db,
            session=target.session,
            batch=target.batch,
            revision=inp.revision,
            other_batch_id=inp.other_batch_id,
            other_revision=inp.other_revision,
            back_reversed=inp.back_reversed,
        )


@register
class ConfirmBatch(_BatchCapability):
    name = "capture_batch.confirm"
    description = "Collect selected sheets of a stack as students' answer sheets."
    input_model = ConfirmInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: ConfirmInput, target: _BatchTarget) -> Any:
        return await capture_batch_service.confirm(
            ctx.db,
            session=target.session,
            batch=target.batch,
            revision=inp.revision,
            page_ids=inp.page_ids,
            modes=inp.modes,
            existing=inp.existing,
            actor=ctx.actor,
        )


@register
class CompleteBatch(_BatchCapability):
    name = "capture_batch.complete"
    description = "Finish a stack whose remaining pages are all excluded."
    input_model = RevisionInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: RevisionInput, target: _BatchTarget) -> None:
        await capture_batch_service.complete_batch(
            ctx.db, session=target.session, batch=target.batch, revision=inp.revision
        )


@register
class DiscardBatch(_BatchCapability):
    name = "capture_batch.discard"
    description = "Discard a stack; sheets already collected are kept."
    input_model = BatchInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: BatchInput, target: _BatchTarget) -> None:
        await capture_batch_service.discard_batch(
            ctx.db, session=target.session, batch=target.batch, actor=ctx.actor
        )

@register
class PreviewNaming(_BatchCapability):
    name = "capture_batch.naming_preview"
    description = "Which AI service would receive how many pages when reading student names."
    input_model = BatchInput
    mutating = False

    async def execute(self, ctx: ExecutionContext, inp: BatchInput, target: _BatchTarget) -> Any:
        return await capture_naming.preview(ctx.db, batch=target.batch, actor=ctx.actor)


@register
class StartNaming(_BatchCapability):
    name = "capture_batch.start_naming"
    description = "Read names on the first page of each sheet with AI and pre-fill students."
    input_model = BatchInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: BatchInput, target: _BatchTarget) -> None:
        await capture_naming.start(ctx.db, session=target.session, batch=target.batch, actor=ctx.actor)


@register
class StopNaming(_BatchCapability):
    name = "capture_batch.stop_naming"
    description = "Stop reading names; assignments already made are kept."
    input_model = BatchInput
    mutating = True

    async def execute(self, ctx: ExecutionContext, inp: BatchInput, target: _BatchTarget) -> None:
        await capture_naming.stop(ctx.db, batch=target.batch)

# endregion


# region 页面级能力

@register
class ReadBatchPage(Capability[Any, Any]):
    name = "capture_batch.read_page"
    description = "Locate the stored photo of one staged page."
    input_model = BatchPageInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = False

    async def load(self, ctx: ExecutionContext, inp: BatchPageInput) -> _BatchPageTarget:
        page, batch = await capture_batch_service.get_page(ctx.db, inp.page_id)
        return _BatchPageTarget(page=page, session=await _load_session(ctx, batch.session_id))

    async def authorize(self, ctx: ExecutionContext, inp: Any, target: _BatchPageTarget) -> None:
        await _require(ctx, target.session, AssessmentAccess.EDIT, "Capture page not found")

    async def execute(
        self, ctx: ExecutionContext, inp: BatchPageInput, target: _BatchPageTarget
    ) -> CaptureBatchPage:
        return target.page

# endregion
