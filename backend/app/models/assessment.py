"""通用评测 (Assessment) 领域模型。

设计要点(与已确认 ADR 对齐):

身份 / 版本 / 条目
- **Assessment** 是可编辑身份:owner(owner_type + owner_id)/title/description/status + 审计。它本身不含题目,
  题目冻结在不可变的 AssessmentVersion 上。
- **AssessmentVersion** 不可变:(assessment_id, version_no) 唯一;当前版本按 version_no
  查询(不放 current_version_id 以免循环 FK)。可空 composition_version_id 记录 provenance,
  source_type 为字符串、source_ref 为 JSON,可携带 snapshot / total_score / item_count。
- **AssessmentItem** 归属 version:item_key/position/可空 parent_item_id;自有 item_type/
  max_score;source_question_id(SET NULL)/source_question_revision/source_node_id 仅作
  provenance,不作为运行时依赖;prompt_snapshot / response_spec / scoring_spec(私有)/
  metadata_snapshot 均为 JSON。

投放 / 参与 / 作答 / 评分
- **AssessmentSession** 绑定一个 version:owner/purpose/name、delivery_status(draft/open/closed)、
  grading_status(not_started/in_progress/finalized)、opens/closes、attempt_limit/settings/
  revision/archive/审计。线下默认 closed + not_started。purpose(exam/homework)
  只是场景标签,行为差异全部由 settings(AssessmentSessionSettings 校验)承载。
- **AssessmentParticipation** 归属 session:participant_key、student_id(SET NULL)/user_id
  (SET NULL)/external_ref/display_name/identifier、attendance_status、status、metadata;
  source_classroom_id(SET NULL)+ group_label 冻结投放时的班级分组,用于多班对比;
  unique(session, participant_key)。
- **AssessmentAttempt** 只经 participation 推导 session(不冗余 session_id):attempt_no/mode/
  status/revision/total_score/max_score/answered_count/graded_count/时间戳/metadata;
  unique(participation, attempt_no)。
- **AssessmentResponse**:unique(attempt, item);answer_payload(JSON,可空;结构见
  services/student_answers.py)/schema_version/status/时间戳/revision。线下录分允许懒建空 Response。
- **ResponseGrade** 追加式:每次改分新增一行(不 UPDATE 历史);(response_id, revision) 唯一;
  status/outcome/score/max_score/grading_method/grader/scoring_details/feedback/graded_at/
  supersedes_grade_id。
- **AssessmentEvent** 通用追加审计:按 session 作用域,batch_id 幂等。

金额/分值一律用 Numeric(6, 2)(Decimal),不用 Float,避免二进制浮点误差。

归属空间
- 名册(Student/Classroom)、Assessment、AssessmentSession 不再挂在题库(subject)下,
  而是与组稿一致地归属个人或团队空间:owner_type ∈ {user, team} + owner_id(无 DB 外键,
  存在性与删除约束由服务层保证,见 assessment_authz / team_service.delete_team)。
- StudentMistake 跟随学生归属,一个学生跨题库共用一份错题本;按题库筛选时 join questions。

学习记录(docs/specs/learning-architecture.md)
- **LearningRecord** 由成绩推导,一条已评分的作答对应一条;学情与错题本只读它,不直接查询成绩表。
- **StudentMistake** 只保存人为决定的掌握状态与备注,错误次数、最近得分由学习记录推导。
- 条目的题目关联(source_question_id)与知识点是标注,可以事后修改,不属于冻结内容。
"""
import enum
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    ColumnElement,
    and_,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .base import Base

# BigInteger 供 MySQL 大容量自增 PK;SQLite 退化为 INTEGER 以保留 rowid 自增语义。
_BigIntPK = BigInteger().with_variant(Integer(), "sqlite")

# 分值统一精度:最多 6 位、2 位小数(0.00 ~ 9999.99)。
SCORE_PRECISION = 6
SCORE_SCALE = 2


def _score_col(*, nullable: bool) -> Column:
    return Column(Numeric(SCORE_PRECISION, SCORE_SCALE), nullable=nullable)


