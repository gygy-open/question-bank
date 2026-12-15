"""组稿 (Composition) 域的数据访问层(多态归属: user / team)。"""
from typing import Iterable, List, Optional

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.crud.base import CRUDBase
from app.models.composition import (
    Composition,
    CompositionEvent,
    CompositionGrant,
    CompositionNode,
    CompositionVersion,
    Folder,
    OwnerType,
)
from app.schemas.composition import (
    CompositionCreate,
    CompositionUpdate,
    FolderCreate,
    FolderUpdate,
)


class CRUDFolder(CRUDBase[Folder, FolderCreate, FolderUpdate]):
    async def get_by_id(
        self,
        db: AsyncSession,
        *,
        folder_id: int,
        include_deleted: bool = False,
    ) -> Optional[Folder]:
        query = select(Folder).where(Folder.id == folder_id)
        if not include_deleted:
            query = query.where(Folder.deleted_at.is_(None))
        result = await db.execute(query)
        return result.scalars().first()

    async def get_scoped(
        self,
        db: AsyncSession,
        *,
        folder_id: int,
        owner_type: str,
        owner_id: int,
        include_deleted: bool = False,
    ) -> Optional[Folder]:
        query = select(Folder).where(
            Folder.id == folder_id,
            Folder.owner_type == owner_type,
            Folder.owner_id == owner_id,
        )
        if not include_deleted:
            query = query.where(Folder.deleted_at.is_(None))
        result = await db.execute(query)
        return result.scalars().first()

    async def list_scoped(
        self,
        db: AsyncSession,
        *,
        owner_type: str,
        owner_id: int,
        include_deleted: bool = False,
    ) -> List[Folder]:
        query = select(Folder).where(
            Folder.owner_type == owner_type,
            Folder.owner_id == owner_id,
        )
        if not include_deleted:
            query = query.where(Folder.deleted_at.is_(None))
        query = query.order_by(Folder.name, Folder.id)
        result = await db.execute(query)
        return list(result.scalars().all())

    async def count_active_children(
        self,
        db: AsyncSession,
        *,
        folder_id: int,
    ) -> int:
        """未删除的子文件夹 + 组稿数量。用于软删除前的非空检查。"""
        child_folders = await db.execute(
            select(func.count())
            .select_from(Folder)
            .where(Folder.parent_id == folder_id, Folder.deleted_at.is_(None))
        )
        child_comps = await db.execute(
            select(func.count())
            .select_from(Composition)
            .where(Composition.folder_id == folder_id, Composition.deleted_at.is_(None))
        )
        return int(child_folders.scalar_one()) + int(child_comps.scalar_one())


