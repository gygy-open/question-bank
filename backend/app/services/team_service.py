"""团队领域服务:承载团队生命周期、成员管理与关联题库团队派生成员逻辑。

关键不变量:
- 任意已登录用户均可创建团队,创建者自动成为 manager。
- 关联题库团队(legacy_subject_id 非空)的成员不存储在 team_members 中,而是由
  subject_members(legacy_subject_id) 实时派生;不能直接增删其成员,需先“转为独立团队”。
- 所有权限敏感操作(创建、更新、删除、成员增删改、转为独立团队)均写入全局 activity_log。
"""
from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional

from sqlalchemy import delete as sa_delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.api_errors import ApiError, ErrorCode
from app.core.permissions import SubjectRole, role_in_subject
from app.models.assessment import Assessment, Classroom, Student
from app.models.composition import Composition, CompositionGrant, Folder, OwnerType
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.team import Team, TeamMember, TeamRole
from app.models.user import User
from app.schemas.team import TeamCreate, TeamMemberOut, TeamOut, TeamUpdate
from app.services import composition_authz
from app.services.activity_logger import log_activity

_VALID_ROLES = {r.value for r in TeamRole}


async def effective_team_role(
    db: AsyncSession, user: User, team: Team
) -> Optional[TeamRole]:
    """计算用户在指定团队的有效角色(超管返回 manager;关联题库团队按题库角色派生)。"""
    if user.is_superuser:
        return TeamRole.MANAGER
    if team.legacy_subject_id is not None:
        subject_role = role_in_subject(user, team.legacy_subject_id)
        if subject_role is None:
            # 兜底查 DB,避免刚写入尚未刷新到 user.subject_memberships 的情况
            row = (
                await db.execute(
                    select(SubjectMember.role).where(
                        SubjectMember.subject_id == team.legacy_subject_id,
                        SubjectMember.user_id == user.id,
                    )
                )
            ).scalar_one_or_none()
            if row is None:
                return None
            return TeamRole(row)
        return TeamRole(subject_role.value)

    row = (
        await db.execute(
            select(TeamMember.role).where(
                TeamMember.team_id == team.id,
                TeamMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    return TeamRole(row) if row in _VALID_ROLES else None


async def list_teams(db: AsyncSession, *, actor: User) -> List[TeamOut]:
    """列出当前用户可见的全部未删除团队(超管看全部;普通用户看自己所在的团队及关联题库团队)。"""
    stmt = (
        select(Team)
        .options(selectinload(Team.legacy_subject))
        .where(Team.deleted_at.is_(None))
        .order_by(Team.id.asc())
    )
    teams = list((await db.execute(stmt)).scalars().all())
    if not teams:
        return []

    standalone_ids = [t.id for t in teams if t.legacy_subject_id is None]
    legacy_subject_ids = [t.legacy_subject_id for t in teams if t.legacy_subject_id is not None]

    # 批量统计成员数,避免 N+1 查询
    standalone_counts: Dict[int, int] = {}
    my_standalone_roles: Dict[int, str] = {}
    if standalone_ids:
        count_rows = (
            await db.execute(
                select(TeamMember.team_id, func.count(TeamMember.id))
                .where(TeamMember.team_id.in_(standalone_ids))
                .group_by(TeamMember.team_id)
            )
        ).all()
        standalone_counts = {tid: cnt for tid, cnt in count_rows}

        role_rows = (
            await db.execute(
                select(TeamMember.team_id, TeamMember.role).where(
                    TeamMember.team_id.in_(standalone_ids),
                    TeamMember.user_id == actor.id,
                )
            )
        ).all()
        my_standalone_roles = {tid: role for tid, role in role_rows}

    legacy_counts: Dict[int, int] = {}
    my_legacy_roles: Dict[int, str] = {}
    if legacy_subject_ids:
        lcount_rows = (
            await db.execute(
                select(SubjectMember.subject_id, func.count(SubjectMember.id))
                .where(SubjectMember.subject_id.in_(legacy_subject_ids))
                .group_by(SubjectMember.subject_id)
            )
        ).all()
        legacy_counts = {sid: cnt for sid, cnt in lcount_rows}

        lrole_rows = (
            await db.execute(
                select(SubjectMember.subject_id, SubjectMember.role).where(
                    SubjectMember.subject_id.in_(legacy_subject_ids),
                    SubjectMember.user_id == actor.id,
                )
            )
        ).all()
        my_legacy_roles = {sid: role for sid, role in lrole_rows}

    result: List[TeamOut] = []
    for team in teams:
        if team.legacy_subject_id is not None:
            my_role = my_legacy_roles.get(team.legacy_subject_id)
            member_count = legacy_counts.get(team.legacy_subject_id, 0)
        else:
            my_role = my_standalone_roles.get(team.id)
            member_count = standalone_counts.get(team.id, 0)

        if not actor.is_superuser and my_role is None:
            continue

        effective_role = TeamRole.MANAGER.value if (actor.is_superuser and my_role is None) else my_role
        result.append(
            _serialize_team(team, my_role=effective_role, member_count=member_count)
        )
    return result


async def create_team(db: AsyncSession, *, actor: User, payload: TeamCreate) -> TeamOut:
    """创建新团队,创建者自动成为 manager 并写入操作日志。"""
    name = payload.name.strip()
    if not name:
        raise ApiError(400, ErrorCode.TEAM_NAME_REQUIRED, "Team name is required")

    now = datetime.utcnow()
    team = Team(
        name=name,
        description=(payload.description or "").strip() or None,
        member_revision=1,
        created_by=actor.id,
        created_at=now,
        updated_at=now,
    )
    db.add(team)
    await db.flush()

    db.add(
        TeamMember(
            team_id=team.id,
            user_id=actor.id,
            role=TeamRole.MANAGER.value,
            created_at=now,
        )
    )
    await log_activity(
        db,
        user_id=actor.id,
        action="team.create",
        resource_type="team",
        resource_id=team.id,
        details={"name": team.name},
    )
    await db.commit()
    await db.refresh(team)
    return _serialize_team(team, my_role=TeamRole.MANAGER.value, member_count=1)


async def update_team(
    db: AsyncSession, *, actor: User, team_id: int, payload: TeamUpdate
) -> TeamOut:
    """更新团队名称或描述(仅团队 manager 或超管)。"""
    team = await _get_active_team(db, team_id)
    await _require_manager(db, actor, team)

    changes: Dict[str, Optional[str]] = {}
    if payload.name is not None:
        name = payload.name.strip()
        if not name:
            raise ApiError(400, ErrorCode.TEAM_NAME_REQUIRED, "Team name is required")
        team.name = name
        changes["name"] = name
    if payload.description is not None:
        desc = payload.description.strip() or None
        team.description = desc
        changes["description"] = desc

    team.updated_at = datetime.utcnow()
    await log_activity(
        db,
        user_id=actor.id,
        action="team.update",
        resource_type="team",
        resource_id=team.id,
        details=changes,
    )
    await db.commit()
    await db.refresh(team)
    role = await effective_team_role(db, actor, team)
    count = await _member_count(db, team)
    return _serialize_team(team, my_role=role.value if role else None, member_count=count)


async def delete_team(db: AsyncSession, *, actor: User, team_id: int) -> None:
    """软删除团队(仅团队 manager 或超管;若仍持有组稿/文件夹/名册/评测则拒绝,并撤销协作者授权)。"""
    team = await _get_active_team(db, team_id)
    await _require_manager(db, actor, team)

    comp_cnt = (
        await db.execute(
            select(func.count(Composition.id)).where(
                Composition.owner_type == OwnerType.TEAM.value,
                Composition.owner_id == team.id,
            )
        )
    ).scalar_one()
    folder_cnt = (
        await db.execute(
            select(func.count(Folder.id)).where(
                Folder.owner_type == OwnerType.TEAM.value,
                Folder.owner_id == team.id,
            )
        )
    ).scalar_one()
    # 教学闭环资源(学生 / 班级 / 评测)也以 owner_id 无外键方式归属团队,删除前必须清空,
    # 否则会变成无归属的孤儿数据(docs/specs/teaching-loop.md §7.3)。
    teaching_cnt = 0
    for model in (Student, Classroom, Assessment):
        teaching_cnt += (
            await db.execute(
                select(func.count(model.id)).where(
                    model.owner_type == OwnerType.TEAM.value,
                    model.owner_id == team.id,
                )
            )
        ).scalar_one()
    if comp_cnt > 0 or folder_cnt > 0 or teaching_cnt > 0:
        raise ApiError(
            409,
            ErrorCode.TEAM_HAS_CONTENT,
            "Team still owns compositions, folders, rosters or assessments; "
            "transfer or remove them first",
        )

    # 同步撤销该团队作为协作者的全部授权
    await db.execute(
        sa_delete(CompositionGrant).where(
            CompositionGrant.principal_type == OwnerType.TEAM.value,
            CompositionGrant.principal_id == team.id,
        )
    )

    team.deleted_at = datetime.utcnow()
    team.updated_at = datetime.utcnow()
    await log_activity(
        db,
        user_id=actor.id,
        action="team.delete",
        resource_type="team",
        resource_id=team.id,
        details={"name": team.name},
    )
    await db.commit()


async def list_team_members(
    db: AsyncSession, *, actor: User, team_id: int
) -> List[TeamMemberOut]:
    """列出团队成员(团队成员或超管可见;关联题库团队实时从 subject_members 派生)。"""
    team = await _get_active_team(db, team_id)
    role = await effective_team_role(db, actor, team)
    if role is None:
        raise ApiError(404, ErrorCode.TEAM_NOT_FOUND, "Team not found")

    if team.legacy_subject_id is not None:
        rows = (
            await db.execute(
                select(SubjectMember, User)
                .join(User, User.id == SubjectMember.user_id)
                .where(SubjectMember.subject_id == team.legacy_subject_id)
                .order_by(SubjectMember.id.asc())
            )
        ).all()
        return [
            TeamMemberOut(
                user_id=user.id,
                username=user.username,
                full_name=user.full_name,
                avatar_url=user.avatar_url,
                is_active=bool(user.is_active),
                role=member.role,
                created_at=member.created_at,
            )
            for member, user in rows
        ]

    rows = (
        await db.execute(
            select(TeamMember, User)
            .join(User, User.id == TeamMember.user_id)
            .where(TeamMember.team_id == team.id)
            .order_by(TeamMember.id.asc())
        )
    ).all()
    return [
        TeamMemberOut(
            user_id=user.id,
            username=user.username,
            full_name=user.full_name,
            avatar_url=user.avatar_url,
            is_active=bool(user.is_active),
            role=member.role,
            created_at=member.created_at,
        )
        for member, user in rows
    ]


async def upsert_team_member(
    db: AsyncSession,
    *,
    actor: User,
    team_id: int,
    target_user_id: int,
    role: str,
    grant_missing_bank_viewer: bool = False,
) -> TeamMemberOut:
    """添加或更新独立团队成员角色(受 W3 不变量 I 约束)。"""
    if role not in _VALID_ROLES:
        raise ApiError(400, ErrorCode.TEAM_INVALID_ROLE, "Invalid team role")

    async with composition_authz.write_transaction(db):
        await composition_authz.lock_teams_for_update(db, [team_id])
        team = await _get_active_team(db, team_id)
        await _require_manager(db, actor, team)
        if team.legacy_subject_id is not None:
            raise ApiError(
                400,
                ErrorCode.TEAM_LEGACY_READONLY,
                "Legacy question-bank team members are derived from the question bank",
            )

        target_user = await db.get(User, target_user_id)
        if target_user is None:
            raise ApiError(404, ErrorCode.TEAM_USER_NOT_FOUND, "User not found")
        if not target_user.is_active:
            raise ApiError(400, ErrorCode.TEAM_USER_INACTIVE, "Cannot add an inactive user to a team")

        existing = (
            await db.execute(
                select(TeamMember).where(
                    TeamMember.team_id == team.id,
                    TeamMember.user_id == target_user_id,
                )
            )
        ).scalar_one_or_none()

        granted_subjects: List[int] = []
        if existing is None:
            # W3 校验:新增团队成员需对团队全部组稿(含协作者授权组稿)的来源题库有访问权限
            granted_subjects = await composition_authz.check_w3_for_team_addition(
                db,
                actor=actor,
                team_id=team.id,
                target_user_id=target_user_id,
                grant_missing_bank_viewer=grant_missing_bank_viewer,
            )

        if existing is not None:
            if existing.role == TeamRole.MANAGER.value and role != TeamRole.MANAGER.value:
                await _ensure_not_last_manager(db, team.id, excluding_user_id=target_user_id)
            existing.role = role
            member = existing
        else:
            member = TeamMember(
                team_id=team.id,
                user_id=target_user_id,
                role=role,
                created_at=datetime.utcnow(),
            )
            db.add(member)

        team.member_revision = (team.member_revision or 1) + 1
        team.updated_at = datetime.utcnow()
        await log_activity(
            db,
            user_id=actor.id,
            action="team.member_upsert",
            resource_type="team",
            resource_id=team.id,
            details={
                "target_user_id": target_user_id,
                "role": role,
                "granted_bank_viewer_ids": granted_subjects,
            },
        )
        await db.commit()
        await db.refresh(member)
        return TeamMemberOut(
            user_id=target_user.id,
            username=target_user.username,
            full_name=target_user.full_name,
            avatar_url=target_user.avatar_url,
            is_active=bool(target_user.is_active),
            role=member.role,
            created_at=member.created_at,
        )


async def remove_team_member(
    db: AsyncSession, *, actor: User, team_id: int, target_user_id: int
) -> None:
    """移除独立团队成员(保护最后一个 manager)。"""
    team = await _get_active_team(db, team_id)
    await _require_manager(db, actor, team)
    if team.legacy_subject_id is not None:
        raise ApiError(
            400,
            ErrorCode.TEAM_LEGACY_READONLY,
            "Legacy question-bank team members are derived from the question bank",
        )

    existing = (
        await db.execute(
            select(TeamMember).where(
                TeamMember.team_id == team.id,
                TeamMember.user_id == target_user_id,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        return

    if existing.role == TeamRole.MANAGER.value:
        await _ensure_not_last_manager(db, team.id, excluding_user_id=target_user_id)

    await db.delete(existing)
    team.member_revision = (team.member_revision or 1) + 1
    team.updated_at = datetime.utcnow()
    await log_activity(
        db,
        user_id=actor.id,
        action="team.member_remove",
        resource_type="team",
        resource_id=team.id,
        details={"target_user_id": target_user_id},
    )
    await db.commit()


async def convert_legacy_team(
    db: AsyncSession, *, actor: User, team_id: int
) -> TeamOut:
    """将关联题库团队转为独立团队:复制当前题库成员到 team_members 并清空 legacy_subject_id。"""
    team = await _get_active_team(db, team_id)
    if team.legacy_subject_id is None:
        raise ApiError(400, ErrorCode.TEAM_NOT_LEGACY, "Team is already standalone")
    await _require_manager(db, actor, team)

    legacy_subject_id = team.legacy_subject_id
    subject_members = (
        await db.execute(
            select(SubjectMember).where(SubjectMember.subject_id == legacy_subject_id)
        )
    ).scalars().all()

    now = datetime.utcnow()
    existing_user_ids = set(
        (
            await db.execute(
                select(TeamMember.user_id).where(TeamMember.team_id == team.id)
            )
        ).scalars().all()
    )
    for sm in subject_members:
        if sm.user_id in existing_user_ids:
            continue
        db.add(
            TeamMember(
                team_id=team.id,
                user_id=sm.user_id,
                role=sm.role if sm.role in _VALID_ROLES else TeamRole.VIEWER.value,
                created_at=now,
            )
        )

    team.legacy_subject_id = None
    team.member_revision = (team.member_revision or 1) + 1
    team.updated_at = now
    await log_activity(
        db,
        user_id=actor.id,
        action="team.convert_standalone",
        resource_type="team",
        resource_id=team.id,
        details={"legacy_subject_id": legacy_subject_id, "copied_members": len(subject_members)},
    )
    await db.commit()
    await db.refresh(team)
    role = await effective_team_role(db, actor, team)
    count = await _member_count(db, team)
    return _serialize_team(team, my_role=role.value if role else None, member_count=count)


# region 内部辅助方法

async def _get_active_team(db: AsyncSession, team_id: int) -> Team:
    team = (
        await db.execute(
            select(Team)
            .options(selectinload(Team.legacy_subject))
            .where(Team.id == team_id, Team.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if team is None:
        raise ApiError(404, ErrorCode.TEAM_NOT_FOUND, "Team not found")
    return team


async def _require_manager(db: AsyncSession, actor: User, team: Team) -> None:
    role = await effective_team_role(db, actor, team)
    if role is None:
        raise ApiError(404, ErrorCode.TEAM_NOT_FOUND, "Team not found")
    if role != TeamRole.MANAGER:
        raise ApiError(403, ErrorCode.TEAM_FORBIDDEN, "Team manager permission required")


async def _ensure_not_last_manager(
    db: AsyncSession, team_id: int, *, excluding_user_id: int
) -> None:
    other_managers = (
        await db.execute(
            select(func.count(TeamMember.id)).where(
                TeamMember.team_id == team_id,
                TeamMember.role == TeamRole.MANAGER.value,
                TeamMember.user_id != excluding_user_id,
            )
        )
    ).scalar_one()
    if other_managers == 0:
        raise ApiError(
            400,
            ErrorCode.TEAM_LAST_MANAGER,
            "Cannot remove or demote the last manager of a team",
        )


async def _member_count(db: AsyncSession, team: Team) -> int:
    if team.legacy_subject_id is not None:
        return (
            await db.execute(
                select(func.count(SubjectMember.id)).where(
                    SubjectMember.subject_id == team.legacy_subject_id
                )
            )
        ).scalar_one()
    return (
        await db.execute(
            select(func.count(TeamMember.id)).where(TeamMember.team_id == team.id)
        )
    ).scalar_one()


def _serialize_team(
    team: Team, *, my_role: Optional[str], member_count: int
) -> TeamOut:
    legacy_subject_name = (
        team.legacy_subject.name
        if team.legacy_subject_id is not None and team.legacy_subject is not None
        else None
    )
    return TeamOut(
        id=team.id,
        name=team.name,
        description=team.description,
        member_revision=team.member_revision,
        legacy_subject_id=team.legacy_subject_id,
        legacy_subject_name=legacy_subject_name,
        is_legacy=team.legacy_subject_id is not None,
        my_role=my_role,
        member_count=member_count,
        created_by=team.created_by,
        created_at=team.created_at,
        updated_at=team.updated_at,
    )

# endregion
