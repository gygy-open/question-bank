"""整叠收卷 API(docs/specs/assessment-grading.md §6.6)。

老师端沿用登录态;手机端 `/capture/batches*` 只认收卷凭证,只能新建批次和追加页面。
"""
import asyncio
from typing import Any, List

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status

from app import capabilities, models
from app.api import deps
from app.api.v1.endpoints.submissions import ClientUploadId, TicketDep, _read_photo
from app.capabilities import capture_batches as batch_caps
from app.capabilities import submissions as submission_caps
from app.core import storage
from app.core.api_errors import ApiError, ErrorCode
from app.models.submission import SubmissionSource
from app.schemas.capture import (
    CaptureBatchCreate,
    CaptureBatchDetail,
    CaptureBatchRead,
    CaptureConfirmRequest,
    CaptureConfirmResult,
    CaptureLayoutUpdate,
    CaptureMergeRequest,
    CaptureNamingPreview,
    CapturePageRead,
    CaptureRevision,
    CaptureRevisionResult,
    SheetReassignRequest,
    SheetShiftRequest,
    SheetShiftResult,
)
from app.services import answer_images
from app.services.capture_batch_service import MAX_PDF_BYTES

router = APIRouter()

_PRIVATE_IMAGE_HEADERS = {
    # 学生答卷属于个人信息,且可被清除,不允许浏览器落盘缓存。
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
}


async def _run(name: str, db: deps.SessionDep, user: models.User, inp: Any) -> Any:
    return await capabilities.run(name, deps.api_context(db, user), inp)


# region 老师端