@dataclass(frozen=True)
class OwnerRef:
    """教学闭环资源的归属空间值对象(owner_type ∈ {user, team} + owner_id)。

    crud / service / authz 统一用它做空间作用域过滤,替代原先的 subject_id。
    """

    owner_type: str
    owner_id: int

    @classmethod
    def of(cls, entity: Any) -> "OwnerRef":
        """从带 owner_type/owner_id 列的实体(学生/班级/评测/投放)构造。"""
        return cls(owner_type=entity.owner_type, owner_id=int(entity.owner_id))

    def matches(self, entity: Any) -> bool:
        """实体是否属于本空间。"""
        return (
            entity is not None
            and entity.owner_type == self.owner_type
            and int(entity.owner_id) == self.owner_id
        )

    def clause(self, model: Any) -> ColumnElement[bool]:
        """生成 `model.owner_type == ... AND model.owner_id == ...` 过滤条件。"""
        return and_(model.owner_type == self.owner_type, model.owner_id == self.owner_id)


# --------------------------------------------------------------------------- #
# 枚举(以 value 持久化为字符串,DB 侧不建 native ENUM 以便 MySQL/SQLite 一致)
# --------------------------------------------------------------------------- #
class AssessmentStatus(str, enum.Enum):
    """评测身份生命周期。"""
    ACTIVE = "active"
    ARCHIVED = "archived"


class DeliveryStatus(str, enum.Enum):
    """投放状态。线下默认 closed。"""
    DRAFT = "draft"
    OPEN = "open"
    CLOSED = "closed"


class GradingStatus(str, enum.Enum):
    """评分状态。线下默认 not_started;finalized 之后只读。"""
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    FINALIZED = "finalized"


class AttendanceStatus(str, enum.Enum):
    PRESENT = "present"
    ABSENT = "absent"
    EXCUSED = "excused"
    NOT_SUBMITTED = "not_submitted"  # 参加了但没交,与缺席分开统计


class ParticipationStatus(str, enum.Enum):
    INVITED = "invited"
    ACTIVE = "active"
    COMPLETED = "completed"
    WITHDRAWN = "withdrawn"


class AttemptMode(str, enum.Enum):
    OFFLINE = "offline"
    ONLINE = "online"


