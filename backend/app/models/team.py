"""团队与团队成员数据模型。

设计要点:
- Team 用于承载组稿和文件夹的团队归属与协作者授权主体。
- member_revision 在每次成员增删改时递增,用于并发场景下的受众版本校验。
- legacy_subject_id 非空表示由数据迁移生成的“题库共享团队”,其成员不单独存于
  team_members,而是由 subject_members(legacy_subject_id) 实时派生;执行“转为独立团队”
  后将成员复制到 team_members 并清空 legacy_subject_id。
"""
import enum
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from .base import Base


class TeamRole(str, enum.Enum):
    """团队角色:与题库角色(viewer/editor/manager)同构。"""

    VIEWER = "viewer"
    EDITOR = "editor"
    MANAGER = "manager"


class Team(Base):
    """团队表:用于共享组稿与文件夹。"""

    __tablename__ = "teams"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False, index=True)
    description = Column(String(500), nullable=True)

    # 成员变更时 +1,用于并发校验(W1-W3 事务串行与变更检测)。
    member_revision = Column(Integer, default=1, nullable=False)

    # 迁移生成的“题库共享团队”映射;普通团队为 NULL。
    legacy_subject_id = Column(
        Integer, ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True, unique=True
    )

    created_by = Column(Integer, ForeignKey("user.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    deleted_at = Column(DateTime, nullable=True, index=True)

    creator = relationship("User", foreign_keys=[created_by])
    legacy_subject = relationship("Subject", foreign_keys=[legacy_subject_id])
    members = relationship(
        "TeamMember", back_populates="team", cascade="all, delete-orphan", passive_deletes=True
    )


class TeamMember(Base):
    """团队成员关系表。role 存字符串(应用层校验 viewer/editor/manager)。"""

    __tablename__ = "team_members"

    id = Column(Integer, primary_key=True, index=True)
    team_id = Column(
        Integer, ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = Column(
        Integer, ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role = Column(String(20), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    team = relationship("Team", back_populates="members")
    user = relationship("User", back_populates="team_memberships")

    __table_args__ = (
        UniqueConstraint("team_id", "user_id", name="uq_team_members_team_user"),
    )
