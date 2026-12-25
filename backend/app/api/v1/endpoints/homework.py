"""平时作业 API:题目原件(照片 / PDF)与题库关联。"""
from pathlib import Path
from typing import Any, List

from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.responses import FileResponse

from app import capabilities, models
from app.api import deps
from app.capabilities import homework as homework_caps
from app.core import storage
from app.core.api_errors import ApiError, ErrorCode
from app.schemas.homework import HomeworkAttachmentRead, QuestionLinkRequest, QuestionLinkResult

router = APIRouter()

MAX_FILE_BYTES = 20 * 1024 * 1024


@router.get("/assessment-sessions/{session_id}/attachments", response_model=List[HomeworkAttachmentRead])
async def list_attachments(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "homework.list_attachments",
        deps.api_context(db, current_user),
        homework_caps.HomeworkInput(session_id=session_id),
    )


@router.post(
    "/assessment-sessions/{session_id}/attachments",
    response_model=List[HomeworkAttachmentRead],
    status_code=status.HTTP_201_CREATED,
)
async def add_attachment(
    session_id: int,
    db: deps.SessionDep,
    file: UploadFile = File(...),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    data = await file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        limit_mb = MAX_FILE_BYTES // (1024 * 1024)
        raise ApiError(
            413, ErrorCode.MEDIA_FILE_TOO_LARGE, f"文件过大（上限 {limit_mb} MB）", {"limit_mb": limit_mb}
        )
    return await capabilities.run(
        "homework.add_attachment",
        deps.api_context(db, current_user),
        homework_caps.AttachmentAddInput(
            session_id=session_id, filename=Path(file.filename or "").name or "page", data=data
        ),
    )


@router.get("/assessment-sessions/{session_id}/attachments/{attachment_id}/content")
async def read_attachment(
    session_id: int,
    attachment_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user_header_or_cookie),
) -> FileResponse:
    row = await capabilities.run(
        "homework.read_attachment",
        deps.api_context(db, current_user),
        homework_caps.AttachmentInput(session_id=session_id, attachment_id=attachment_id),
    )
    path = storage.object_path(row.sha256)
    if not path.is_file():
        raise ApiError(404, ErrorCode.MEDIA_FILE_MISSING, "Media file missing")
    return FileResponse(
        path,
        media_type=row.mime,
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


@router.delete(
    "/assessment-sessions/{session_id}/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_attachment(
    session_id: int,
    attachment_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await capabilities.run(
        "homework.delete_attachment",
        deps.api_context(db, current_user),
        homework_caps.AttachmentInput(session_id=session_id, attachment_id=attachment_id),
    )


@router.put(
    "/assessment-sessions/{session_id}/items/{item_id}/question", response_model=QuestionLinkResult
)
async def link_question(
    session_id: int,
    item_id: int,
    payload: QuestionLinkRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    count = await capabilities.run(
        "homework.link_question",
        deps.api_context(db, current_user),
        homework_caps.QuestionLinkInput(
            session_id=session_id,
            item_id=item_id,
            question_id=payload.question_id,
            record_mistakes=payload.record_mistakes,
        ),
    )
    return {"mistake_student_count": count}
