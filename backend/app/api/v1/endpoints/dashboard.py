from typing import Any, Literal

from fastapi import APIRouter, Depends, Query

from app import models
from app.api import deps
from app.core.permissions import Permission
from app.schemas.dashboard import DashboardContributors, DashboardHome, DashboardStats
from app.services import dashboard_service

router = APIRouter()


@router.get("/home", response_model=DashboardHome)
async def read_dashboard_home(
    db: deps.SessionDep,
    trend_scope: Literal["all", "mine"] = Query("all"),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    """跨题库个人工作台首页聚合数据，不依赖当前选中的题库。"""
    return await dashboard_service.get_dashboard_home(
        db, viewer=current_user, trend_scope=trend_scope
    )


@router.get("/stats", response_model=DashboardStats)
async def read_dashboard_stats(
    db: deps.SessionDep,
    subject_id: int,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    deps.require(current_user, Permission.VIEW_QUESTION, subject_id=subject_id)
    return await dashboard_service.get_dashboard_stats(db, subject_id=subject_id, viewer=current_user)


@router.get("/contributors", response_model=DashboardContributors)
async def read_dashboard_contributors(
    db: deps.SessionDep,
    subject_id: int,
    days: int = Query(30, ge=1, le=365),
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    deps.require(current_user, Permission.VIEW_QUESTION, subject_id=subject_id)
    return await dashboard_service.get_contributors(
        db, subject_id=subject_id, viewer=current_user, days=days
    )
