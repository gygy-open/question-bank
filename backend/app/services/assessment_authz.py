"""教学闭环(名册 / 评测任务 / 成绩 / 学情)访问控制。

与题库权限(`app.core.permissions.Permission`)彻底剥离,对标 `composition_authz`:
名册、评测与投放都归属个人或团队空间(owner_type + owner_id),权限只由空间决定。

规则:
- 个人空间(owner_type == 'user'):仅本人与超管拥有全部能力(VIEW / EDIT / MANAGE)。
- 团队空间(owner_type == 'team'):复用 `composition_authz.user_team_roles` 的团队角色映射:
    viewer  → VIEW(查看名册、任务、成绩、学情)
    editor  → MANAGE(录分 + 建任务 + 维护团队全部名册)
    manager → MANAGE
  若需收紧为“仅 manager 可改名册/建任务”,只需把 `_TEAM_ROLE_ACCESS` 中 editor 调为 EDIT。
- 无任何访问权一律 404(防枚举);有访问但级别不足返回 403。
"""
from __future__ import annotations

import enum
from typing import Dict, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Forbidden, NotFound
from app.core.api_errors import ErrorCode
from app.models.assessment import OwnerRef
from app.models.composition import Composition, CompositionGrant, OwnerType
from app.models.team import Team, TeamRole
from app.models.user import User
from app.services import composition_authz


class AssessmentAccess(str, enum.Enum):
    """教学闭环空间内的生效能力级别(按权限从小到大)。"""

    VIEW = "view"      # 查看名册/任务/成绩/学情
    EDIT = "edit"      # + 录分、导分、改错题状态
    MANAGE = "manage"  # + 建任务、再布置、维护班级与学生


_ACCESS_RANK: Dict[AssessmentAccess, int] = {
    AssessmentAccess.VIEW: 1,
    AssessmentAccess.EDIT: 2,
    AssessmentAccess.MANAGE: 3,
}

# 团队角色 → 教学闭环能力。单点阈值常量,调整角色粒度只改这里。
_TEAM_ROLE_ACCESS: Dict[TeamRole, AssessmentAccess] = {
    TeamRole.VIEWER: AssessmentAccess.VIEW,
    TeamRole.EDITOR: AssessmentAccess.MANAGE,
    TeamRole.MANAGER: AssessmentAccess.MANAGE,
}


# region 公共方法

async def owner_access(
    db: AsyncSession, user: User, owner: OwnerRef
) -> Optional[AssessmentAccess]:
    """计算用户在指定空间的生效能力;无权访问返回 None。"""
    # 超管对任意空间拥有全部能力(与组稿按 ID 访问的语义一致)
    if user.is_superuser:
        return AssessmentAccess.MANAGE

    # 个人空间:只有本人
    if owner.owner_type == OwnerType.USER.value:
        return AssessmentAccess.MANAGE if owner.owner_id == user.id else None

    # 团队空间:团队必须未删除,再按团队角色映射
    if owner.owner_type == OwnerType.TEAM.value:
        if not await _team_exists(db, owner.owner_id):
            return None
        role = (await composition_authz.user_team_roles(db, user)).get(owner.owner_id)
        return _TEAM_ROLE_ACCESS.get(role) if role is not None else None

    return None


async def require_owner_access(
    db: AsyncSession,
    user: User,
    owner: OwnerRef,
    minimum: AssessmentAccess,
    *,
    not_found_detail: str = "Not found",
) -> AssessmentAccess:
    """要求用户在空间内至少具备 minimum 能力。

    - 完全不可见 → NotFound(资源存在性不泄露);
    - 可见但级别不足 → Forbidden。
    返回实际生效能力,便于调用方据此裁剪响应。
    """
    access = await owner_access(db, user, owner)
    if access is None:
        raise NotFound(not_found_detail)
    if _ACCESS_RANK[access] < _ACCESS_RANK[minimum]:
        raise Forbidden("Not enough permissions for this space", ErrorCode.AUTH_FORBIDDEN)
    return access


def at_least(access: Optional[AssessmentAccess], minimum: AssessmentAccess) -> bool:
    """access 是否达到 minimum(None 视为无权)。"""
    return access is not None and _ACCESS_RANK[access] >= _ACCESS_RANK[minimum]


async def composition_shared_with_owner(
    db: AsyncSession, composition: Composition, owner: OwnerRef
) -> bool:
    """组稿是否对目标团队空间的全体受众可读(用于布置时防快照越权,见 docs/specs/teaching-loop.md §7.1)。

    满足其一即可:
    1. 组稿本身归属该团队;
    2. 该团队作为协作者被授予组稿读/写权限(CompositionGrant)。
    团队受众对稿件依赖(题目/材料/媒体)的可读性已由组稿侧不变量 I(W1–W3)在
    建稿 / 加团队协作者时保证,这里无需重复逐依赖校验。
    """
    if owner.owner_type != OwnerType.TEAM.value:
        return True
    if (
        composition.owner_type == OwnerType.TEAM.value
        and composition.owner_id == owner.owner_id
    ):
        return True
    grant_id = (
        await db.execute(
            select(CompositionGrant.id).where(
                CompositionGrant.composition_id == composition.id,
                CompositionGrant.principal_type == OwnerType.TEAM.value,
                CompositionGrant.principal_id == owner.owner_id,
            )
        )
    ).scalar_one_or_none()
    return grant_id is not None

# endregion


# region 私有方法

async def _team_exists(db: AsyncSession, team_id: int) -> bool:
    """团队存在且未软删除。"""
    found = (
        await db.execute(
            select(Team.id).where(Team.id == team_id, Team.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    return found is not None

# endregion
