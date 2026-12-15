"""团队管理 API:团队 CRUD、成员管理与关联题库团队转为独立团队。"""
from typing import List

from fastapi import APIRouter, Depends, Response, status

from app import models
from app.api import deps
from app.schemas.team import TeamCreate, TeamMemberOut, TeamMemberUpsert, TeamOut, TeamUpdate
from app.services import team_service

router = APIRouter()


@router.get("", response_model=List[TeamOut])
async def list_teams(
    db: deps.SessionDep,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> List[TeamOut]:
    """列出当前用户所在的团队(超管返回全部未删除团队)。"""
    return await team_service.list_teams(db, actor=current_user)


@router.post("", response_model=TeamOut, status_code=status.HTTP_201_CREATED)
async def create_team(
    *,
    db: deps.SessionDep,
    payload: TeamCreate,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> TeamOut:
    """创建新团队,创建者自动成为 manager。"""
    return await team_service.create_team(db, actor=current_user, payload=payload)


@router.patch("/{team_id}", response_model=TeamOut)
async def update_team(
    *,
    db: deps.SessionDep,
    team_id: int,
    payload: TeamUpdate,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> TeamOut:
    """更新团队名称或描述(仅团队 manager 或超管)。"""
    return await team_service.update_team(
        db, actor=current_user, team_id=team_id, payload=payload
    )


@router.delete("/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_team(
    *,
    db: deps.SessionDep,
    team_id: int,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Response:
    """软删除团队(仅团队 manager 或超管)。"""
    await team_service.delete_team(db, actor=current_user, team_id=team_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{team_id}/members", response_model=List[TeamMemberOut])
async def list_team_members(
    *,
    db: deps.SessionDep,
    team_id: int,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> List[TeamMemberOut]:
    """列出团队成员(关联题库团队实时派生题库成员)。"""
    return await team_service.list_team_members(db, actor=current_user, team_id=team_id)


@router.put("/{team_id}/members/{user_id}", response_model=TeamMemberOut)
async def upsert_team_member(
    *,
    db: deps.SessionDep,
    team_id: int,
    user_id: int,
    payload: TeamMemberUpsert,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> TeamMemberOut:
    """添加或更新团队成员角色。"""
    return await team_service.upsert_team_member(
        db,
        actor=current_user,
        team_id=team_id,
        target_user_id=user_id,
        role=payload.role,
        grant_missing_bank_viewer=payload.grant_missing_bank_viewer,
    )


@router.delete("/{team_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_team_member(
    *,
    db: deps.SessionDep,
    team_id: int,
    user_id: int,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Response:
    """移除团队成员。"""
    await team_service.remove_team_member(
        db, actor=current_user, team_id=team_id, target_user_id=user_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{team_id}/convert-standalone", response_model=TeamOut)
async def convert_legacy_team(
    *,
    db: deps.SessionDep,
    team_id: int,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> TeamOut:
    """将关联题库团队转为独立团队(复制当前题库成员并解绑 legacy_subject_id)。"""
    return await team_service.convert_legacy_team(db, actor=current_user, team_id=team_id)
