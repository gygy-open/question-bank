"""组稿 (Composition) 写路径能力 —— 资源级多态归属鉴权(user / team)。

权限规则:
- load 先于 authorize;无角色一律返回 404(防资源存在性枚举)。
- 编辑节点/同步/定稿/元数据更新/复制需至少 EDITOR;
- 删除与恢复:个人归属需 OWNER,团队归属 EDITOR 即可;
- 转移归属、删除定稿版本、管理协作者需 OWNER。
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from app.core.api_errors import ErrorCode
from app.crud import crud_composition
from app.models.composition import (
    Composition,
    CompositionStatus,
    Folder,
    OwnerType,
)
from app.schemas.composition import (
    CompositionNodeInput,
    CompositionNodeRead,
    CompositionNodesReplaceResponse,
)
from app.services import composition_authz, composition_service
from app.services.composition_authz import CompositionRole

from .base import Authz, Capability, Scope
from .context import ExecutionContext
from .errors import Forbidden, NotFound
from .registry import register


_ROLE_RANK = {
    CompositionRole.VIEWER: 1,
    CompositionRole.EDITOR: 2,
    CompositionRole.OWNER: 3,
}


async def _load_comp(
    ctx: ExecutionContext, composition_id: int, *, include_deleted: bool = False
) -> Composition:
    comp = await crud_composition.composition.get_by_id(
        ctx.db, composition_id=composition_id, include_deleted=include_deleted
    )
    if comp is None:
        raise NotFound("Composition not found", ErrorCode.COMPOSITION_NOT_FOUND)
    return comp


async def _require_comp_role(
    ctx: ExecutionContext, comp: Composition, minimum: CompositionRole
) -> None:
    role = await composition_authz.composition_role(ctx.db, ctx.actor, comp)
    if role is None:
        raise NotFound("Composition not found", ErrorCode.COMPOSITION_NOT_FOUND)
    if _ROLE_RANK[role] < _ROLE_RANK[minimum]:
        raise Forbidden("Not enough permissions for this composition", ErrorCode.AUTH_FORBIDDEN)


async def _load_folder(ctx: ExecutionContext, folder_id: int) -> Folder:
    folder = await crud_composition.folder.get_by_id(ctx.db, folder_id=folder_id)
    if folder is None:
        raise NotFound("Folder not found", ErrorCode.COMPOSITION_FOLDER_NOT_FOUND)
    return folder


async def _require_folder_write(ctx: ExecutionContext, folder: Folder) -> None:
    await composition_authz.require_target_owner_write(
        ctx.db, ctx.actor, folder.owner_type, folder.owner_id
    )


# --------------------------------------------------------------------------- #
# Inputs
# --------------------------------------------------------------------------- #
class FolderCreateInput(BaseModel):
    owner_type: OwnerType = OwnerType.USER
    owner_id: Optional[int] = None
    name: str
    parent_id: Optional[int] = None


class FolderRefInput(BaseModel):
    folder_id: int


class FolderUpdateInput(FolderRefInput):
    name: Optional[str] = None
    parent_id: Optional[int] = None


class CompositionRefInput(BaseModel):
    composition_id: int


class CompositionRevisionInput(CompositionRefInput):
    expected_revision: int


class CompositionCreateInput(BaseModel):
    owner_type: OwnerType = OwnerType.USER
    owner_id: Optional[int] = None
    default_subject_id: Optional[int] = None
    title: str
    description: Optional[str] = None
    folder_id: Optional[int] = None


class CompositionUpdateInput(CompositionRevisionInput):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[CompositionStatus] = None
    default_subject_id: Optional[int] = None
    folder_id: Optional[int] = None
    numbering_enabled: Optional[bool] = None
    scoring_enabled: Optional[bool] = None
    question_display: Optional[Dict[str, bool]] = None


class CompositionReplaceNodesInput(CompositionRevisionInput):
    batch_id: Optional[str] = None
    nodes: List[CompositionNodeInput] = Field(default_factory=list)


class CompositionSyncNodesInput(CompositionRevisionInput):
    node_ids: List[str] = Field(default_factory=list)


class CompositionSyncQuestionGroupNodesInput(CompositionRevisionInput):
    node_ids: List[str] = Field(default_factory=list)
    local_edits: Literal["keep", "overwrite"] = "keep"


class CompositionEditQuestionNodeInput(CompositionRevisionInput):
    node_id: str
    content: Dict[str, Any]


class CompositionAcknowledgeQuestionUpdatesInput(CompositionRevisionInput):
    node_ids: List[str] = Field(default_factory=list)


class CompositionFinalizeInput(CompositionRevisionInput):
    label: Optional[str] = None


class CompositionDeleteVersionInput(CompositionRefInput):
    version_no: int


class CompositionDuplicateInput(CompositionRefInput):
    target_owner_type: Optional[OwnerType] = None
    target_owner_id: Optional[int] = None
    target_folder_id: Optional[int] = None
    title: Optional[str] = None
    publish_private: bool = False
    skip_restricted: bool = False


class CompositionTransferInput(CompositionRevisionInput):
    owner_type: OwnerType
    owner_id: int
    target_folder_id: Optional[int] = None
    publish_private: bool = False


# --------------------------------------------------------------------------- #
# Folder Capabilities
# --------------------------------------------------------------------------- #
@register
class CreateFolder(Capability[FolderCreateInput, Folder]):
    name = "composition.create_folder"
    description = "Create a composition folder owned by a user or team."
    input_model = FolderCreateInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def authorize(self, ctx: ExecutionContext, inp: FolderCreateInput, target: Any) -> None:
        oid = inp.owner_id if inp.owner_id is not None else ctx.actor.id
        await composition_authz.require_target_owner_write(ctx.db, ctx.actor, inp.owner_type.value, oid)

    async def execute(self, ctx: ExecutionContext, inp: FolderCreateInput, target: Any) -> Folder:
        oid = inp.owner_id if inp.owner_id is not None else ctx.actor.id
        return await composition_service.create_folder(
            ctx.db,
            owner_type=inp.owner_type.value,
            owner_id=oid,
            actor=ctx.actor,
            name=inp.name,
            parent_id=inp.parent_id,
        )


@register
class UpdateFolder(Capability[FolderUpdateInput, Folder]):
    name = "composition.update_folder"
    description = "Rename a composition folder or move it under another parent folder."
    input_model = FolderUpdateInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: FolderUpdateInput) -> Folder:
        return await _load_folder(ctx, inp.folder_id)

    async def authorize(self, ctx: ExecutionContext, inp: FolderUpdateInput, target: Folder) -> None:
        await _require_folder_write(ctx, target)

    async def execute(self, ctx: ExecutionContext, inp: FolderUpdateInput, target: Folder) -> Folder:
        return await composition_service.update_folder(
            ctx.db,
            folder=target,
            actor=ctx.actor,
            name=inp.name,
            parent_id=inp.parent_id,
            parent_id_provided="parent_id" in inp.model_fields_set,
        )


@register
class DeleteFolder(Capability[FolderRefInput, None]):
    name = "composition.delete_folder"
    description = "Soft-delete an empty composition folder."
    input_model = FolderRefInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: FolderRefInput) -> Folder:
        return await _load_folder(ctx, inp.folder_id)

    async def authorize(self, ctx: ExecutionContext, inp: FolderRefInput, target: Folder) -> None:
        await _require_folder_write(ctx, target)

    async def execute(self, ctx: ExecutionContext, inp: FolderRefInput, target: Folder) -> None:
        await composition_service.delete_folder(ctx.db, folder=target, actor=ctx.actor)


# --------------------------------------------------------------------------- #
# Composition Capabilities
# --------------------------------------------------------------------------- #
@register
class CreateComposition(Capability[CompositionCreateInput, Composition]):
    name = "composition.create"
    description = "Create an empty composition owned by a user or team (optionally with a default question bank)."
    input_model = CompositionCreateInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def authorize(self, ctx: ExecutionContext, inp: CompositionCreateInput, target: Any) -> None:
        oid = inp.owner_id if inp.owner_id is not None else ctx.actor.id
        await composition_authz.require_target_owner_write(ctx.db, ctx.actor, inp.owner_type.value, oid)

    async def execute(self, ctx: ExecutionContext, inp: CompositionCreateInput, target: Any) -> Composition:
        oid = inp.owner_id if inp.owner_id is not None else ctx.actor.id
        return await composition_service.create_composition(
            ctx.db,
            owner_type=inp.owner_type.value,
            owner_id=oid,
            default_subject_id=inp.default_subject_id,
            actor=ctx.actor,
            title=inp.title,
            description=inp.description,
            folder_id=inp.folder_id,
        )


@register
class UpdateComposition(Capability[CompositionUpdateInput, Composition]):
    name = "composition.update"
    description = "Update composition metadata, display settings, default question bank, or folder."
    input_model = CompositionUpdateInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: CompositionUpdateInput) -> Composition:
        return await _load_comp(ctx, inp.composition_id)

    async def authorize(self, ctx: ExecutionContext, inp: CompositionUpdateInput, target: Composition) -> None:
        await _require_comp_role(ctx, target, CompositionRole.EDITOR)

    async def execute(self, ctx: ExecutionContext, inp: CompositionUpdateInput, target: Composition) -> Composition:
        return await composition_service.update_composition(
            ctx.db,
            comp=target,
            actor=ctx.actor,
            expected_revision=inp.expected_revision,
            title=inp.title,
            description=inp.description,
            status_value=inp.status.value if inp.status is not None else None,
            default_subject_id=inp.default_subject_id,
            default_subject_id_provided="default_subject_id" in inp.model_fields_set,
            folder_id=inp.folder_id,
            folder_id_provided="folder_id" in inp.model_fields_set,
            numbering_enabled=inp.numbering_enabled,
            scoring_enabled=inp.scoring_enabled,
            question_display=inp.question_display,
        )


@register
class ReplaceCompositionNodes(Capability[CompositionReplaceNodesInput, CompositionNodesReplaceResponse]):
    name = "composition.replace_nodes"
    description = "Replace the full AST of a composition (supports cross-question-bank questions under invariant I)."
    input_model = CompositionReplaceNodesInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: CompositionReplaceNodesInput) -> Composition:
        return await _load_comp(ctx, inp.composition_id)

    async def authorize(self, ctx: ExecutionContext, inp: CompositionReplaceNodesInput, target: Composition) -> None:
        await _require_comp_role(ctx, target, CompositionRole.EDITOR)

    async def execute(
        self, ctx: ExecutionContext, inp: CompositionReplaceNodesInput, target: Composition
    ) -> CompositionNodesReplaceResponse:
        rev, nodes = await composition_service.replace_nodes(
            ctx.db,
            comp=target,
            actor=ctx.actor,
            expected_revision=inp.expected_revision,
            batch_id=inp.batch_id,
            items=inp.nodes,
        )
        return CompositionNodesReplaceResponse(
            revision=rev,
            nodes=[CompositionNodeRead.model_validate(n) for n in nodes],
        )


@register
class SyncCompositionQuestionNodes(
    Capability[CompositionSyncNodesInput, CompositionNodesReplaceResponse]
):
    name = "composition.sync_question_nodes"
    description = "Refresh frozen question node snapshots from the live question bank."
    input_model = CompositionSyncNodesInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: CompositionSyncNodesInput) -> Composition:
        return await _load_comp(ctx, inp.composition_id)

    async def authorize(self, ctx: ExecutionContext, inp: CompositionSyncNodesInput, target: Composition) -> None:
        await _require_comp_role(ctx, target, CompositionRole.EDITOR)

    async def execute(
        self, ctx: ExecutionContext, inp: CompositionSyncNodesInput, target: Composition
    ) -> CompositionNodesReplaceResponse:
        rev, nodes = await composition_service.sync_question_nodes(
            ctx.db,
            comp=target,
            actor=ctx.actor,
            expected_revision=inp.expected_revision,
            node_ids=inp.node_ids,
        )
        return CompositionNodesReplaceResponse(
            revision=rev,
            nodes=[CompositionNodeRead.model_validate(n) for n in nodes],
        )


@register
class SyncCompositionQuestionGroupNodes(
    Capability[CompositionSyncQuestionGroupNodesInput, CompositionNodesReplaceResponse]
):
    name = "composition.sync_question_group_nodes"
    description = "Refresh frozen question_group node snapshots from the live question bank."
    input_model = CompositionSyncQuestionGroupNodesInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: CompositionSyncQuestionGroupNodesInput) -> Composition:
        return await _load_comp(ctx, inp.composition_id)

    async def authorize(
        self, ctx: ExecutionContext, inp: CompositionSyncQuestionGroupNodesInput, target: Composition
    ) -> None:
        await _require_comp_role(ctx, target, CompositionRole.EDITOR)

    async def execute(
        self, ctx: ExecutionContext, inp: CompositionSyncQuestionGroupNodesInput, target: Composition
    ) -> CompositionNodesReplaceResponse:
        rev, nodes = await composition_service.sync_question_group_nodes(
            ctx.db,
            comp=target,
            actor=ctx.actor,
            expected_revision=inp.expected_revision,
            node_ids=inp.node_ids,
            local_edits=inp.local_edits,
        )
        return CompositionNodesReplaceResponse(
            revision=rev,
            nodes=[CompositionNodeRead.model_validate(n) for n in nodes],
        )


@register
class EditCompositionQuestionNode(
    Capability[CompositionEditQuestionNodeInput, CompositionNodesReplaceResponse]
):
    name = "composition.edit_question_node"
    description = "Edit a question node locally inside the composition without changing the question bank."
    input_model = CompositionEditQuestionNodeInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: CompositionEditQuestionNodeInput) -> Composition:
        return await _load_comp(ctx, inp.composition_id)

    async def authorize(
        self, ctx: ExecutionContext, inp: CompositionEditQuestionNodeInput, target: Composition
    ) -> None:
        await _require_comp_role(ctx, target, CompositionRole.EDITOR)

    async def execute(
        self, ctx: ExecutionContext, inp: CompositionEditQuestionNodeInput, target: Composition
    ) -> CompositionNodesReplaceResponse:
        rev, nodes = await composition_service.edit_question_node(
            ctx.db,
            comp=target,
            actor=ctx.actor,
            expected_revision=inp.expected_revision,
            node_id=inp.node_id,
            content=inp.content,
        )
        return CompositionNodesReplaceResponse(
            revision=rev,
            nodes=[CompositionNodeRead.model_validate(n) for n in nodes],
        )


@register
class AcknowledgeCompositionQuestionUpdates(
    Capability[CompositionAcknowledgeQuestionUpdatesInput, CompositionNodesReplaceResponse]
):
    name = "composition.acknowledge_question_updates"
    description = "Acknowledge upstream question revisions while keeping the composition snapshot."
    input_model = CompositionAcknowledgeQuestionUpdatesInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(
        self, ctx: ExecutionContext, inp: CompositionAcknowledgeQuestionUpdatesInput
    ) -> Composition:
        return await _load_comp(ctx, inp.composition_id)

    async def authorize(
        self,
        ctx: ExecutionContext,
        inp: CompositionAcknowledgeQuestionUpdatesInput,
        target: Composition,
    ) -> None:
        await _require_comp_role(ctx, target, CompositionRole.EDITOR)

    async def execute(
        self,
        ctx: ExecutionContext,
        inp: CompositionAcknowledgeQuestionUpdatesInput,
        target: Composition,
    ) -> CompositionNodesReplaceResponse:
        rev, nodes = await composition_service.acknowledge_question_updates(
            ctx.db,
            comp=target,
            actor=ctx.actor,
            expected_revision=inp.expected_revision,
            node_ids=inp.node_ids,
        )
        return CompositionNodesReplaceResponse(
            revision=rev,
            nodes=[CompositionNodeRead.model_validate(n) for n in nodes],
        )


@register
class DeleteComposition(Capability[CompositionRevisionInput, None]):
    name = "composition.delete"
    description = "Soft-delete a composition (owner for personal, editor+ for team)."
    input_model = CompositionRevisionInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: CompositionRevisionInput) -> Composition:
        return await _load_comp(ctx, inp.composition_id)

    async def authorize(self, ctx: ExecutionContext, inp: CompositionRevisionInput, target: Composition) -> None:
        role = await composition_authz.composition_role(ctx.db, ctx.actor, target)
        if role is None:
            raise NotFound("Composition not found", ErrorCode.COMPOSITION_NOT_FOUND)
        if not composition_authz.can_delete_composition(target, role):
            raise Forbidden("Not enough permissions to delete this composition", ErrorCode.AUTH_FORBIDDEN)

    async def execute(self, ctx: ExecutionContext, inp: CompositionRevisionInput, target: Composition) -> None:
        await composition_service.delete_composition(
            ctx.db, comp=target, actor=ctx.actor, expected_revision=inp.expected_revision
        )


@register
class RestoreComposition(Capability[CompositionRevisionInput, Composition]):
    name = "composition.restore"
    description = "Restore a soft-deleted composition."
    input_model = CompositionRevisionInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: CompositionRevisionInput) -> Composition:
        return await _load_comp(ctx, inp.composition_id, include_deleted=True)

    async def authorize(self, ctx: ExecutionContext, inp: CompositionRevisionInput, target: Composition) -> None:
        role = await composition_authz.composition_role(ctx.db, ctx.actor, target)
        if role is None:
            raise NotFound("Composition not found", ErrorCode.COMPOSITION_NOT_FOUND)
        if not composition_authz.can_delete_composition(target, role):
            raise Forbidden("Not enough permissions to restore this composition", ErrorCode.AUTH_FORBIDDEN)

    async def execute(self, ctx: ExecutionContext, inp: CompositionRevisionInput, target: Composition) -> Composition:
        return await composition_service.restore_composition(
            ctx.db, comp=target, actor=ctx.actor, expected_revision=inp.expected_revision
        )


@register
class DuplicateComposition(Capability[CompositionDuplicateInput, Composition]):
    name = "composition.duplicate"
    description = "Duplicate a composition (optionally skipping restricted nodes or targeting another owner)."
    input_model = CompositionDuplicateInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: CompositionDuplicateInput) -> Composition:
        return await _load_comp(ctx, inp.composition_id)

    async def authorize(self, ctx: ExecutionContext, inp: CompositionDuplicateInput, target: Composition) -> None:
        await _require_comp_role(ctx, target, CompositionRole.EDITOR)

    async def execute(self, ctx: ExecutionContext, inp: CompositionDuplicateInput, target: Composition) -> Composition:
        return await composition_service.duplicate_composition(
            ctx.db,
            source=target,
            actor=ctx.actor,
            target_owner_type=inp.target_owner_type.value if inp.target_owner_type else None,
            target_owner_id=inp.target_owner_id,
            target_folder_id=inp.target_folder_id,
            target_folder_provided="target_folder_id" in inp.model_fields_set,
            title=inp.title,
            publish_private=inp.publish_private,
            skip_restricted=inp.skip_restricted,
        )


@register
class TransferComposition(Capability[CompositionTransferInput, Composition]):
    name = "composition.transfer"
    description = "Transfer a composition to another owner (user or team), subject to invariant I."
    input_model = CompositionTransferInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: CompositionTransferInput) -> Composition:
        return await _load_comp(ctx, inp.composition_id)

    async def authorize(self, ctx: ExecutionContext, inp: CompositionTransferInput, target: Composition) -> None:
        await _require_comp_role(ctx, target, CompositionRole.OWNER)

    async def execute(self, ctx: ExecutionContext, inp: CompositionTransferInput, target: Composition) -> Composition:
        return await composition_service.transfer_composition(
            ctx.db,
            comp=target,
            actor=ctx.actor,
            expected_revision=inp.expected_revision,
            target_owner_type=inp.owner_type.value,
            target_owner_id=inp.owner_id,
            target_folder_id=inp.target_folder_id,
            publish_private=inp.publish_private,
        )


@register
class FinalizeCompositionVersion(Capability[CompositionFinalizeInput, Any]):
    name = "composition.finalize_version"
    description = "Freeze the current composition draft as an immutable version snapshot."
    input_model = CompositionFinalizeInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: CompositionFinalizeInput) -> Composition:
        return await _load_comp(ctx, inp.composition_id)

    async def authorize(self, ctx: ExecutionContext, inp: CompositionFinalizeInput, target: Composition) -> None:
        await _require_comp_role(ctx, target, CompositionRole.EDITOR)

    async def execute(self, ctx: ExecutionContext, inp: CompositionFinalizeInput, target: Composition) -> Any:
        return await composition_service.finalize_version(
            ctx.db,
            comp=target,
            actor=ctx.actor,
            expected_revision=inp.expected_revision,
            label=inp.label,
        )


@register
class DeleteCompositionVersion(Capability[CompositionDeleteVersionInput, None]):
    name = "composition.delete_version"
    description = "Delete a finalized version of a composition (owner only, recovery path)."
    input_model = CompositionDeleteVersionInput
    authz = Authz.CUSTOM
    scope = Scope.GLOBAL
    mutating = True

    async def load(self, ctx: ExecutionContext, inp: CompositionDeleteVersionInput) -> Composition:
        return await _load_comp(ctx, inp.composition_id, include_deleted=True)

    async def authorize(
        self, ctx: ExecutionContext, inp: CompositionDeleteVersionInput, target: Composition
    ) -> None:
        await _require_comp_role(ctx, target, CompositionRole.OWNER)

    async def execute(
        self, ctx: ExecutionContext, inp: CompositionDeleteVersionInput, target: Composition
    ) -> None:
        await composition_service.delete_version(
            ctx.db, comp=target, version_no=inp.version_no, actor=ctx.actor
        )