@router.get("/assessment-sessions/{session_id}/capture-batches", response_model=List[CaptureBatchRead])
async def list_capture_batches(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await _run("capture_batch.list", db, current_user, submission_caps.SessionInput(session_id=session_id))


@router.post(
    "/assessment-sessions/{session_id}/capture-batches",
    response_model=CaptureBatchRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_capture_batch(
    session_id: int,
    payload: CaptureBatchCreate,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await _run(
        "capture_batch.create_images",
        db,
        current_user,
        batch_caps.BatchCreateInput(session_id=session_id, expected_pages=payload.expected_pages),
    )


@router.post(
    "/assessment-sessions/{session_id}/capture-batches/pdf",
    response_model=CaptureBatchRead,
    status_code=status.HTTP_201_CREATED,
)
async def upload_capture_pdf(
    session_id: int,
    db: deps.SessionDep,
    file: UploadFile = File(...),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    if (file.size or 0) > MAX_PDF_BYTES:
        limit = MAX_PDF_BYTES // (1024 * 1024)
        raise ApiError(413, ErrorCode.MEDIA_FILE_TOO_LARGE, f"文件过大（上限 {limit} MB）", {"limit_mb": limit})
    return await _run(
        "capture_batch.create_pdf",
        db,
        current_user,
        batch_caps.PdfBatchCreateInput(session_id=session_id, stream=file.file, name=file.filename or "scan.pdf"),
    )


@router.get("/capture-batches/{batch_id}", response_model=CaptureBatchDetail)
async def get_capture_batch(
    batch_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await _run("capture_batch.get", db, current_user, batch_caps.BatchInput(batch_id=batch_id))


@router.post(
    "/capture-batches/{batch_id}/pages",
    response_model=CapturePageRead,
    status_code=status.HTTP_201_CREATED,
)
async def upload_batch_page(
    batch_id: int,
    db: deps.SessionDep,
    client_upload_id: ClientUploadId,
    source_seq: int = Form(ge=0),
    file: UploadFile = File(...),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await _run(
        "capture_batch.add_page",
        db,
        current_user,
        batch_caps.BatchPageAddInput(
            batch_id=batch_id,
            data=await _read_photo(file),
            client_upload_id=client_upload_id,
            source_seq=source_seq,
        ),
    )


@router.post("/capture-batches/{batch_id}/finish", status_code=status.HTTP_204_NO_CONTENT)
async def finish_batch_upload(
    batch_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await _run("capture_batch.finish_upload", db, current_user, batch_caps.BatchInput(batch_id=batch_id))


@router.put("/capture-batches/{batch_id}/layout", response_model=CaptureRevisionResult)
async def update_batch_layout(
    batch_id: int,
    payload: CaptureLayoutUpdate,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    revision = await _run(
        "capture_batch.update_layout",
        db,
        current_user,
        batch_caps.LayoutInput(batch_id=batch_id, revision=payload.revision, pages=payload.pages),
    )
    return {"revision": revision}


@router.post("/capture-batches/{batch_id}/merge", response_model=CaptureRevisionResult)
async def merge_duplex(
    batch_id: int,
    payload: CaptureMergeRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    revision = await _run(
        "capture_batch.merge_duplex",
        db,
        current_user,
        batch_caps.MergeInput(batch_id=batch_id, **payload.model_dump()),
    )
    return {"revision": revision}


@router.post("/capture-batches/{batch_id}/confirm", response_model=CaptureConfirmResult)
async def confirm_batch(
    batch_id: int,
    payload: CaptureConfirmRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await _run(
        "capture_batch.confirm",
        db,
        current_user,
        batch_caps.ConfirmInput(batch_id=batch_id, **payload.model_dump()),
    )


@router.post("/capture-batches/{batch_id}/complete", status_code=status.HTTP_204_NO_CONTENT)
async def complete_batch(
    batch_id: int,
    payload: CaptureRevision,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await _run(
        "capture_batch.complete",
        db,
        current_user,
        batch_caps.RevisionInput(batch_id=batch_id, revision=payload.revision),
    )


@router.delete("/capture-batches/{batch_id}", status_code=status.HTTP_204_NO_CONTENT)
async def discard_batch(
    batch_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await _run("capture_batch.discard", db, current_user, batch_caps.BatchInput(batch_id=batch_id))


@router.get("/capture-batches/{batch_id}/naming", response_model=CaptureNamingPreview)
async def preview_naming(
    batch_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await _run("capture_batch.naming_preview", db, current_user, batch_caps.BatchInput(batch_id=batch_id))


@router.post("/capture-batches/{batch_id}/naming", status_code=status.HTTP_204_NO_CONTENT)
async def start_naming(
    batch_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await _run("capture_batch.start_naming", db, current_user, batch_caps.BatchInput(batch_id=batch_id))


@router.delete("/capture-batches/{batch_id}/naming", status_code=status.HTTP_204_NO_CONTENT)
async def stop_naming(
    batch_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await _run("capture_batch.stop_naming", db, current_user, batch_caps.BatchInput(batch_id=batch_id))


@router.get("/capture-batch-pages/{page_id}/content")
async def read_batch_page(
    page_id: int,
    db: deps.SessionDep,
    thumb: bool = False,
    current_user: models.User = Depends(deps.get_current_active_user_header_or_cookie),
) -> Response:
    page = await _run("capture_batch.read_page", db, current_user, batch_caps.BatchPageInput(page_id=page_id))
    if page.sha256 is None or not storage.object_path(page.sha256).is_file():
        raise ApiError(404, ErrorCode.MEDIA_FILE_MISSING, "Media file missing")
    data = await asyncio.to_thread(storage.read_bytes, page.sha256)
    if thumb:
        data = await answer_images.decode(answer_images.shrink, data, answer_images.THUMBNAIL_EDGE)
        return Response(data, media_type="image/jpeg", headers=_PRIVATE_IMAGE_HEADERS)
    return Response(data, media_type=page.mime, headers=_PRIVATE_IMAGE_HEADERS)


@router.post("/assessment-sessions/{session_id}/submissions/reassign", status_code=status.HTTP_204_NO_CONTENT)
async def reassign_sheet(
    session_id: int,
    payload: SheetReassignRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await _run(
        "submission.reassign_sheet",
        db,
        current_user,
        batch_caps.ReassignSheetInput(session_id=session_id, **payload.model_dump()),
    )


@router.post("/assessment-sessions/{session_id}/submissions/shift", response_model=SheetShiftResult)
async def shift_sheets(
    session_id: int,
    payload: SheetShiftRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await _run(
        "submission.shift_sheets",
        db,
        current_user,
        batch_caps.ShiftSheetsInput(session_id=session_id, **payload.model_dump()),
    )

# endregion


# region 手机端

@router.post("/capture/batches", response_model=CaptureBatchRead, status_code=status.HTTP_201_CREATED)
async def capture_create_batch(payload: CaptureBatchCreate, db: deps.SessionDep, grant: TicketDep) -> Any:
    return await _run(
        "capture_batch.create_images",
        db,
        grant.actor,
        batch_caps.BatchCreateInput(
            session_id=grant.session.id,
            expected_pages=payload.expected_pages,
            source=SubmissionSource.MOBILE,
            ticket_id=grant.ticket.id,
        ),
    )


@router.post(
    "/capture/batches/{batch_id}/pages",
    response_model=CapturePageRead,
    status_code=status.HTTP_201_CREATED,
)
async def capture_batch_page(
    batch_id: int,
    db: deps.SessionDep,
    grant: TicketDep,
    client_upload_id: ClientUploadId,
    source_seq: int = Form(ge=0),
    file: UploadFile = File(...),
) -> Any:
    return await _run(
        "capture_batch.add_page",
        db,
        grant.actor,
        batch_caps.BatchPageAddInput(
            batch_id=batch_id,
            session_id=grant.session.id,
            ticket_id=grant.ticket.id,
            data=await _read_photo(file),
            client_upload_id=client_upload_id,
            source_seq=source_seq,
        ),
    )

# endregion