class AttemptStatus(str, enum.Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    GRADING = "grading"
    GRADED = "graded"
    VOID = "void"


class ResponseStatus(str, enum.Enum):
    UNANSWERED = "unanswered"
    ANSWERED = "answered"
    OMITTED = "omitted"


class GradeStatus(str, enum.Enum):
    PENDING = "pending"
    GRADED = "graded"
    INVALIDATED = "invalidated"


class GradeOutcome(str, enum.Enum):
    CORRECT = "correct"
    PARTIAL = "partial"
    INCORRECT = "incorrect"
    UNSCORED = "unscored"


class GradingMethod(str, enum.Enum):
    MANUAL = "manual"
    IMPORTED = "imported"
    AUTOMATIC = "automatic"
    EXTERNAL = "external"


class AssessmentPurpose(str, enum.Enum):
    """投放场景:同一套表与状态机,仅默认 settings 不同。"""
    EXAM = "exam"            # 考试
    HOMEWORK = "homework"    # 作业


class MistakeStatus(str, enum.Enum):
    """学生错题掌握状态。"""
    ACTIVE = "active"          # 待巩固
    PRACTICING = "practicing"  # 巩固中
    MASTERED = "mastered"      # 已掌握


# --------------------------------------------------------------------------- #
# 名册(保留既有表与行为)
# --------------------------------------------------------------------------- #
class Student(Base):
    """学生档案:独立于系统用户(user_id 可空),按个人/团队空间隔离。"""
    __tablename__ = "students"

    id = Column(Integer, primary_key=True, index=True)
    # 多态归属:owner_type 为 user 或 team;owner_id 无 DB 外键,由服务层保证存在性。
    owner_type = Column(String(20), nullable=False)
    owner_id = Column(Integer, nullable=False)
    user_id = Column(Integer, ForeignKey("user.id"), nullable=True, index=True)
    student_no = Column(String(64), nullable=False)
    name = Column(String(255), nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    created_by = Column(Integer, ForeignKey("user.id"), nullable=True)
    updated_by = Column(Integer, ForeignKey("user.id"), nullable=True)

    user = relationship("User", foreign_keys=[user_id])
    creator = relationship("User", foreign_keys=[created_by])
    updater = relationship("User", foreign_keys=[updated_by])

    __table_args__ = (
        UniqueConstraint("owner_type", "owner_id", "student_no", name="student_no_per_owner"),
        UniqueConstraint("owner_type", "owner_id", "user_id", name="student_user_per_owner"),
        CheckConstraint("owner_type IN ('user', 'team')", name="student_owner_type_valid"),
        Index("ix_students_owner", "owner_type", "owner_id"),
    )


class Classroom(Base):
    """班级/群组:空间内的学生集合(行政班、走班、培优组均可),与学生多对多。"""
    __tablename__ = "classrooms"

    id = Column(Integer, primary_key=True, index=True)
    owner_type = Column(String(20), nullable=False)
    owner_id = Column(Integer, nullable=False)
    name = Column(String(255), nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    created_by = Column(Integer, ForeignKey("user.id"), nullable=True)
    updated_by = Column(Integer, ForeignKey("user.id"), nullable=True)

    creator = relationship("User", foreign_keys=[created_by])
    updater = relationship("User", foreign_keys=[updated_by])
    members = relationship(
        "ClassroomStudent",
        back_populates="classroom",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("owner_type", "owner_id", "name", name="classroom_name_per_owner"),
        CheckConstraint("owner_type IN ('user', 'team')", name="classroom_owner_type_valid"),
        Index("ix_classrooms_owner", "owner_type", "owner_id"),
    )


class ClassroomStudent(Base):
    """班级-学生成员关系。"""
    __tablename__ = "classroom_students"

    id = Column(Integer, primary_key=True, index=True)
    classroom_id = Column(
        Integer, ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id = Column(
        Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    classroom = relationship("Classroom", back_populates="members")
    student = relationship("Student")

    __table_args__ = (
        UniqueConstraint("classroom_id", "student_id", name="student_per_classroom"),
    )


# --------------------------------------------------------------------------- #
# 评测身份 / 版本 / 条目
# --------------------------------------------------------------------------- #
class Assessment(Base):
    """可编辑的评测身份;题目冻结在不可变的 AssessmentVersion 上。"""
    __tablename__ = "assessments"

    id = Column(Integer, primary_key=True, index=True)
    owner_type = Column(String(20), nullable=False)
    owner_id = Column(Integer, nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default=AssessmentStatus.ACTIVE.value)
    revision = Column(Integer, nullable=False, default=1)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    created_by = Column(Integer, ForeignKey("user.id"), nullable=True)
    updated_by = Column(Integer, ForeignKey("user.id"), nullable=True)

    creator = relationship("User", foreign_keys=[created_by])
    updater = relationship("User", foreign_keys=[updated_by])

    versions = relationship(
        "AssessmentVersion",
        back_populates="assessment",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AssessmentVersion.version_no",
    )

    __table_args__ = (
        CheckConstraint("revision >= 1", name="assessment_revision_positive"),
        CheckConstraint(
            "status IN ('active', 'archived')", name="assessment_status_valid"
        ),
        CheckConstraint("owner_type IN ('user', 'team')", name="assessment_owner_type_valid"),
        Index("ix_assessments_owner_status", "owner_type", "owner_id", "status"),
    )


class AssessmentVersion(Base):
    """评测的不可变版本:题目条目冻结于此,provenance 可空。"""
    __tablename__ = "assessment_versions"

    id = Column(Integer, primary_key=True, index=True)
    assessment_id = Column(
        Integer, ForeignKey("assessments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_no = Column(Integer, nullable=False)
    # provenance:可空,不作为运行时依赖(来源被删也不影响冻结投影)。
    composition_version_id = Column(
        Integer,
        ForeignKey("composition_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_type = Column(String(32), nullable=False)
    source_ref = Column(JSON, nullable=True)
    snapshot = Column(JSON, nullable=False)
    total_score = _score_col(nullable=False)
    item_count = Column(Integer, nullable=False)
    schema_version = Column(Integer, nullable=False, default=1)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    created_by = Column(Integer, ForeignKey("user.id"), nullable=True)

    assessment = relationship("Assessment", back_populates="versions")
    composition_version = relationship("CompositionVersion")
    creator = relationship("User", foreign_keys=[created_by])
    items = relationship(
        "AssessmentItem",
        back_populates="version",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AssessmentItem.position",
    )
    sessions = relationship(
        "AssessmentSession",
        back_populates="version",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("assessment_id", "version_no", name="assessment_version_no"),
        CheckConstraint("version_no >= 1", name="assessment_version_no_positive"),
        CheckConstraint("total_score > 0", name="assessment_version_total_positive"),
        CheckConstraint("item_count > 0", name="assessment_version_item_count_positive"),
        CheckConstraint(
            "schema_version >= 1", name="assessment_version_schema_version_positive"
        ),
    )


# 只记对错、没有题目内容的条目类型(不建题库的作业);满分固定为 1,半对记 0.5。
MARK_ITEM_TYPE = "mark"


# 条目自己标注的知识点:没有标注时沿用所关联题目的知识点。
assessment_item_knowledge_points = Table(
    "assessment_item_knowledge_points",
    Base.metadata,
    Column(
        "item_id",
        Integer,
        ForeignKey("assessment_items.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "knowledge_point_id",
        Integer,
        ForeignKey("knowledge_points.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    ),
)


class AssessmentItem(Base):
    """归属 version 的可评分条目;来源指针仅作 provenance,不作运行时依赖。"""
    __tablename__ = "assessment_items"

    id = Column(Integer, primary_key=True, index=True)
    version_id = Column(
        Integer, ForeignKey("assessment_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_key = Column(String(64), nullable=False)
    position = Column(Integer, nullable=False)
    # 自引用父指针:嵌套条目;来源版本整体删除时随 version 级联。
    parent_item_id = Column(
        Integer, ForeignKey("assessment_items.id", ondelete="SET NULL"), nullable=True
    )

    item_type = Column(String(64), nullable=False)
    max_score = _score_col(nullable=False)

    # provenance(不作运行时依赖):
    source_question_id = Column(
        Integer, ForeignKey("questions.id", ondelete="SET NULL"), nullable=True
    )
    source_question_revision = Column(Integer, nullable=True)
    source_node_id = Column(String(36), nullable=True)

    prompt_snapshot = Column(JSON, nullable=False)
    response_spec = Column(JSON, nullable=False)
    # 私有:评分标准不进普通 DTO。
    scoring_spec = Column(JSON, nullable=False)
    metadata_snapshot = Column(JSON, nullable=True)
    schema_version = Column(Integer, nullable=False, default=1)

    version = relationship("AssessmentVersion", back_populates="items")
    source_question = relationship("Question")
    parent = relationship("AssessmentItem", remote_side=[id])

    __table_args__ = (
        UniqueConstraint("version_id", "item_key", name="item_key_per_version"),
        CheckConstraint("max_score > 0", name="assessment_item_max_score_positive"),
        CheckConstraint("position >= 0", name="assessment_item_position_non_negative"),
        CheckConstraint(
            "schema_version >= 1", name="assessment_item_schema_version_positive"
        ),
        Index("ix_assessment_items_version_pos", "version_id", "position"),
    )


# --------------------------------------------------------------------------- #
# 投放 / 参与 / 作答 / 评分
# --------------------------------------------------------------------------- #
class AssessmentAttachment(Base):
    """作业的题目原件(练习册照片、PDF 的一页),供批改时对照,以及从中挑题存进题库。

    挂在 Assessment 上,同一份作业再布置给其他班级时共用。与答卷照片一样直接引用内容寻址存储,
    不登记为 MediaAsset:读取权限按作业所属空间判定,而不是按题库。
    """
    __tablename__ = "assessment_attachments"

    id = Column(Integer, primary_key=True, index=True)
    assessment_id = Column(
        Integer, ForeignKey("assessments.id", ondelete="CASCADE"), nullable=False
    )
    position = Column(Integer, nullable=False)
    # 上传时的文件名;PDF 拆出的各页同名。
    filename = Column(String(255), nullable=False)
    sha256 = Column(String(64), nullable=False, index=True)
    mime = Column(String(100), nullable=False)
    byte_size = Column(Integer, nullable=False)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    uploaded_by = Column(Integer, ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("ix_assessment_attachments_assessment_pos", "assessment_id", "position"),
    )


class AssessmentSession(Base):
    """一次投放:绑定不可变 version,携带投放/评分状态机。"""
    __tablename__ = "assessment_sessions"

    id = Column(Integer, primary_key=True, index=True)
    version_id = Column(
        Integer, ForeignKey("assessment_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # 与所属 Assessment 同一空间(服务层保证),冗余存放便于按空间列表/筛选。
    owner_type = Column(String(20), nullable=False)
    owner_id = Column(Integer, nullable=False)
    # 场景标签:exam/homework;行为差异由 settings 承载。
    purpose = Column(String(20), nullable=False, default=AssessmentPurpose.EXAM.value)
    name = Column(String(255), nullable=False)

    delivery_status = Column(String(20), nullable=False, default=DeliveryStatus.CLOSED.value)
    grading_status = Column(String(20), nullable=False, default=GradingStatus.NOT_STARTED.value)
    opens_at = Column(DateTime, nullable=True)
    closes_at = Column(DateTime, nullable=True)
    attempt_limit = Column(Integer, nullable=True)
    settings = Column(JSON, nullable=True)
    revision = Column(Integer, nullable=False, default=1)
    archived_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    created_by = Column(Integer, ForeignKey("user.id"), nullable=True)
    updated_by = Column(Integer, ForeignKey("user.id"), nullable=True)

    version = relationship("AssessmentVersion", back_populates="sessions")
    creator = relationship("User", foreign_keys=[created_by])
    updater = relationship("User", foreign_keys=[updated_by])

    participations = relationship(
        "AssessmentParticipation",
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AssessmentParticipation.id",
    )
    events = relationship(
        "AssessmentEvent",
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AssessmentEvent.id",
    )

    __table_args__ = (
        CheckConstraint("revision >= 1", name="assessment_session_revision_positive"),
        CheckConstraint(
            "attempt_limit IS NULL OR attempt_limit >= 1", name="assessment_session_attempt_limit_positive"
        ),
        CheckConstraint(
            "delivery_status IN ('draft', 'open', 'closed')",
            name="assessment_session_delivery_status_valid",
        ),
        CheckConstraint(
            "grading_status IN ('not_started', 'in_progress', 'finalized')",
            name="assessment_session_grading_status_valid",
        ),
        CheckConstraint(
            "purpose IN ('exam', 'homework')",
            name="assessment_session_purpose_valid",
        ),
        CheckConstraint(
            "owner_type IN ('user', 'team')", name="assessment_session_owner_type_valid"
        ),
        Index(
            "ix_assessment_sessions_owner_grading", "owner_type", "owner_id", "grading_status"
        ),
        Index("ix_assessment_sessions_owner_purpose", "owner_type", "owner_id", "purpose"),
    )


class AssessmentParticipation(Base):
    """归属 session 的参与者(冻结显示名/标识),名册指针 SET NULL 保留冻结快照。"""
    __tablename__ = "assessment_participations"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer, ForeignKey("assessment_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    participant_key = Column(String(64), nullable=False)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="SET NULL"), nullable=True)
    user_id = Column(Integer, ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    external_ref = Column(String(128), nullable=True)
    display_name = Column(String(255), nullable=True)
    identifier = Column(String(128), nullable=True)
    attendance_status = Column(String(20), nullable=False, default=AttendanceStatus.PRESENT.value)
    status = Column(String(20), nullable=False, default=ParticipationStatus.ACTIVE.value)
    # 投放时的分组快照:来源班级指针(班级删除后置空)+ 冻结的班级名(用于多班筛选/对比)。
    # 仅通过 student_ids 单独加入的学生两者均为 NULL(前端显示为“未分班”)。
    source_classroom_id = Column(
        Integer, ForeignKey("classrooms.id", ondelete="SET NULL"), nullable=True
    )
    group_label = Column(String(255), nullable=True)
    # 属性避开 Base.metadata 命名冲突;DB 列名为 metadata。
    participant_metadata = Column("metadata", JSON, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    session = relationship("AssessmentSession", back_populates="participations")
    student = relationship("Student")
    user = relationship("User", foreign_keys=[user_id])
    source_classroom = relationship("Classroom")
    attempts = relationship(
        "AssessmentAttempt",
        back_populates="participation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AssessmentAttempt.attempt_no",
    )

    __table_args__ = (
        UniqueConstraint("session_id", "participant_key", name="participant_key_per_session"),
        CheckConstraint(
            "attendance_status IN ('present', 'absent', 'excused', 'not_submitted')",
            name="assessment_participation_attendance_valid",
        ),
        CheckConstraint(
            "status IN ('invited', 'active', 'completed', 'withdrawn')",
            name="assessment_participation_status_valid",
        ),
        Index("ix_assessment_participations_session", "session_id", "id"),
        Index("ix_assessment_participations_session_group", "session_id", "group_label"),
    )


class AssessmentAttempt(Base):
    """一次作答:仅经 participation 推导 session(不冗余 session_id)。"""
    __tablename__ = "assessment_attempts"

    id = Column(Integer, primary_key=True, index=True)
    participation_id = Column(
        Integer,
        ForeignKey("assessment_participations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    attempt_no = Column(Integer, nullable=False)
    mode = Column(String(16), nullable=False, default=AttemptMode.OFFLINE.value)
    status = Column(String(20), nullable=False, default=AttemptStatus.NOT_STARTED.value)
    revision = Column(Integer, nullable=False, default=1)
    total_score = _score_col(nullable=True)
    max_score = _score_col(nullable=True)
    answered_count = Column(Integer, nullable=False, default=0)
    graded_count = Column(Integer, nullable=False, default=0)

    started_at = Column(DateTime, nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    graded_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    attempt_metadata = Column("metadata", JSON, nullable=True)

    participation = relationship("AssessmentParticipation", back_populates="attempts")
    responses = relationship(
        "AssessmentResponse",
        back_populates="attempt",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("participation_id", "attempt_no", name="attempt_no_per_participation"),
        CheckConstraint("revision >= 1", name="assessment_attempt_revision_positive"),
        CheckConstraint("attempt_no >= 1", name="assessment_attempt_no_positive"),
        CheckConstraint(
            "answered_count >= 0", name="assessment_attempt_answered_count_non_negative"
        ),
        CheckConstraint(
            "graded_count >= 0", name="assessment_attempt_graded_count_non_negative"
        ),
        CheckConstraint(
            "total_score IS NULL OR total_score >= 0",
            name="assessment_attempt_total_non_negative",
        ),
        CheckConstraint(
            "max_score IS NULL OR max_score >= 0",
            name="assessment_attempt_max_non_negative",
        ),
        CheckConstraint(
            "mode IN ('offline', 'online')", name="assessment_attempt_mode_valid"
        ),
        CheckConstraint(
            "status IN ('not_started', 'in_progress', 'submitted', 'grading', 'graded', 'void')",
            name="assessment_attempt_status_valid",
        ),
        Index("ix_assessment_attempts_participation", "participation_id", "attempt_no"),
    )


class AssessmentResponse(Base):
    """一个 attempt 对一个 item 的作答(线下可懒建空作答)。"""
    __tablename__ = "assessment_responses"

    id = Column(Integer, primary_key=True, index=True)
    attempt_id = Column(
        Integer, ForeignKey("assessment_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_id = Column(
        Integer, ForeignKey("assessment_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    answer_payload = Column(JSON, nullable=True)
    schema_version = Column(Integer, nullable=False, default=1)
    status = Column(String(20), nullable=False, default=ResponseStatus.UNANSWERED.value)
    revision = Column(Integer, nullable=False, default=1)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    attempt = relationship("AssessmentAttempt", back_populates="responses")
    item = relationship("AssessmentItem")
    grades = relationship(
        "ResponseGrade",
        back_populates="response",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ResponseGrade.revision",
    )

    # 跨版本一致性(response.item 必属 attempt 所在 session.version)不再冗余 version_id 字段，
    # 而是由唯一写入的 assessment_service 在录分时校验。
    __table_args__ = (
        UniqueConstraint("attempt_id", "item_id", name="response_per_attempt_item"),
        CheckConstraint("revision >= 1", name="assessment_response_revision_positive"),
        CheckConstraint(
            "schema_version >= 1", name="assessment_response_schema_version_positive"
        ),
        CheckConstraint(
            "status IN ('unanswered', 'answered', 'omitted')",
            name="assessment_response_status_valid",
        ),
    )


class ResponseGrade(Base):
    """追加式评分记录:每次改分新增一行,不 UPDATE 历史。"""
    __tablename__ = "response_grades"

    id = Column(_BigIntPK, primary_key=True)
    response_id = Column(
        Integer, ForeignKey("assessment_responses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision = Column(Integer, nullable=False)
    status = Column(String(20), nullable=False, default=GradeStatus.GRADED.value)
    outcome = Column(String(20), nullable=True)
    score = _score_col(nullable=True)
    max_score = _score_col(nullable=False)
    grading_method = Column(String(20), nullable=False, default=GradingMethod.MANUAL.value)
    grader_id = Column(Integer, ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    scoring_details = Column(JSON, nullable=True)
    feedback = Column(JSON, nullable=True)
    graded_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    supersedes_grade_id = Column(
        _BigIntPK, ForeignKey("response_grades.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    response = relationship("AssessmentResponse", back_populates="grades")
    grader = relationship("User", foreign_keys=[grader_id])
    supersedes = relationship("ResponseGrade", remote_side=[id])

    __table_args__ = (
        UniqueConstraint("response_id", "revision", name="grade_revision_per_response"),
        CheckConstraint("revision >= 1", name="response_grade_revision_positive"),
        CheckConstraint("score IS NULL OR score >= 0", name="response_grade_score_non_negative"),
        CheckConstraint("max_score >= 0", name="response_grade_max_score_non_negative"),
        CheckConstraint(
            "score IS NULL OR score <= max_score", name="response_grade_score_le_max"
        ),
        CheckConstraint(
            "status IN ('pending', 'graded', 'invalidated')",
            name="response_grade_status_valid",
        ),
        CheckConstraint(
            "outcome IS NULL OR outcome IN ('correct', 'partial', 'incorrect', 'unscored')",
            name="response_grade_outcome_valid",
        ),
        CheckConstraint(
            "grading_method IN ('manual', 'imported', 'automatic', 'external')",
            name="response_grade_method_valid",
        ),
        Index("ix_response_grades_response_rev", "response_id", "revision"),
    )


class AssessmentEvent(Base):
    """评测时间线事件,追加式审计,按 session 作用域,batch_id 幂等。"""
    __tablename__ = "assessment_events"

    id = Column(_BigIntPK, primary_key=True)
    session_id = Column(
        Integer, ForeignKey("assessment_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type = Column(String(50), nullable=False)
    target_type = Column(String(50), nullable=True)
    target_id = Column(String(64), nullable=True)
    summary = Column(String(255), nullable=False)
    payload = Column(JSON, nullable=True)
    batch_id = Column(String(64), nullable=True)

    actor_id = Column(Integer, ForeignKey("user.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    session = relationship("AssessmentSession", back_populates="events")
    actor = relationship("User", foreign_keys=[actor_id])

    __table_args__ = (
        UniqueConstraint("session_id", "batch_id", name="assessment_event_batch_per_session"),
        Index("ix_assessment_events_session", "session_id", "id"),
        Index("ix_assessment_events_actor_created", "actor_id", "created_at"),
    )


class LearningRecord(Base):
    """学习记录:学生在一道题上的结果,由成绩推导,可随时重建,不单独编辑。

    只为计入统计的学生(未缺席、请假、未交、退出)且已有分数的条目保存。
    """
    __tablename__ = "learning_records"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(
        Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    response_id = Column(
        Integer, ForeignKey("assessment_responses.id", ondelete="CASCADE"), nullable=False
    )
    session_id = Column(
        Integer, ForeignKey("assessment_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_id = Column(
        Integer, ForeignKey("assessment_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # 随条目的题目关联更新;没有关联题库题目时为空。
    question_id = Column(
        Integer, ForeignKey("questions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    score = _score_col(nullable=False)
    max_score = _score_col(nullable=False)
    is_mistake = Column(Boolean, nullable=False, default=False)
    grading_method = Column(String(20), nullable=False)
    # 首次得分的时间,改分时不变;用于判断“标为已掌握之后是否又做错”。
    recorded_at = Column(DateTime, nullable=False)

    student = relationship("Student")
    session = relationship("AssessmentSession")
    item = relationship("AssessmentItem")

    __table_args__ = (
        UniqueConstraint("response_id", name="learning_record_per_response"),
        CheckConstraint("score >= 0", name="learning_record_score_non_negative"),
        CheckConstraint("max_score > 0", name="learning_record_max_score_positive"),
        Index("ix_learning_records_student_question", "student_id", "question_id"),
    )


class StudentMistake(Base):
    """错题本条目:只保存掌握状态与备注,次数与最近得分由 LearningRecord 推导。

    条目不随改分删除:更正为做对后只是不再列出,备注得以保留。
    """
    __tablename__ = "student_mistakes"

    id = Column(Integer, primary_key=True, index=True)
    # 不再挂题库:错题本跟随学生(学生属于空间),跨题库共用;按题库筛选时 join questions。
    student_id = Column(
        Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id = Column(
        Integer, ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status = Column(String(20), nullable=False, default=MistakeStatus.ACTIVE.value)
    # 最近一次人为修改状态的时间;此后又做错时,状态按“未掌握”显示。
    status_changed_at = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    student = relationship("Student")
    question = relationship("Question")

    __table_args__ = (
        UniqueConstraint("student_id", "question_id", name="uq_student_mistake_per_question"),
        CheckConstraint(
            "status IN ('active', 'practicing', 'mastered')",
            name="student_mistake_status_valid",
        ),
    )
