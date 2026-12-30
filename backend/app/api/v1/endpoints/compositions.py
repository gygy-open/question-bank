"""组稿 (Composition) 与文件夹 (Folder) 顶层 REST API。

路由:
- /api/v1/folders          (owner=me|team:{id})
- /api/v1/compositions     (owner=me|team:{id}|shared-with-me)
- /api/v1/compositions/{id}/nodes | versions | events | transfer | grants | ...

所有读出口均走 composition_authz 统一判权与读时脱敏;导出遇到不可读依赖直接 422。
"""
import copy
import os
from typing import Any, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app import capabilities, models
from app.api import deps
from app.capabilities import compositions as comp_caps
from app.core.api_errors import ApiError, ErrorCode
from app.crud import crud_composition
from app.models.composition import Composition, Folder, OwnerType
from app.schemas.composition import (
    CompositionCreateRequest,
    CompositionDetail,
    CompositionDuplicateRequest,
    CompositionEventPage,
    CompositionEventRead,
    CompositionExportRequest,
    CompositionGrantRead,
    CompositionGrantUpsertRequest,
    CompositionMetaUpdateRequest,
    CompositionNodeRead,
    CompositionNodesReplaceRequest,
    CompositionNodesReplaceResponse,
    CompositionQuestionGroupNodesSyncRequest,
    CompositionQuestionGroupNodesSyncResponse,
    CompositionQuestionNodeEditRequest,
    CompositionQuestionNodesSyncRequest,
    CompositionQuestionNodesSyncResponse,
    CompositionQuestionUpdatesAcknowledgeRequest,
    CompositionRead,
    CompositionTransferRequest,
    CompositionVersionCreateRequest,
    CompositionVersionRead,
    CompositionVersionSummary,
    FolderCreateRequest,
    FolderRead,
    FolderUpdateRequest,
    QuestionGroupRevisionStatus,
    QuestionRevisionStatus,
)
from app.schemas.export import OutputFormat
from app.services import composition_authz, composition_service, media_service
from app.services.composition_authz import CompositionRole
from app.services.exporting.composition_assemble import CompositionAssembler, CompositionExportError
from app.services.exporting.composition_registry import composition_renderer_for
from app.services.exporting.images import ImageResolver

router = APIRouter()
folders_router = APIRouter()


def _parse_owner_param(
    owner: str, current_user: models.User
) -> Tuple[str, Optional[int]]:
    """解析 owner 查询参数: 'me' | 'team:{id}' | 'shared-with-me'。"""
    raw = (owner or "me").strip()
    if raw == "me":
        return OwnerType.USER.value, current_user.id
    if raw == "shared-with-me":
        return "shared-with-me", None
    if raw.startswith("team:"):
        try:
            tid = int(raw.split(":", 1)[1])
        except ValueError as exc:
            raise ApiError(400, ErrorCode.VALIDATION_FAILED, "Invalid team owner parameter") from exc
        return OwnerType.TEAM.value, tid
    raise ApiError(400, ErrorCode.VALIDATION_FAILED, "owner must be 'me', 'team:{id}', or 'shared-with-me'")


async def _load_readable_comp(
    db,
    *,
    composition_id: int,
    current_user: models.User,
    include_deleted: bool = False,
    with_nodes: bool = False,
) -> Tuple[Composition, CompositionRole]:
    comp = await crud_composition.composition.get_by_id(
        db,
        composition_id=composition_id,
        include_deleted=include_deleted,
        with_nodes=with_nodes,
    )
    if comp is None:
        raise ApiError(404, ErrorCode.COMPOSITION_NOT_FOUND, "Composition not found")
    role = await composition_authz.composition_role(db, current_user, comp)
    if role is None:
        raise ApiError(404, ErrorCode.COMPOSITION_NOT_FOUND, "Composition not found")
    return comp, role


def _comp_read_with_role(comp: Composition, role: Optional[CompositionRole]) -> CompositionRead:
    return CompositionRead.model_validate(comp).model_copy(
        update={"my_role": role.value if role else None}
    )


