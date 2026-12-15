"""媒体库读侧:学科资产列表(含引用计数)与"被引用于"明细。"""
from __future__ import annotations

import asyncio
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Conflict, Forbidden, NotFound, Unprocessable
from app.core import permissions, storage
from app.core.permissions import Permission
from app.crud.crud_question import is_question_visible
from app.models.composition import Composition, CompositionVersion, OwnerType
from app.services import composition_authz
from app.models.media_asset import MediaAsset, MediaOwnerType, MediaPurpose, MediaReference
from app.models.question import Question, QuestionVisibility
from app.models.stimulus import Stimulus
from app.models.user import User
from app.schemas.media import (
    MediaAssetListItem,
    MediaAssetPage,
    MediaAssetUpdate,
    MediaBatchResult,
    MediaReferenceItem,
    MediaReferences,
)
from app.services import media_service
from app.services.question_content import parse_json_field
from app.core.api_errors import ErrorCode

MediaSort = Literal["newest", "oldest", "name", "size"]

_TITLE_LEN = 60


async def _editable_asset(db: AsyncSession, asset_id: int, actor: User) -> MediaAsset:
    asset = await media_service.get_readable(db, asset_id, actor)
    if asset.purpose == MediaPurpose.CONTENT.value:
        allowed = permissions.can(actor, Permission.EDIT_QUESTION, subject_id=asset.subject_id)
    else:
        allowed = actor.is_superuser or asset.owner_user_id == actor.id
    if not allowed:
        raise Forbidden("没有编辑该图片的权限", ErrorCode.MEDIA_EDIT_FORBIDDEN)
    return asset


async def update_asset(db: AsyncSession, asset_id: int, actor: User, changes: MediaAssetUpdate) -> MediaAsset:
    asset = await _editable_asset(db, asset_id, actor)
    for name, value in changes.model_dump(exclude_unset=True).items():
        # 空字符串视为清空。
        setattr(asset, name, (value or "").strip() or None)
    await db.commit()
    await db.refresh(asset)
    return asset


async def delete_asset(db: AsyncSession, asset_id: int, actor: User) -> None:
    """软删除未被引用的资产;文件由回收任务在宽限期后清理,期间重新上传同一文件会恢复。"""
    asset = await _editable_asset(db, asset_id, actor)
    in_use = await db.scalar(
        select(func.count(MediaReference.id)).where(MediaReference.asset_id == asset.id)
    )
    if in_use:
        raise Conflict(f"图片仍被 {in_use} 处内容引用，不能删除", ErrorCode.MEDIA_IN_USE, {"count": in_use})
    if asset.deleted_at is None:
        asset.deleted_at = datetime.utcnow()
        await db.commit()


async def _subject_assets(db: AsyncSession, subject_id: int, ids: list[int]) -> list[MediaAsset]:
    """本学科内未删除的内容资产;其他 id 静默忽略(由调用方计入跳过数)。"""
    if not ids:
        return []
    return list(
        await db.scalars(
            select(MediaAsset).where(
                MediaAsset.id.in_(ids),
                MediaAsset.subject_id == subject_id,
                MediaAsset.purpose == MediaPurpose.CONTENT.value,
                MediaAsset.deleted_at.is_(None),
            )
        )
    )


async def batch_delete(db: AsyncSession, subject_id: int, ids: list[int]) -> MediaBatchResult:
    """只删除未被引用的资产,其余跳过。调用方负责学科编辑权限。"""
    assets = await _subject_assets(db, subject_id, ids)
    used = set(
        await db.scalars(
            select(MediaReference.asset_id).where(
                MediaReference.asset_id.in_([asset.id for asset in assets])
            )
        )
    )
    now = datetime.utcnow()
    deleted = 0
    for asset in assets:
        if asset.id not in used:
            asset.deleted_at = now
            deleted += 1
    await db.commit()
    return MediaBatchResult(affected=deleted, skipped=len(set(ids)) - deleted)


async def batch_update_source(
    db: AsyncSession, subject_id: int, ids: list[int], source: Optional[str]
) -> MediaBatchResult:
    assets = await _subject_assets(db, subject_id, ids)
    value = (source or "").strip() or None
    for asset in assets:
        asset.source = value
    await db.commit()
    return MediaBatchResult(affected=len(assets), skipped=len(set(ids)) - len(assets))


