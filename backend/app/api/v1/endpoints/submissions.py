"""答卷采集 API(docs/specs/assessment-grading.md §3.3)。

- 老师端:沿用登录态,按作业所属空间判权;
- 手机端 `/capture/*`:只认收卷凭证(请求头 X-Capture-Ticket),忽略登录令牌。
"""
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Header, UploadFile, status
from fastapi.responses import FileResponse

from app import capabilities, models
from app.api import deps
from app.capabilities import submissions as submission_caps
from app.core import storage
from app.core.api_errors import ApiError, ErrorCode
from app.models.submission import SubmissionSource
from app.schemas.submission import (
    AnswerSetRequest,
    AnswerSetResult,
    CaptureSubmitted,
    CaptureTicketCreated,
    CaptureView,
    RecognitionQueued,
    RecognitionStopped,
    SubmissionCleared,
    SubmissionDetail,
    SubmissionOverview,
    SubmissionPageRead,
    SubmissionPageUpdate,
    SuggestionConfirmed,
    SuggestionConfirmRequest,
)
from app.services import media_service, submission_service
from app.services.submission_service import TicketGrant

router = APIRouter()

ClientUploadId = Annotated[str, Form(min_length=8, max_length=64)]


# region 公共辅助

async def _read_photo(file: UploadFile) -> bytes:
    limit = media_service.MAX_IMAGE_BYTES
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise ApiError(
            413,
            ErrorCode.MEDIA_FILE_TOO_LARGE,
            f"文件过大（上限 {limit // (1024 * 1024)} MB）",
            {"limit_mb": limit // (1024 * 1024)},
        )
    return data


async def get_ticket_grant(
    db: deps.SessionDep, x_capture_ticket: Annotated[str, Header()] = ""
) -> TicketGrant:
    """手机端鉴权:无效、过期、已撤销、创建者失去权限统一 401,不区分原因。"""
    grant = await submission_service.resolve_ticket(db, x_capture_ticket)
    if grant is None:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            ErrorCode.CAPTURE_TICKET_INVALID,
            "Capture ticket is invalid or expired",
        )
    return grant


TicketDep = Annotated[TicketGrant, Depends(get_ticket_grant)]

# endregion


# region 老师端

@router.post(
    "/assessment-sessions/{session_id}/capture-tickets",
    response_model=CaptureTicketCreated,
    status_code=status.HTTP_201_CREATED,
)
async def create_capture_ticket(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "submission.create_ticket",
        deps.api_context(db, current_user),
        submission_caps.SessionInput(session_id=session_id),
    )


