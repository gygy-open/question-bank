from datetime import datetime
from typing import Optional

from pydantic import BaseModel, field_validator


def _normalize_optional_key(value: Optional[str]) -> Optional[str]:
    """将空白字符串规范化为 None，便于前端清除自定义图标或色块后回退自动规则。"""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class SubjectBase(BaseModel):
    name: str
    slug: str
    description: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    required_review_count: int = 1

    @field_validator("icon", "color", mode="before")
    @classmethod
    def _clean_appearance(cls, v: Optional[str]) -> Optional[str]:
        return _normalize_optional_key(v)


class SubjectCreate(SubjectBase):
    # 允许前端省略或留空 slug，由后端自动生成唯一标识
    slug: Optional[str] = None


class SubjectUpdate(BaseModel):
    name: Optional[str] = None
    slug: Optional[str] = None
    description: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    required_review_count: Optional[int] = None

    @field_validator("icon", "color", mode="before")
    @classmethod
    def _clean_appearance(cls, v: Optional[str]) -> Optional[str]:
        return _normalize_optional_key(v)


class Subject(SubjectBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True