async def archive_assets(db: AsyncSession, subject_id: int, ids: list[int]):
    """把所选资产打成 zip(仅存储不压缩,图片本身已压缩),返回位于开头的临时文件。"""
    assets = await _subject_assets(db, subject_id, ids)
    if not assets:
        raise NotFound("没有可下载的图片", ErrorCode.MEDIA_NOTHING_TO_DOWNLOAD)

    def build():
        spool = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
        with zipfile.ZipFile(spool, "w", zipfile.ZIP_STORED) as archive:
            for asset in assets:
                path = storage.object_path(asset.sha256)
                if not path.is_file():
                    continue
                stem = Path(asset.original_filename or "").stem or "image"
                archive.write(path, f"{asset.id}-{stem}{media_service.extension_for(asset.mime)}")
        spool.seek(0)
        return spool

    return await asyncio.to_thread(build)


async def copy_to_subject(db: AsyncSession, asset_id: int, subject_id: int, actor: User) -> MediaAsset:
    """跨学科「加入本学科」:新建逻辑资产,物理文件共享;目标学科已有同一文件时直接复用。"""
    source = await media_service.get_readable(db, asset_id, actor)
    if source.purpose != MediaPurpose.CONTENT.value:
        raise Unprocessable("只有题目内容图片可以加入学科", ErrorCode.MEDIA_ADD_TO_SUBJECT_CONTENT_ONLY)
    if not permissions.can(actor, Permission.EDIT_QUESTION, subject_id=subject_id):
        raise Forbidden("没有在目标学科添加图片的权限", ErrorCode.MEDIA_ADD_TO_SUBJECT_FORBIDDEN)
    existing = await db.scalar(
        select(MediaAsset)
        .where(
            MediaAsset.subject_id == subject_id,
            MediaAsset.purpose == MediaPurpose.CONTENT.value,
            MediaAsset.sha256 == source.sha256,
        )
        .order_by(MediaAsset.id)
        .limit(1)
    )
    if existing is not None:
        existing.deleted_at = None
        await db.commit()
        return existing
    copy = MediaAsset(
        subject_id=subject_id,
        owner_user_id=actor.id,
        **{
            name: getattr(source, name)
            for name in (
                "purpose", "kind", "sha256", "mime", "byte_size", "width", "height",
                "duration", "original_filename", "alt", "source", "status",
            )
        },
    )
    db.add(copy)
    await db.commit()
    await db.refresh(copy)
    return copy


