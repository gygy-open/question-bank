"""答卷采集与 AI 阅卷模型(设计见 docs/specs/assessment-grading.md §3.2)。

- **CaptureTicket**:手机扫码收卷用的一次性凭证。只存哈希,明文仅在创建时返回一次;
  作用域限定在一份作业 / 考试,不等同于登录令牌。
- **SubmissionPage**:一页答卷照片,归属到某名学生的一次作答(attempt)。图片直接引用
  内容寻址存储(sha256),不登记为 MediaAsset:后者按题库 / 上传者判权,同团队老师会看不到。
  存储回收依赖 media_gc._referenced_hashes 收集本表的 sha256。
- **RecognitionTask**:一名学生全部答卷页的一次识别,由 worker 的独立循环处理。
- **GradeSuggestion**:识别得到的逐题建议分。建议不是成绩:老师确认时才追加 ResponseGrade,
  识别出的作答同时写入 AssessmentResponse.answer_payload,成为正式作答。
"""
import enum
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)

from .base import Base

# 与 assessment.py 一致:MySQL 用 BIGINT 自增,SQLite 退化为 INTEGER。
_BigIntPK = BigInteger().with_variant(Integer(), "sqlite")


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


class RecognitionStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    PAUSED = "paused"        # 模型服务不可用,恢复后自动继续
    COMPLETED = "completed"
    FAILED = "failed"        # 仅这份答卷失败,可重新识别
    CANCELLED = "cancelled"  # 答卷页已变动或重新识别,本次结果作废


class RecognitionError(str, enum.Enum):
    """单份答卷识别失败的原因;界面据此说明该重拍、重试还是人工打分。"""
    PHOTO_MISSING = "photo_missing"  # 答卷照片已不在存储中
    TOO_LONG = "too_long"            # 超出模型的输出上限
    BAD_OUTPUT = "bad_output"        # 模型返回的内容无法解析
    REJECTED = "rejected"            # AI 服务拒绝了这次请求(图片、内容等)
    UNKNOWN = "unknown"


class SuggestionMethod(str, enum.Enum):
    RULE = "rule"  # 程序比对标准答案
    AI = "ai"      # 模型给分


class SuggestionStatus(str, enum.Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"      # 老师按建议分给分
    MODIFIED = "modified"      # 老师给了不同的分
    SUPERSEDED = "superseded"  # 答卷页变动或重新识别后作废


class ReviewReason(str, enum.Enum):
    """建议需要老师单独处理、不参与一键确认的原因。"""
    BLANK = "blank"                    # 没找到作答:可能没写,也可能漏拍
    UNREADABLE = "unreadable"          # 看不清或无法判断选了哪项
    LOW_CONFIDENCE = "low_confidence"  # 模型把握不大
    MISMATCH = "mismatch"              # 填空与标准答案对不上,可能是等价写法
    NO_ANSWER = "no_answer"            # 题目没有标准答案
    NO_SCORE = "no_score"              # 模型没有给出有效分数


class RecognitionTask(Base):
    """识别任务队列;同一作答只有最近一条未取消的任务有效。"""
    __tablename__ = "recognition_tasks"

    id = Column(Integer, primary_key=True)
    session_id = Column(
        Integer, ForeignKey("assessment_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt_id = Column(
        Integer, ForeignKey("assessment_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # 入队时答卷页集合的指纹,用于判断是否需要重新识别。
    pages_hash = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False, default=RecognitionStatus.PENDING.value)
    # 取值见 ImportPauseReason,与导入队列共用同一套 AI 错误分类。
    paused_reason = Column(String(20), nullable=True)
    # 仅失败时有值,见 RecognitionError;原始错误另存 error_message 供排查,不返回界面。
    error_code = Column(String(32), nullable=True)
    error_message = Column(Text, nullable=True)
    # 软引用:服务商删除不影响历史任务。
    provider_id = Column(Integer, nullable=True, index=True)
    model_name = Column(String(100), nullable=True)
    # 按该用户的 AI 配置解析模型;用户删除后回落全局模型。
    requested_by = Column(Integer, ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True)
    locale = Column(String(16), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'paused', 'completed', 'failed', 'cancelled')",
            name="recognition_task_status_valid",
        ),
        Index("ix_recognition_tasks_status_created", "status", "created_at"),
    )


class GradeSuggestion(Base):
    """一道题的建议分。"""
    __tablename__ = "grade_suggestions"

    id = Column(_BigIntPK, primary_key=True)
    task_id = Column(
        Integer, ForeignKey("recognition_tasks.id", ondelete="CASCADE"), nullable=False
    )
    attempt_id = Column(
        Integer, ForeignKey("assessment_attempts.id", ondelete="CASCADE"), nullable=False
    )
    item_id = Column(
        Integer, ForeignKey("assessment_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recognized_answer = Column(Text, nullable=True)
    # 结构化的识别结果(state / choices / parts / text),确认成绩时转为正式作答;早期记录为空。
    reading = Column(JSON, nullable=True)
    method = Column(String(16), nullable=False)
    score = Column(Numeric(6, 2), nullable=True)
    max_score = Column(Numeric(6, 2), nullable=False)
    rationale = Column(Text, nullable=True)
    confidence = Column(String(10), nullable=False)
    # 非空表示需要老师单独处理,取值见 ReviewReason。
    review_reason = Column(String(20), nullable=True)
    status = Column(String(16), nullable=False, default=SuggestionStatus.PENDING.value)
    grade_id = Column(
        _BigIntPK, ForeignKey("response_grades.id", ondelete="SET NULL"), nullable=True, index=True
    )
    resolved_by = Column(Integer, ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True)
    resolved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("task_id", "item_id", name="suggestion_per_task_item"),
        CheckConstraint("method IN ('rule', 'ai')", name="grade_suggestion_method_valid"),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'modified', 'superseded')",
            name="grade_suggestion_status_valid",
        ),
        CheckConstraint(
            "score IS NULL OR (score >= 0 AND score <= max_score)",
            name="grade_suggestion_score_in_range",
        ),
        Index("ix_grade_suggestions_attempt_status", "attempt_id", "status"),
    )