class CRUDComposition(CRUDBase[Composition, CompositionCreate, CompositionUpdate]):
    async def get_by_id(
        self,
        db: AsyncSession,
        *,
        composition_id: int,
        include_deleted: bool = False,
        with_nodes: bool = False,
    ) -> Optional[Composition]:
        query = select(Composition).where(Composition.id == composition_id)
        if with_nodes:
            query = query.options(selectinload(Composition.nodes))
        if not include_deleted:
            query = query.where(Composition.deleted_at.is_(None))
        result = await db.execute(query)
        return result.scalars().first()

    async def get_scoped(
        self,
        db: AsyncSession,
        *,
        composition_id: int,
        owner_type: str,
        owner_id: int,
        include_deleted: bool = False,
        with_nodes: bool = False,
    ) -> Optional[Composition]:
        query = select(Composition).where(
            Composition.id == composition_id,
            Composition.owner_type == owner_type,
            Composition.owner_id == owner_id,
        )
        if with_nodes:
            query = query.options(selectinload(Composition.nodes))
        if not include_deleted:
            query = query.where(Composition.deleted_at.is_(None))
        result = await db.execute(query)
        return result.scalars().first()

    async def list_nodes(
        self,
        db: AsyncSession,
        *,
        composition_id: int,
    ) -> List[CompositionNode]:
        query = (
            select(CompositionNode)
            .where(CompositionNode.composition_id == composition_id)
            .order_by(CompositionNode.position, CompositionNode.id)
        )
        result = await db.execute(query)
        return list(result.scalars().all())

    async def list_scoped(
        self,
        db: AsyncSession,
        *,
        owner_type: str,
        owner_id: int,
        default_subject_id: Optional[int] = None,
        folder_id: Optional[int] = None,
        root_only: bool = False,
        include_deleted: bool = False,
        only_deleted: bool = False,
        keyword: Optional[str] = None,
    ) -> List[Composition]:
        query = select(Composition).where(
            Composition.owner_type == owner_type,
            Composition.owner_id == owner_id,
        )
        if default_subject_id is not None:
            query = query.where(Composition.default_subject_id == default_subject_id)
        if only_deleted:
            query = query.where(Composition.deleted_at.is_not(None))
        elif not include_deleted:
            query = query.where(Composition.deleted_at.is_(None))
        if root_only:
            query = query.where(Composition.folder_id.is_(None))
        elif folder_id is not None:
            query = query.where(Composition.folder_id == folder_id)
        if keyword:
            query = query.where(Composition.title.ilike(f"%{keyword}%"))
        query = query.order_by(Composition.updated_at.desc(), Composition.id.desc())
        result = await db.execute(query)
        return list(result.scalars().all())

    async def list_shared_with_user(
        self,
        db: AsyncSession,
        *,
        user_id: int,
        team_ids: Iterable[int],
        default_subject_id: Optional[int] = None,
        keyword: Optional[str] = None,
    ) -> List[Composition]:
        """列出通过 composition_grants 共享给该用户(或其所在团队)的未删除组稿。"""
        tids = list(team_ids)
        grant_conds = [
            and_(
                CompositionGrant.principal_type == OwnerType.USER.value,
                CompositionGrant.principal_id == user_id,
            )
        ]
        if tids:
            grant_conds.append(
                and_(
                    CompositionGrant.principal_type == OwnerType.TEAM.value,
                    CompositionGrant.principal_id.in_(tids),
                )
            )
        granted_ids = select(CompositionGrant.composition_id).where(or_(*grant_conds))
        query = select(Composition).where(
            Composition.id.in_(granted_ids),
            Composition.deleted_at.is_(None),
        )
        if default_subject_id is not None:
            query = query.where(Composition.default_subject_id == default_subject_id)
        if keyword:
            query = query.where(Composition.title.ilike(f"%{keyword}%"))
        query = query.order_by(Composition.updated_at.desc(), Composition.id.desc())
        result = await db.execute(query)
        return list(result.scalars().all())

    async def list_versions(
        self,
        db: AsyncSession,
        *,
        composition_id: int,
    ) -> List[CompositionVersion]:
        """版本列表(轻量,调用方投影到不含 snapshot 的 summary),按 version_no 升序。"""
        query = (
            select(CompositionVersion)
            .where(CompositionVersion.composition_id == composition_id)
            .order_by(CompositionVersion.version_no)
        )
        result = await db.execute(query)
        return list(result.scalars().all())

    async def get_version(
        self,
        db: AsyncSession,
        *,
        composition_id: int,
        version_no: int,
    ) -> Optional[CompositionVersion]:
        query = select(CompositionVersion).where(
            CompositionVersion.composition_id == composition_id,
            CompositionVersion.version_no == version_no,
        )
        result = await db.execute(query)
        return result.scalars().first()

    async def max_version_no(
        self,
        db: AsyncSession,
        *,
        composition_id: int,
    ) -> int:
        """当前 composition 的最大 version_no;无版本时返回 0(下一个即 1)。"""
        result = await db.execute(
            select(func.max(CompositionVersion.version_no)).where(
                CompositionVersion.composition_id == composition_id
            )
        )
        return int(result.scalar() or 0)

    async def list_events(
        self,
        db: AsyncSession,
        *,
        composition_id: int,
        before_id: Optional[int] = None,
        limit: int = 30,
    ) -> tuple[List[CompositionEvent], bool]:
        """时间线事件,按 id 倒序(最新在前);游标翻页,返回 (本页事件, 是否还有更多)。"""
        query = (
            select(CompositionEvent)
            .where(CompositionEvent.composition_id == composition_id)
            .options(selectinload(CompositionEvent.actor))
        )
        if before_id is not None:
            query = query.where(CompositionEvent.id < before_id)
        query = query.order_by(CompositionEvent.id.desc()).limit(limit + 1)
        result = await db.execute(query)
        events = list(result.scalars().all())
        has_more = len(events) > limit
        return events[:limit], has_more


folder = CRUDFolder(Folder)
composition = CRUDComposition(Composition)