# --------------------------------------------------------------------------- #
# Folders (/api/v1/folders)
# --------------------------------------------------------------------------- #
@folders_router.get("", response_model=List[FolderRead])
async def list_folders(
    db: deps.SessionDep,
    owner: str = Query("me", description="me | team:{id}"),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _parse_owner_param(owner, current_user)
    if owner_type == "shared-with-me" or owner_id is None:
        return []
    if owner_type == OwnerType.TEAM.value and not current_user.is_superuser:
        roles = await composition_authz.user_team_roles(db, current_user)
        if owner_id not in roles:
            raise ApiError(404, ErrorCode.TEAM_NOT_FOUND, "Team not found")
    return await crud_composition.folder.list_scoped(
        db, owner_type=owner_type, owner_id=owner_id
    )


@folders_router.post("", response_model=FolderRead, status_code=status.HTTP_201_CREATED)
async def create_folder(
    payload: FolderCreateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_id = (
        payload.owner_id
        if payload.owner_id is not None
        else (current_user.id if payload.owner_type == OwnerType.USER else None)
    )
    return await capabilities.run(
        "composition.create_folder",
        deps.api_context(db, current_user),
        comp_caps.FolderCreateInput(
            owner_type=payload.owner_type,
            owner_id=owner_id,
            name=payload.name,
            parent_id=payload.parent_id,
        ),
    )


@folders_router.patch("/{folder_id}", response_model=FolderRead)
async def update_folder(
    folder_id: int,
    payload: FolderUpdateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    kwargs: dict[str, Any] = {"folder_id": folder_id}
    if "name" in payload.model_fields_set:
        kwargs["name"] = payload.name
    if "parent_id" in payload.model_fields_set:
        kwargs["parent_id"] = payload.parent_id
    return await capabilities.run(
        "composition.update_folder",
        deps.api_context(db, current_user),
        comp_caps.FolderUpdateInput(**kwargs),
    )


@folders_router.delete("/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_folder(
    folder_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Response:
    await capabilities.run(
        "composition.delete_folder",
        deps.api_context(db, current_user),
        comp_caps.FolderRefInput(folder_id=folder_id),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- #
# Compositions (/api/v1/compositions)
# --------------------------------------------------------------------------- #
@router.get("", response_model=List[CompositionRead])
async def list_compositions(
    db: deps.SessionDep,
    owner: str = Query("me", description="me | team:{id} | shared-with-me"),
    folder_id: Optional[int] = None,
    root_only: bool = False,
    only_deleted: bool = False,
    default_subject_id: Optional[int] = None,
    q: Optional[str] = None,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_type, owner_id = _parse_owner_param(owner, current_user)

    if owner_type == "shared-with-me":
        t_roles = await composition_authz.user_team_roles(db, current_user)
        comps = await crud_composition.composition.list_shared_with_user(
            db,
            user_id=current_user.id,
            team_ids=t_roles.keys(),
            default_subject_id=default_subject_id,
            keyword=q,
        )
        out: List[CompositionRead] = []
        for comp in comps:
            role = await composition_authz.composition_role(db, current_user, comp)
            out.append(_comp_read_with_role(comp, role))
        return out

    assert owner_id is not None
    if owner_type == OwnerType.TEAM.value and not current_user.is_superuser:
        t_roles = await composition_authz.user_team_roles(db, current_user)
        if owner_id not in t_roles:
            raise ApiError(404, ErrorCode.TEAM_NOT_FOUND, "Team not found")

    comps = await crud_composition.composition.list_scoped(
        db,
        owner_type=owner_type,
        owner_id=owner_id,
        default_subject_id=default_subject_id,
        folder_id=folder_id,
        root_only=root_only,
        only_deleted=only_deleted,
        keyword=q,
    )
    out = []
    for comp in comps:
        role = await composition_authz.composition_role(db, current_user, comp)
        out.append(_comp_read_with_role(comp, role))
    return out


@router.post("", response_model=CompositionRead, status_code=status.HTTP_201_CREATED)
async def create_composition(
    payload: CompositionCreateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    owner_id = (
        payload.owner_id
        if payload.owner_id is not None
        else (current_user.id if payload.owner_type == OwnerType.USER else None)
    )
    comp = await capabilities.run(
        "composition.create",
        deps.api_context(db, current_user),
        comp_caps.CompositionCreateInput(
            owner_type=payload.owner_type,
            owner_id=owner_id,
            default_subject_id=payload.default_subject_id,
            title=payload.title,
            description=payload.description,
            folder_id=payload.folder_id,
        ),
    )
    role = await composition_authz.composition_role(db, current_user, comp)
    return _comp_read_with_role(comp, role)


@router.get("/{composition_id}", response_model=CompositionDetail)
async def get_composition(
    composition_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    comp, role = await _load_readable_comp(
        db, composition_id=composition_id, current_user=current_user, with_nodes=True
    )
    node_dicts = [CompositionNodeRead.model_validate(n).model_dump() for n in comp.nodes]
    restricted_ids, restricted_meta = await composition_authz.restricted_node_ids_for_viewer(
        db, current_user, comp.id
    )
    redacted_nodes = composition_authz.apply_redaction_to_node_dicts(
        node_dicts, restricted_ids, restricted_meta
    )
    base = _comp_read_with_role(comp, role).model_dump()
    base["nodes"] = redacted_nodes
    return CompositionDetail(**base)


@router.patch("/{composition_id}", response_model=CompositionRead)
async def update_composition(
    composition_id: int,
    payload: CompositionMetaUpdateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    kwargs: dict[str, Any] = {
        "composition_id": composition_id,
        "expected_revision": payload.expected_revision,
    }
    for field in (
        "title",
        "description",
        "status",
        "default_subject_id",
        "folder_id",
        "numbering_enabled",
        "scoring_enabled",
        "question_display",
    ):
        if field in payload.model_fields_set:
            kwargs[field] = getattr(payload, field)
    comp = await capabilities.run(
        "composition.update",
        deps.api_context(db, current_user),
        comp_caps.CompositionUpdateInput(**kwargs),
    )
    role = await composition_authz.composition_role(db, current_user, comp)
    return _comp_read_with_role(comp, role)


@router.put("/{composition_id}/nodes", response_model=CompositionNodesReplaceResponse)
async def replace_composition_nodes(
    composition_id: int,
    payload: CompositionNodesReplaceRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "composition.replace_nodes",
        deps.api_context(db, current_user),
        comp_caps.CompositionReplaceNodesInput(
            composition_id=composition_id,
            expected_revision=payload.expected_revision,
            batch_id=payload.batch_id,
            nodes=payload.nodes,
        ),
    )


@router.get("/{composition_id}/question-revisions", response_model=List[QuestionRevisionStatus])
async def get_question_revisions(
    composition_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    comp, _ = await _load_readable_comp(
        db, composition_id=composition_id, current_user=current_user
    )
    return await composition_service.question_revision_status(
        db, comp=comp, actor=current_user
    )


@router.get(
    "/{composition_id}/question-group-revisions",
    response_model=List[QuestionGroupRevisionStatus],
)
async def get_question_group_revisions(
    composition_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    comp, _ = await _load_readable_comp(
        db, composition_id=composition_id, current_user=current_user
    )
    return await composition_service.question_group_revision_status(
        db, comp=comp, actor=current_user
    )


@router.post(
    "/{composition_id}/sync-question-nodes",
    response_model=CompositionQuestionNodesSyncResponse,
)
async def sync_question_nodes(
    composition_id: int,
    payload: CompositionQuestionNodesSyncRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "composition.sync_question_nodes",
        deps.api_context(db, current_user),
        comp_caps.CompositionSyncNodesInput(
            composition_id=composition_id,
            expected_revision=payload.expected_revision,
            node_ids=payload.node_ids,
        ),
    )


@router.post(
    "/{composition_id}/sync-question-group-nodes",
    response_model=CompositionQuestionGroupNodesSyncResponse,
)
async def sync_question_group_nodes(
    composition_id: int,
    payload: CompositionQuestionGroupNodesSyncRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "composition.sync_question_group_nodes",
        deps.api_context(db, current_user),
        comp_caps.CompositionSyncQuestionGroupNodesInput(
            composition_id=composition_id,
            expected_revision=payload.expected_revision,
            node_ids=payload.node_ids,
            local_edits=payload.local_edits,
        ),
    )


@router.post(
    "/{composition_id}/edit-question-node",
    response_model=CompositionNodesReplaceResponse,
)
async def edit_question_node(
    composition_id: int,
    payload: CompositionQuestionNodeEditRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "composition.edit_question_node",
        deps.api_context(db, current_user),
        comp_caps.CompositionEditQuestionNodeInput(
            composition_id=composition_id,
            expected_revision=payload.expected_revision,
            node_id=payload.node_id,
            content=payload.content,
        ),
    )


@router.post(
    "/{composition_id}/acknowledge-question-updates",
    response_model=CompositionNodesReplaceResponse,
)
async def acknowledge_question_updates(
    composition_id: int,
    payload: CompositionQuestionUpdatesAcknowledgeRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "composition.acknowledge_question_updates",
        deps.api_context(db, current_user),
        comp_caps.CompositionAcknowledgeQuestionUpdatesInput(
            composition_id=composition_id,
            expected_revision=payload.expected_revision,
            node_ids=payload.node_ids,
        ),
    )


@router.delete("/{composition_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_composition(
    composition_id: int,
    db: deps.SessionDep,
    expected_revision: int = Query(...),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Response:
    await capabilities.run(
        "composition.delete",
        deps.api_context(db, current_user),
        comp_caps.CompositionRevisionInput(
            composition_id=composition_id, expected_revision=expected_revision
        ),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{composition_id}/restore", response_model=CompositionRead)
async def restore_composition(
    composition_id: int,
    db: deps.SessionDep,
    expected_revision: int = Query(...),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    comp = await capabilities.run(
        "composition.restore",
        deps.api_context(db, current_user),
        comp_caps.CompositionRevisionInput(
            composition_id=composition_id, expected_revision=expected_revision
        ),
    )
    role = await composition_authz.composition_role(db, current_user, comp)
    return _comp_read_with_role(comp, role)


@router.post(
    "/{composition_id}/duplicate",
    response_model=CompositionRead,
    status_code=status.HTTP_201_CREATED,
)
async def duplicate_composition(
    composition_id: int,
    db: deps.SessionDep,
    payload: Optional[CompositionDuplicateRequest] = None,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    kwargs: dict[str, Any] = {"composition_id": composition_id}
    if payload is not None:
        if payload.target_owner_type is not None:
            kwargs["target_owner_type"] = payload.target_owner_type
            kwargs["target_owner_id"] = (
                payload.target_owner_id
                if payload.target_owner_id is not None
                else (current_user.id if payload.target_owner_type == OwnerType.USER else None)
            )
        if "target_folder_id" in payload.model_fields_set:
            kwargs["target_folder_id"] = payload.target_folder_id
        if payload.title is not None:
            kwargs["title"] = payload.title
        kwargs["publish_private"] = payload.publish_private
        kwargs["skip_restricted"] = payload.skip_restricted
    comp = await capabilities.run(
        "composition.duplicate",
        deps.api_context(db, current_user),
        comp_caps.CompositionDuplicateInput(**kwargs),
    )
    role = await composition_authz.composition_role(db, current_user, comp)
    return _comp_read_with_role(comp, role)


@router.post("/{composition_id}/transfer", response_model=CompositionRead)
async def transfer_composition(
    composition_id: int,
    payload: CompositionTransferRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    comp = await capabilities.run(
        "composition.transfer",
        deps.api_context(db, current_user),
        comp_caps.CompositionTransferInput(
            composition_id=composition_id,
            expected_revision=payload.expected_revision,
            owner_type=payload.owner_type,
            owner_id=payload.owner_id,
            target_folder_id=payload.target_folder_id,
            publish_private=payload.publish_private,
        ),
    )
    role = await composition_authz.composition_role(db, current_user, comp)
    return _comp_read_with_role(comp, role)


# --------------------------------------------------------------------------- #
# Collaborator Grants (/api/v1/compositions/{id}/grants)
# --------------------------------------------------------------------------- #
@router.get("/{composition_id}/grants", response_model=List[CompositionGrantRead])
async def list_composition_grants(
    composition_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    comp, _ = await _load_readable_comp(
        db, composition_id=composition_id, current_user=current_user
    )
    return await composition_service.list_grants(db, comp=comp)


@router.put("/{composition_id}/grants", response_model=CompositionGrantRead)
async def upsert_composition_grant(
    composition_id: int,
    payload: CompositionGrantUpsertRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    comp, role = await _load_readable_comp(
        db, composition_id=composition_id, current_user=current_user
    )
    if role != CompositionRole.OWNER:
        raise ApiError(403, ErrorCode.AUTH_FORBIDDEN, "Only composition owner can manage grants")
    return await composition_service.upsert_grant(
        db,
        comp=comp,
        actor=current_user,
        principal_type=payload.principal_type.value,
        principal_id=payload.principal_id,
        role=payload.role.value,
    )


@router.delete(
    "/{composition_id}/grants/{grant_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_composition_grant(
    composition_id: int,
    grant_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Response:
    comp, role = await _load_readable_comp(
        db, composition_id=composition_id, current_user=current_user
    )
    if role != CompositionRole.OWNER:
        raise ApiError(403, ErrorCode.AUTH_FORBIDDEN, "Only composition owner can manage grants")
    await composition_service.delete_grant(
        db, comp=comp, grant_id=grant_id, actor=current_user
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- #
# Versions & Export
# --------------------------------------------------------------------------- #
@router.post(
    "/{composition_id}/versions",
    response_model=CompositionVersionRead,
    status_code=status.HTTP_201_CREATED,
)
async def finalize_composition_version(
    composition_id: int,
    payload: CompositionVersionCreateRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    return await capabilities.run(
        "composition.finalize_version",
        deps.api_context(db, current_user),
        comp_caps.CompositionFinalizeInput(
            composition_id=composition_id,
            expected_revision=payload.expected_revision,
            label=payload.label,
        ),
    )


@router.get("/{composition_id}/versions", response_model=List[CompositionVersionSummary])
async def list_composition_versions(
    composition_id: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    await _load_readable_comp(
        db, composition_id=composition_id, current_user=current_user, include_deleted=True
    )
    return await crud_composition.composition.list_versions(
        db, composition_id=composition_id
    )


@router.get(
    "/{composition_id}/versions/{version_no}", response_model=CompositionVersionRead
)
async def get_composition_version(
    composition_id: int,
    version_no: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    await _load_readable_comp(
        db, composition_id=composition_id, current_user=current_user, include_deleted=True
    )
    version = await crud_composition.composition.get_version(
        db, composition_id=composition_id, version_no=version_no
    )
    if version is None:
        raise ApiError(404, ErrorCode.COMPOSITION_VERSION_NOT_FOUND, "Version not found")

    # 对版本快照执行读时脱敏
    if not current_user.is_superuser:
        user_sids = await composition_authz.viewer_accessible_subjects(db, current_user)
        from sqlalchemy import select
        from app.models.composition import CompositionSource

        vsources = (
            await db.execute(
                select(CompositionSource).where(
                    CompositionSource.composition_id == composition_id,
                    CompositionSource.holder_type == "version",
                    CompositionSource.holder_id == str(version.id),
                )
            )
        ).scalars().all()
        blocked_qids = {
            s.source_id for s in vsources
            if s.source_type == "question"
            and not composition_authz.is_fact_readable_by_user(
                current_user.id, False, user_sids,
                subject_id=s.subject_id,
                is_restricted=bool(s.is_restricted),
                restricted_to_user_id=s.restricted_to_user_id,
            )
        }
        blocked_sids = {
            s.source_id for s in vsources
            if s.source_type == "stimulus"
            and not composition_authz.is_fact_readable_by_user(
                current_user.id, False, user_sids,
                subject_id=s.subject_id,
                is_restricted=bool(s.is_restricted),
                restricted_to_user_id=s.restricted_to_user_id,
            )
        }
        if blocked_qids or blocked_sids:
            snap = copy.deepcopy(version.snapshot)
            nodes = snap.get("nodes") or []
            blocked_group_ids = {
                n.get("id") for n in nodes
                if n.get("node_type") == "question_group" and n.get("stimulus_id") in blocked_sids
            }
            for n in nodes:
                if (
                    n.get("question_id") in blocked_qids
                    or n.get("stimulus_id") in blocked_sids
                    or n.get("parent_id") in blocked_group_ids
                ):
                    n["restricted"] = True
                    n["content"] = None
                    n["question"] = None
                    n["question_id"] = None
                    n["stimulus_id"] = None
            return CompositionVersionRead.model_validate(version).model_copy(
                update={"snapshot": snap}
            )
    return version


@router.delete(
    "/{composition_id}/versions/{version_no}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_composition_version(
    composition_id: int,
    version_no: int,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Response:
    await capabilities.run(
        "composition.delete_version",
        deps.api_context(db, current_user),
        comp_caps.CompositionDeleteVersionInput(
            composition_id=composition_id, version_no=version_no
        ),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{composition_id}/versions/{version_no}/export")
async def export_composition_version(
    composition_id: int,
    version_no: int,
    payload: CompositionExportRequest,
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    await _load_readable_comp(
        db, composition_id=composition_id, current_user=current_user, include_deleted=True
    )
    version = await crud_composition.composition.get_version(
        db, composition_id=composition_id, version_no=version_no
    )
    if version is None:
        raise ApiError(404, ErrorCode.COMPOSITION_VERSION_NOT_FOUND, "Version not found")

    # 导出不脱敏，存在不可读依赖直接 422 composition.export_restricted
    await composition_authz.ensure_export_allowed(
        db, current_user, composition_id, version_id=version.id
    )

    try:
        export_doc = CompositionAssembler().assemble(version.snapshot)
    except CompositionExportError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "detail": exc.detail,
                "node_id": exc.node_id,
                "node_type": exc.node_type,
                "version_no": version_no,
            },
        ) from exc

    if payload.title:
        export_doc.title = payload.title
    export_doc.student_fields = payload.student_fields

    images = ImageResolver(
        await media_service.load_content_images(
            db, media_service.collect_asset_ids(version.snapshot), subject_id=None
        ),
        legacy=await media_service.resolve_legacy_images(
            db, media_service.collect_legacy_paths(version.snapshot)
        ),
    )
    file_path = composition_renderer_for(payload.format, images).render(export_doc)
    suffix = "-latex.zip" if payload.format == OutputFormat.LATEX else f".{payload.format.value}"
    filename = f"{export_doc.title}-v{version_no}{suffix}"

    def cleanup() -> None:
        if os.path.exists(file_path):
            os.remove(file_path)

    return FileResponse(path=file_path, filename=filename, background=BackgroundTask(cleanup))


# --------------------------------------------------------------------------- #
# Composition Events (时间线)
# --------------------------------------------------------------------------- #
@router.get("/{composition_id}/events", response_model=CompositionEventPage)
async def list_composition_events(
    composition_id: int,
    db: deps.SessionDep,
    before_id: Optional[int] = None,
    limit: int = Query(30, ge=1, le=100),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    await _load_readable_comp(
        db, composition_id=composition_id, current_user=current_user, include_deleted=True
    )
    events, has_more = await crud_composition.composition.list_events(
        db, composition_id=composition_id, before_id=before_id, limit=limit
    )
    return CompositionEventPage(
        items=[CompositionEventRead.model_validate(e) for e in events],
        has_more=has_more,
    )
