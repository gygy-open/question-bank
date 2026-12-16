"""团队与团队成员 Pydantic Schema。"""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

TeamRoleLiteral = Literal["viewer", "editor", "manager"]


class TeamCreate(BaseModel):
    """创建团队请求体。"""

    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=500)


class TeamUpdate(BaseModel):
    """更新团队请求体。"""

    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=500)


class TeamMemberUpsert(BaseModel):
    """添加或更新团队成员角色请求体。"""

    role: TeamRoleLiteral
    # W3 快捷修复开关:当操作人对缺失题库均拥有 manager 权限时,允许同一事务内补授 viewer 角色。
    grant_missing_bank_viewer: bool = False


class TeamMemberOut(BaseModel):
    """团队成员响应项。"""

    user_id: int
    username: str
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    is_active: bool = True
    role: TeamRoleLiteral
    created_at: Optional[datetime] = None


class TeamOut(BaseModel):
    """团队响应项。"""

    id: int
    name: str
    description: Optional[str] = None
    member_revision: int
    legacy_subject_id: Optional[int] = None
    legacy_subject_name: Optional[str] = None
    is_legacy: bool = False
    my_role: Optional[TeamRoleLiteral] = None
    member_count: int = 0
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime
