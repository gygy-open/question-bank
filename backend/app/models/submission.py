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
    Boolean,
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
    # 查看与识别时顺时针旋转的角度(0 / 90 / 180 / 270),原图不变。
    rotation = Column(Integer, nullable=False, default=0, server_default="0")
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


class BatchStatus(str, enum.Enum):
    PROCESSING = "processing"  # PDF 正在拆页,整批只读
    DRAFT = "draft"            # 等待老师分份、认人、确认
    COMPLETED = "completed"
    FAILED = "failed"          # 原文件无法打开


class BatchError(str, enum.Enum):
    ENCRYPTED = "encrypted"
    DAMAGED = "damaged"
    EMPTY = "empty"
    TOO_MANY_PAGES = "too_many_pages"


class NamingStatus(str, enum.Enum):
    """AI 认名字的队列状态;为空表示没有发起过。"""
    PENDING = "pending"
    PROCESSING = "processing"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"


class AssignedBy(str, enum.Enum):
    TEACHER = "teacher"
    ORDER = "order"  # 按名单顺序预填
    AI = "ai"


class CaptureBatch(Base):
    """整叠收卷的暂存批次:确认前的页面不计入收卷,也不识别。"""
    __tablename__ = "capture_batches"

    id = Column(Integer, primary_key=True)
    session_id = Column(
        Integer, ForeignKey("assessment_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source = Column(String(16), nullable=False)
    status = Column(String(16), nullable=False, default=BatchStatus.DRAFT.value)
    capture_ticket_id = Column(
        Integer, ForeignKey("capture_tickets.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # 版面每次变化加一,修改与确认据此发现并发冲突。
    revision = Column(Integer, nullable=False, default=0)
    # 图片批次应有的页数;到齐或老师选择按现有页面继续后写 finished_at。PDF 在拆完时写。
    expected_pages = Column(Integer, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    source_sha256 = Column(String(64), nullable=True)
    source_name = Column(String(255), nullable=True)
    source_page_count = Column(Integer, nullable=True)
    source_done_pages = Column(Integer, nullable=False, default=0)
    claimed_at = Column(DateTime, nullable=True)
    error_code = Column(String(32), nullable=True)
    error_message = Column(Text, nullable=True)

    naming_status = Column(String(16), nullable=True)
    naming_paused_reason = Column(String(20), nullable=True)
    naming_error_code = Column(String(32), nullable=True)
    naming_error_message = Column(Text, nullable=True)
    naming_requested_by = Column(
        Integer, ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True
    )
    naming_locale = Column(String(16), nullable=True)
    naming_provider_id = Column(Integer, nullable=True)
    naming_claimed_at = Column(DateTime, nullable=True)
    naming_updated_at = Column(DateTime, nullable=True)

    created_by = Column(Integer, ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        CheckConstraint("source IN ('mobile', 'upload')", name="capture_batch_source_valid"),
        CheckConstraint(
            "status IN ('processing', 'draft', 'completed', 'failed')", name="capture_batch_status_valid"
        ),
        Index("ix_capture_batches_status", "status"),
        Index("ix_capture_batches_naming", "naming_status"),
    )


class CaptureBatchPage(Base):
    """暂存页。一份是从分隔页(starts_sheet)到下一个分隔页之前的全部页面。"""
    __tablename__ = "capture_batch_pages"

    id = Column(Integer, primary_key=True)
    batch_id = Column(
        Integer, ForeignKey("capture_batches.id", ondelete="CASCADE"), nullable=False
    )
    position = Column(Integer, nullable=False)
    # 原始顺序(上传前的排序或 PDF 页码),调整顺序不改变它。
    source_seq = Column(Integer, nullable=False)
    starts_sheet = Column(Boolean, nullable=False, default=False)
    # 归属只记在分隔页上。
    attempt_id = Column(
        Integer, ForeignKey("assessment_attempts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    assigned_by = Column(String(8), nullable=True)
    is_blank = Column(Boolean, nullable=False, default=False)
    excluded = Column(Boolean, nullable=False, default=False)
    rotation = Column(Integer, nullable=False, default=0)
    # 拆页失败的占位页没有图片。
    sha256 = Column(String(64), nullable=True, index=True)
    mime = Column(String(100), nullable=True)
    byte_size = Column(Integer, nullable=True)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    error_code = Column(String(32), nullable=True)
    client_upload_id = Column(String(64), nullable=False)
    confirmed_at = Column(DateTime, nullable=True)
    # AI 认名字读出的内容;ai_first_page 非空表示本页已读过。
    ai_name = Column(String(255), nullable=True)
    ai_student_no = Column(String(64), nullable=True)
    ai_first_page = Column(Boolean, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("batch_id", "client_upload_id", name="capture_page_client_upload"),
        CheckConstraint("position >= 0", name="capture_page_position_non_negative"),
        CheckConstraint("rotation IN (0, 90, 180, 270)", name="capture_page_rotation_valid"),
        Index("ix_capture_batch_pages_batch_pos", "batch_id", "position"),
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