@router.delete(
    "/assessment-sessions/{session_id}/capture-tickets", status_code=status.HTTP_204_NO_CONTENT
)
async def revoke_capture_tickets(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await capabilities.run(
        "submission.revoke_tickets",
        deps.api_context(db, current_user),
        submission_caps.SessionInput(session_id=session_id),
    )


@router.get("/assessment-sessions/{session_id}/submissions", response_model=SubmissionOverview)
async def get_submission_overview(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "submission.overview",
        deps.api_context(db, current_user),
        submission_caps.SessionInput(session_id=session_id),
    )


@router.delete("/assessment-sessions/{session_id}/submissions", response_model=SubmissionCleared)
async def clear_submissions(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    """清除本次作业的全部答卷照片;成绩保留。"""
    deleted = await capabilities.run(
        "submission.clear",
        deps.api_context(db, current_user),
        submission_caps.SessionInput(session_id=session_id),
    )
    return {"deleted": deleted}


@router.post("/assessment-sessions/{session_id}/recognition", response_model=RecognitionQueued)
async def recognize_session(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    """识别全部已收但还没识别的答卷。"""
    queued = await capabilities.run(
        "submission.recognize_session",
        deps.api_context(db, current_user),
        submission_caps.SessionInput(session_id=session_id),
    )
    return {"queued": queued}


@router.delete("/assessment-sessions/{session_id}/recognition", response_model=RecognitionStopped)
async def stop_recognition(
    session_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    """停止排队中的识别;正在识别的会完成,已有结果保留。"""
    stopped = await capabilities.run(
        "submission.stop_recognition",
        deps.api_context(db, current_user),
        submission_caps.SessionInput(session_id=session_id),
    )
    return {"stopped": stopped}


@router.post(
    "/assessment-sessions/{session_id}/suggestions/confirm", response_model=SuggestionConfirmed
)
async def confirm_suggestions(
    session_id: int,
    payload: SuggestionConfirmRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "submission.confirm_suggestions",
        deps.api_context(db, current_user),
        submission_caps.SuggestionConfirmInput(
            session_id=session_id, attempt_id=payload.attempt_id, through_id=payload.through_id
        ),
    )


@router.post("/assessment-attempts/{attempt_id}/recognition", response_model=RecognitionQueued)
async def recognize_attempt(
    attempt_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    """识别或重新识别一份答卷。"""
    queued = await capabilities.run(
        "submission.recognize_attempt",
        deps.api_context(db, current_user),
        submission_caps.AttemptInput(attempt_id=attempt_id),
    )
    return {"queued": queued}


@router.get("/assessment-attempts/{attempt_id}/submission", response_model=SubmissionDetail)
async def get_submission(
    attempt_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "submission.get",
        deps.api_context(db, current_user),
        submission_caps.AttemptInput(attempt_id=attempt_id),
    )


@router.put("/assessment-attempts/{attempt_id}/answers/{item_id}", response_model=AnswerSetResult)
async def set_answer(
    attempt_id: int,
    item_id: int,
    payload: AnswerSetRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    """更正一道题的作答;请求体带 score(包括 null)时按它写分,否则客观题按新作答自动改分。"""
    return await capabilities.run(
        "submission.set_answer",
        deps.api_context(db, current_user),
        submission_caps.AnswerSetInput(
            attempt_id=attempt_id,
            item_id=item_id,
            expected_revision=payload.expected_revision,
            answer=payload.answer,
            set_score="score" in payload.model_fields_set,
            score=payload.score,
        ),
    )


@router.post(
    "/assessment-attempts/{attempt_id}/pages",
    response_model=SubmissionPageRead,
    status_code=status.HTTP_201_CREATED,
)
async def upload_submission_page(
    attempt_id: int,
    db: deps.SessionDep,
    client_upload_id: ClientUploadId,
    file: UploadFile = File(...),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "submission.add_page",
        deps.api_context(db, current_user),
        submission_caps.PageAddInput(
            attempt_id=attempt_id,
            data=await _read_photo(file),
            client_upload_id=client_upload_id,
        ),
    )


@router.patch("/submission-pages/{page_id}", response_model=SubmissionPageRead)
async def update_submission_page(
    page_id: int,
    payload: SubmissionPageUpdate,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "submission.update_page",
        deps.api_context(db, current_user),
        submission_caps.PageUpdateInput(
            page_id=page_id,
            attempt_id=payload.attempt_id,
            position=payload.position,
            rotation=payload.rotation,
        ),
    )


@router.delete("/submission-pages/{page_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_submission_page(
    page_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> None:
    await capabilities.run(
        "submission.delete_page",
        deps.api_context(db, current_user),
        submission_caps.PageInput(page_id=page_id),
    )


@router.get("/submission-pages/{page_id}/content")
async def read_submission_page(
    page_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user_header_or_cookie),
) -> FileResponse:
    page = await capabilities.run(
        "submission.read_page",
        deps.api_context(db, current_user),
        submission_caps.PageInput(page_id=page_id),
    )
    path = storage.object_path(page.sha256)
    if not path.is_file():
        raise ApiError(404, ErrorCode.MEDIA_FILE_MISSING, "Media file missing")
    return FileResponse(
        path,
        media_type=page.mime,
        headers={
            # 学生答卷属于个人信息,且可被清除,不允许浏览器落盘缓存。
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )

# endregion


# region 手机端

@router.get("/capture/session", response_model=CaptureView)
async def get_capture_session(db: deps.SessionDep, grant: TicketDep) -> Any:
    return await submission_service.get_capture_view(db, grant=grant)


@router.post(
    "/capture/attempts/{attempt_id}/pages",
    response_model=SubmissionPageRead,
    status_code=status.HTTP_201_CREATED,
)
async def capture_page(
    attempt_id: int,
    db: deps.SessionDep,
    grant: TicketDep,
    client_upload_id: ClientUploadId,
    file: UploadFile = File(...),
) -> Any:
    return await capabilities.run(
        "submission.add_page",
        deps.api_context(db, grant.actor),
        submission_caps.PageAddInput(
            attempt_id=attempt_id,
            session_id=grant.session.id,
            data=await _read_photo(file),
            client_upload_id=client_upload_id,
            source=SubmissionSource.MOBILE,
            ticket_id=grant.ticket.id,
        ),
    )


@router.delete("/capture/pages/{page_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_captured_page(page_id: int, db: deps.SessionDep, grant: TicketDep) -> None:
    await capabilities.run(
        "submission.delete_page",
        deps.api_context(db, grant.actor),
        submission_caps.PageInput(page_id=page_id, ticket_id=grant.ticket.id),
    )


@router.post("/capture/attempts/{attempt_id}/submit", response_model=CaptureSubmitted)
async def submit_captured_attempt(attempt_id: int, db: deps.SessionDep, grant: TicketDep) -> Any:
    attempt = await capabilities.run(
        "submission.submit",
        deps.api_context(db, grant.actor),
        submission_caps.AttemptInput(attempt_id=attempt_id, session_id=grant.session.id),
    )
    return {"attempt_id": attempt.id, "submitted_at": attempt.submitted_at}

# endregion
