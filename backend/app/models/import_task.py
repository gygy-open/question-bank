from sqlalchemy import Boolean, Column, Integer, String, DateTime, ForeignKey, Enum as SQLEnum, Text, false
from sqlalchemy.orm import relationship
from datetime import datetime
import enum
from .base import Base

class ImportTaskStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    # 抽取完成、结果已保存,等待用户审核后入库。
    REVIEW_READY = "review_ready"
    # AI 服务不可用(额度/鉴权/模型/不可达)时暂停,恢复后回到 PENDING。
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ImportPauseReason(str, enum.Enum):
    QUOTA = "quota"
    AUTH = "auth"
    MODEL = "model"
    UNAVAILABLE = "unavailable"


class ImportMethod(str, enum.Enum):
    AUTO = "auto"
    AI = "ai"
    STRUCTURED = "structured"


class CompositionImportState(str, enum.Enum):
    """稿件生成子状态。与 ImportTaskStatus 正交:题目入库成功即 COMPLETED,
    稿件是否生成单独表达,避免引入"部分完成"这类复合任务状态。"""

    NOT_REQUESTED = "not_requested"
    CREATED = "created"
    FAILED = "failed"


class ImportTask(Base):
    __tablename__ = 'import_tasks'
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey('user.id'), nullable=True)
    # 批量导入在创建时确定学科;抽取出的图片与题目都归属该学科。
    subject_id = Column(Integer, ForeignKey('subjects.id'), nullable=True)
    description = Column(String(255), nullable=True)
    source = Column(String(50), default="manual")
    
    file_path = Column(String(512), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_type = Column(String(20), nullable=False) # docx, markdown, archive, image, text, pdf
    mode = Column(String(20), default="extract") # extract, solve
    # 解析方式:auto / ai / structured;旧任务为空,按 ai 处理。
    method = Column(String(20), nullable=True)
    # 仅对 PDF 生效:强制按页转图走视觉模型识别,跳过本地文本层提取。
    force_vision = Column(Boolean, nullable=False, default=False, server_default=false())
    # 抽取后直接入库(跳过审核),即旧的批量导入行为。
    auto_commit = Column(Boolean, nullable=False, default=False, server_default=false())
    # 待审核的抽取结果(JSON)在内容寻址存储中的键。
    result_sha256 = Column(String(64), nullable=True)
    # 进度 JSON:{"stage": ..., "method": ...}。
    progress = Column(Text, nullable=True)
    paused_reason = Column(String(20), nullable=True)
    # 实际使用的 AI 服务商;不建外键,任务记录不能阻止删除服务商。
    provider_id = Column(Integer, nullable=True, index=True)
    # 创建任务时的界面语言;worker 没有请求头,靠它决定 AI 解析的输出语言。
    locale = Column(String(16), nullable=True)
    
    status = Column(SQLEnum(ImportTaskStatus, values_callable=lambda x: [e.value for e in x]), default=ImportTaskStatus.PENDING, index=True)
    error_message = Column(Text, nullable=True)
    result_summary = Column(Text, nullable=True) # JSON string of results

    # 上传文件内容的 SHA-256;仅用于"完全一致"的重复上传提示,不做近似查重。
    content_sha256 = Column(String(64), nullable=True, index=True)
    # 源文件在内容寻址存储中的键;有值时 file_path 仅为历史记录。
    source_sha256 = Column(String(64), nullable=True)
    # 整卷导入提交的幂等键;重放同一请求返回既有结果而非重复建题/建稿。
    idempotency_key = Column(String(64), nullable=True, unique=True)
    composition_state = Column(
        SQLEnum(CompositionImportState, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        default=CompositionImportState.NOT_REQUESTED,
        server_default=CompositionImportState.NOT_REQUESTED.value,
    )
    
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    user = relationship("User", back_populates="import_tasks")
    questions = relationship("Question", back_populates="import_task")
    # 反向导航:稿件侧持有 FK,此处按 source_import_task_id 关联(无循环外键)。
    compositions = relationship(
        "Composition",
        back_populates="source_import_task",
        foreign_keys="Composition.source_import_task_id",
    )
