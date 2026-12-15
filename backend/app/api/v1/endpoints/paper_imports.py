"""整卷导入 API —— 预检与提交。

题目写入路径中的题库;“保存为组稿”通过 owner_type + owner_id 指定归属(默认当前用户)。
"""
from typing import Any, Optional, Tuple

from fastapi import APIRouter, Depends

from app import capabilities, models
from app.api import deps
from app.capabilities import paper_imports as paper_import_caps
from app.models.composition import OwnerType
from app.schemas.paper_import import (
    PaperImportCommitRequest,
    PaperImportCommitResponse,
    PaperImportPreviewRequest,
    PaperImportPreviewResponse,
)

router = APIRouter()


def _resolve_owner(
    owner_type: str, owner_id: Optional[int], current_user: models.User
) -> Tuple[OwnerType, int]:
    ot = OwnerType(owner_type)
    if ot == OwnerType.USER:
        return ot, owner_id if (owner_id is not None and current_user.is_superuser) else current_user.id
    if owner_id is None:
        return OwnerType.USER, current_user.id
    return ot, owner_id


@router.post(
    "/{subject_id}/paper-imports/preview",
    response_model=PaperImportPreviewResponse,
)
async def preview_paper_import(
    subject_id: int,
    payload: PaperImportPreviewRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _resolve_owner(payload.owner_type, payload.owner_id, current_user)
    return await capabilities.run(
        "paper_import.preview",
        deps.api_context(db, current_user, subject_id=subject_id),
        paper_import_caps.PaperImportPreviewInput(
            subject_id=subject_id,
            owner_type=owner_type,
            owner_id=owner_id,
            questions=[q.model_dump() for q in payload.questions],
            outline=[o.model_dump() for o in payload.outline],
            stimuli=[s.model_dump() for s in payload.stimuli],
            question_groups=[g.model_dump() for g in payload.question_groups],
        ),
    )


@router.post("/{subject_id}/paper-imports", response_model=PaperImportCommitResponse)
async def commit_paper_import(
    subject_id: int,
    payload: PaperImportCommitRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _resolve_owner(payload.owner_type, payload.owner_id, current_user)
    return await capabilities.run(
        "paper_import.commit",
        deps.api_context(db, current_user, subject_id=subject_id),
        paper_import_caps.PaperImportCommitInput(
            subject_id=subject_id,
            owner_type=owner_type,
            owner_id=owner_id,
            questions=[q.model_dump() for q in payload.questions],
            outline=[o.model_dump() for o in payload.outline],
            stimuli=[s.model_dump() for s in payload.stimuli],
            question_groups=[g.model_dump() for g in payload.question_groups],
            save_as_composition=payload.save_as_composition,
            title=payload.title,
            folder_id=payload.folder_id,
            renumber=payload.renumber,
            proceed_with_partial=payload.proceed_with_partial,
            status=payload.status,
            filename=payload.filename,
            source_ref=payload.source_ref,
            content_sha256=payload.content_sha256,
            idempotency_key=payload.idempotency_key,
            allow_duplicate_temp_ids=payload.allow_duplicate_temp_ids,
            import_task_id=payload.import_task_id,
        ),
    )