async def list_subject_media(
    db: AsyncSession,
    subject_id: int,
    *,
    kind: Optional[str] = None,
    used: Optional[bool] = None,
    q: Optional[str] = None,
    uploader_id: Optional[int] = None,
    sort: MediaSort = "newest",
    page: int = 1,
    size: int = 30,
) -> MediaAssetPage:
    usage = (
        select(MediaReference.asset_id, func.count(MediaReference.id).label("n"))
        .group_by(MediaReference.asset_id)
        .subquery()
    )
    usage_count = func.coalesce(usage.c.n, 0)
    stmt = (
        select(MediaAsset, usage_count.label("usage_count"))
        .outerjoin(usage, usage.c.asset_id == MediaAsset.id)
        .where(
            MediaAsset.subject_id == subject_id,
            MediaAsset.purpose == MediaPurpose.CONTENT.value,
            MediaAsset.deleted_at.is_(None),
        )
    )
    if kind:
        stmt = stmt.where(MediaAsset.kind == kind)
    if used is True:
        stmt = stmt.where(usage_count > 0)
    elif used is False:
        stmt = stmt.where(usage_count == 0)
    if q:
        stmt = stmt.where(
            MediaAsset.original_filename.contains(q, autoescape=True)
            | MediaAsset.alt.contains(q, autoescape=True)
        )
    if uploader_id is not None:
        stmt = stmt.where(MediaAsset.owner_user_id == uploader_id)

    total = int(await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    order = {
        "newest": (MediaAsset.created_at.desc(), MediaAsset.id.desc()),
        "oldest": (MediaAsset.created_at.asc(), MediaAsset.id.asc()),
        "name": (MediaAsset.original_filename.asc(), MediaAsset.id.asc()),
        "size": (MediaAsset.byte_size.desc(), MediaAsset.id.desc()),
    }[sort]
    rows = await db.execute(stmt.order_by(*order).offset((page - 1) * size).limit(size))
    items = [
        MediaAssetListItem.model_validate(asset).model_copy(update={"usage_count": int(count)})
        for asset, count in rows.all()
    ]
    return MediaAssetPage(items=items, total=total, page=page, size=size)


def _text_of(node: object) -> str:
    if not isinstance(node, dict):
        return ""
    if node.get("type") == "text":
        return str(node.get("text") or "")
    return " ".join(_text_of(child) for child in node.get("content") or [])


def _snippet(raw: object, fallback: str) -> str:
    try:
        doc = parse_json_field(raw)
    except ValueError:
        doc = None
    text = " ".join(_text_of(doc).split())
    if not text:
        return fallback
    return text if len(text) <= _TITLE_LEN else f"{text[:_TITLE_LEN]}…"


async def _composition_visible(db: AsyncSession, comp: Composition, viewer: User) -> bool:
    if viewer.is_superuser:
        return True
    return await composition_authz.composition_role(db, viewer, comp) is not None


def _legacy_scope_label(comp: Composition) -> str:
    return "shared" if comp.owner_type == OwnerType.TEAM.value else "personal"


async def describe_references(db: AsyncSession, asset_id: int, viewer: User) -> MediaReferences:
    refs = (
        await db.execute(
            select(MediaReference.owner_type, MediaReference.owner_id)
            .where(MediaReference.asset_id == asset_id)
            .order_by(MediaReference.owner_type, MediaReference.owner_id)
        )
    ).all()
    ids: dict[str, list[int]] = {}
    for owner_type, owner_id in refs:
        ids.setdefault(owner_type, []).append(owner_id)

    items: list[MediaReferenceItem] = []

    question_ids = ids.get(MediaOwnerType.QUESTION.value, [])
    if question_ids:
        for question in await db.scalars(select(Question).where(Question.id.in_(question_ids))):
            if not is_question_visible(question, viewer):
                continue
            items.append(MediaReferenceItem(
                owner_type=MediaOwnerType.QUESTION.value,
                owner_id=question.id,
                title=_snippet(question.content, f"题目 #{question.id}"),
                deleted=question.deleted_at is not None,
            ))

    stimulus_ids = ids.get(MediaOwnerType.STIMULUS.value, [])
    if stimulus_ids:
        for stimulus in await db.scalars(select(Stimulus).where(Stimulus.id.in_(stimulus_ids))):
            private_hidden = (
                stimulus.visibility == QuestionVisibility.PRIVATE.value
                and not viewer.is_superuser
                and stimulus.created_by != viewer.id
            )
            if private_hidden or not permissions.can(
                viewer, Permission.VIEW_QUESTION, subject_id=stimulus.subject_id
            ):
                continue
            items.append(MediaReferenceItem(
                owner_type=MediaOwnerType.STIMULUS.value,
                owner_id=stimulus.id,
                title=_snippet(stimulus.content, f"材料 #{stimulus.id}"),
                deleted=stimulus.deleted_at is not None,
            ))

    composition_ids = ids.get(MediaOwnerType.COMPOSITION.value, [])
    if composition_ids:
        for comp in await db.scalars(select(Composition).where(Composition.id.in_(composition_ids))):
            if not await _composition_visible(db, comp, viewer):
                continue
            items.append(MediaReferenceItem(
                owner_type=MediaOwnerType.COMPOSITION.value,
                owner_id=comp.id,
                title=comp.title,
                deleted=comp.deleted_at is not None,
                composition_id=comp.id,
                scope=_legacy_scope_label(comp),
            ))

    version_ids = ids.get(MediaOwnerType.COMPOSITION_VERSION.value, [])
    if version_ids:
        rows = await db.execute(
            select(CompositionVersion, Composition)
            .join(Composition, Composition.id == CompositionVersion.composition_id)
            .where(CompositionVersion.id.in_(version_ids))
        )
        for version, comp in rows.all():
            if not await _composition_visible(db, comp, viewer):
                continue
            items.append(MediaReferenceItem(
                owner_type=MediaOwnerType.COMPOSITION_VERSION.value,
                owner_id=version.id,
                title=version.title,
                deleted=comp.deleted_at is not None,
                composition_id=comp.id,
                scope=_legacy_scope_label(comp),
                version_no=version.version_no,
            ))

    # 不可见或引用方行已不存在的,只计数不暴露 id。
    return MediaReferences(items=items, hidden_count=len(refs) - len(items))
