import re
import secrets
from typing import Any, List
from fastapi import APIRouter, Depends
from sqlalchemy import select
from app import crud, schemas, models
from app.api import deps
from app.crud import crud_user
from app.core.permissions import Permission
from app.core.api_errors import ApiError, ErrorCode

router = APIRouter()


def _slugify_name(name: str) -> str:
    """从题库名称提取 ASCII 标识片段；纯中文等无 ASCII 字符时返回空串交由兜底前缀生成。"""
    cleaned = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return cleaned[:48]


async def _ensure_unique_slug(db: deps.SessionDep, candidate: str) -> str:
    """确保 slug 在 subjects 表中唯一，冲突时追加短随机后缀。"""
    base = candidate or f"bank-{secrets.token_hex(3)}"
    slug = base
    for _ in range(10):
        exists = (
            await db.execute(select(models.Subject.id).where(models.Subject.slug == slug))
        ).scalar_one_or_none()
        if exists is None:
            return slug
        slug = f"{base[:40]}-{secrets.token_hex(2)}"
    return f"bank-{secrets.token_hex(4)}"

@router.get("", response_model=List[schemas.Subject])
async def read_subjects(
    db: deps.SessionDep,
    skip: int = 0,
    limit: int = 100,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    subjects = await crud.subject.get_multi(db, skip=skip, limit=limit)
    accessible = deps.permissions.accessible_subject_ids(current_user)
    if accessible is None:
        return subjects
    return [s for s in subjects if s.id in accessible]

@router.post("", response_model=schemas.Subject)
async def create_subject(
    *,
    db: deps.SessionDep,
    subject_in: schemas.SubjectCreate,
    current_user: models.User = Depends(deps.get_current_active_superuser),
) -> Any:
    raw_slug = (subject_in.slug or "").strip()
    resolved_slug = raw_slug or await _ensure_unique_slug(db, _slugify_name(subject_in.name))
    payload = subject_in.model_copy(update={"slug": resolved_slug})
    subject = await crud.subject.create(db=db, obj_in=payload, user_id=current_user.id)
    return subject

@router.put("/{id}", response_model=schemas.Subject)
async def update_subject(
    *,
    db: deps.SessionDep,
    id: int,
    subject_in: schemas.SubjectUpdate,
    current_user: models.User = Depends(deps.get_current_active_superuser),
) -> Any:
    subject = await crud.subject.get(db=db, id=id)
    if not subject:
        raise ApiError(404, ErrorCode.SUBJECT_NOT_FOUND, "Subject not found")
    subject = await crud.subject.update(db=db, db_obj=subject, obj_in=subject_in, user_id=current_user.id)
    return subject

@router.get("/{id}", response_model=schemas.Subject)
async def read_subject(
    *,
    db: deps.SessionDep,
    id: int,
) -> Any:
    subject = await crud.subject.get(db=db, id=id)
    if not subject:
        raise ApiError(404, ErrorCode.SUBJECT_NOT_FOUND, "Subject not found")
    return subject

@router.delete("/{id}", response_model=schemas.Subject)
async def delete_subject(
    *,
    db: deps.SessionDep,
    id: int,
    current_user: models.User = Depends(deps.get_current_active_superuser),
) -> Any:
    from sqlalchemy import select
    from app.models.composition import CompositionNode
    from app.models.stimulus import Stimulus
    from app.models.team import Team

    subject = await crud.subject.get(db=db, id=id)
    if not subject:
        raise ApiError(404, ErrorCode.SUBJECT_NOT_FOUND, "Subject not found")
    # 存在关联题库团队时拒绝删除，避免清空 legacy_subject_id 后团队成员瞬间归零。
    legacy_team = (
        await db.execute(
            select(Team.id).where(Team.legacy_subject_id == id, Team.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if legacy_team is not None:
        raise ApiError(
            409,
            ErrorCode.SUBJECT_HAS_LEGACY_TEAM,
            "Question bank still has a linked legacy team; convert it to a standalone team first",
        )
    # 组稿中的 question_group 节点通过 CHECK 约束强依赖 stimulus_id NOT NULL，不能在仍有引用时删除题库材料。
    stimulus_in_use = (
        await db.execute(
            select(CompositionNode.id)
            .join(Stimulus, CompositionNode.stimulus_id == Stimulus.id)
            .where(Stimulus.subject_id == id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if stimulus_in_use is not None:
        raise ApiError(
            409,
            ErrorCode.SUBJECT_STIMULUS_IN_USE,
            "Question bank still has materials referenced by compositions; remove those material groups from compositions first",
        )
    subject = await crud.subject.remove(db=db, id=id, user_id=current_user.id)
    return subject


def _member_out(m: models.SubjectMember) -> schemas.SubjectMemberOut:
    return schemas.SubjectMemberOut(
        id=m.id,
        user_id=m.user_id,
        subject_id=m.subject_id,
        role=m.role,
        username=m.user.username if m.user else None,
        full_name=m.user.full_name if m.user else None,
    )


@router.get("/{subject_id}/members", response_model=List[schemas.SubjectMemberOut])
async def list_subject_members(
    *,
    db: deps.SessionDep,
    subject_id: int,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    deps.require(current_user, Permission.MANAGE_MEMBERS, subject_id=subject_id)
    members = await crud.subject_member.list_by_subject(db, subject_id=subject_id)
    return [_member_out(m) for m in members]


@router.put("/{subject_id}/members/{user_id}", response_model=schemas.SubjectMemberOut)
async def set_subject_member(
    *,
    db: deps.SessionDep,
    subject_id: int,
    user_id: int,
    body: schemas.SubjectMemberSetRole,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    deps.require(current_user, Permission.MANAGE_MEMBERS, subject_id=subject_id)
    subject = await crud.subject.get(db=db, id=subject_id)
    if not subject:
        raise ApiError(404, ErrorCode.SUBJECT_NOT_FOUND, "Subject not found")
    target = await crud_user.user.get(db, id=user_id)
    if not target:
        raise ApiError(404, ErrorCode.AUTH_USER_NOT_FOUND, "User not found")
    # W3: 若该题库存在关联题库团队，给题库加成员等价于给该团队加成员。
    from app.services import composition_authz

    await composition_authz.check_w3_for_subject_member(
        db, actor=current_user, subject_id=subject_id, target_user_id=user_id
    )
    await crud.subject_member.set_role(
        db, user_id=user_id, subject_id=subject_id, role=body.role
    )
    member = await crud.subject_member.get(db, user_id=user_id, subject_id=subject_id)
    return _member_out(member)


@router.delete("/{subject_id}/members/{user_id}")
async def remove_subject_member(
    *,
    db: deps.SessionDep,
    subject_id: int,
    user_id: int,
    current_user: models.User = Depends(deps.get_current_active_user),
) -> Any:
    deps.require(current_user, Permission.MANAGE_MEMBERS, subject_id=subject_id)
    ok = await crud.subject_member.remove_member(db, user_id=user_id, subject_id=subject_id)
    if not ok:
        raise ApiError(404, ErrorCode.SUBJECT_MEMBER_NOT_FOUND, "Member not found")
    return {"ok": True}
