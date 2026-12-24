"""答卷采集模型:收卷凭证与答卷页(设计见 docs/specs/assessment-grading.md §3.2)。

- **CaptureTicket**:手机扫码收卷用的一次性凭证。只存哈希,明文仅在创建时返回一次;
  作用域限定在一份作业 / 考试,不等同于登录令牌。
- **SubmissionPage**:一页答卷照片,归属到某名学生的一次作答(attempt)。图片直接引用
  内容寻址存储(sha256),不登记为 MediaAsset:后者按题库 / 上传者判权,同团队老师会看不到。
  存储回收依赖 media_gc._referenced_hashes 收集本表的 sha256。
"""
import enum
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)

from .base import Base


class SubmissionSource(str, enum.Enum):
    """答卷页来源;下游批改不关心来源,仅用于追溯。"""
    MOBILE = "mobile"  # 手机扫码拍照
    UPLOAD = "upload"  # 老师在电脑上补传


class CaptureTicket(Base):
    """收卷凭证:有效期内可撤销,创建者即手机端操作的审计身份。"""
    __tablename__ = "capture_tickets"

    id = Column(Integer, primary_key=True)
    session_id = Column(
        Integer, ForeignKey("assessment_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash = Column(String(64), nullable=False)
    # 创建者被删除后凭证没有可用的操作身份,随之失效。
    created_by = Column(Integer, ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("token_hash", name="capture_ticket_token_hash"),)


class SubmissionPage(Base):
    """一页答卷照片。"""
    __tablename__ = "submission_pages"

    id = Column(Integer, primary_key=True)
    attempt_id = Column(
        Integer, ForeignKey("assessment_attempts.id", ondelete="CASCADE"), nullable=False
    )
    # 仅用于展示顺序,允许不连续。
    position = Column(Integer, nullable=False)
    source = Column(String(16), nullable=False)
    sha256 = Column(String(64), nullable=False, index=True)
    mime = Column(String(100), nullable=False)
    byte_size = Column(Integer, nullable=False)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    # 客户端为每张照片生成的标识,弱网重试时据此去重。
    client_upload_id = Column(String(64), nullable=False)
    capture_ticket_id = Column(
        Integer, ForeignKey("capture_tickets.id", ondelete="SET NULL"), nullable=True, index=True
    )
    uploaded_by = Column(Integer, ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("attempt_id", "client_upload_id", name="submission_page_client_upload"),
        CheckConstraint("position >= 0", name="submission_page_position_non_negative"),
        CheckConstraint("source IN ('mobile', 'upload')", name="submission_page_source_valid"),
        Index("ix_submission_pages_attempt_pos", "attempt_id", "position"),
    )
