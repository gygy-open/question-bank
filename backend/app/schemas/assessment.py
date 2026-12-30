"""通用评测 (Assessment) 域 Pydantic schemas。

覆盖:名册、评测身份/版本、投放 session(含场景 purpose 与 settings)、追加式评分、
gradebook / 统计 / 分班对比、错题本与学生个人学情。
服务层多数返回 dict 投影(避免异步惰性加载),故这些 schema 直接对 dict 校验。

归属:名册与评测资源归属个人或团队空间(owner_type + owner_id),不再挂题库。
"""
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, List, Literal, Optional

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.models.assessment import AttendanceStatus

# 投放场景取值(与 models.assessment.AssessmentPurpose 一致)。
PurposeLiteral = Literal["exam", "homework"]


# --------------------------------------------------------------------------- #
# 投放 settings(强类型,禁止未声明的键)
# --------------------------------------------------------------------------- #
class AssessmentSessionSettings(BaseModel):
    """投放行为设置。前三项只控制错题本(订正清单)的沉淀,不影响成绩册与任何学情统计。

    - record_mistakes:本任务是否沉淀错题(默认开启);
    - mistake_threshold:单题得分率**低于**该值才记为错题,(0, 1],默认 1(未满分即记);
    - mistake_excluded_item_keys:不计入错题本的条目 item_key(如作文、开放探究题);
    - ai_grading:收卷后是否自动交给 AI 给出建议分。照片会发送给所配置的 AI 服务商,默认关闭。
    后续新增行为项一律以字段形式加入本模型。
    """

    model_config = ConfigDict(extra="forbid")

    record_mistakes: bool = True
    mistake_threshold: Decimal = Field(default=Decimal("1"), gt=Decimal("0"), le=Decimal("1"))
    mistake_excluded_item_keys: List[str] = Field(default_factory=list)
    ai_grading: bool = False


class AssessmentSessionSettingsPatch(BaseModel):
    """settings 的局部覆盖:未提供的字段沿用 purpose 预设或当前值。"""

    model_config = ConfigDict(extra="forbid")

    record_mistakes: Optional[bool] = None
    mistake_threshold: Optional[Decimal] = Field(default=None, gt=Decimal("0"), le=Decimal("1"))
    mistake_excluded_item_keys: Optional[List[str]] = None
    ai_grading: Optional[bool] = None


# --------------------------------------------------------------------------- #
# 学生 / 班级名册
# --------------------------------------------------------------------------- #
class StudentCreateRequest(BaseModel):
    student_no: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    user_id: Optional[int] = None


class StudentUpdateRequest(BaseModel):
    student_no: Optional[str] = Field(default=None, min_length=1, max_length=64)
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)


class ClassroomBrief(BaseModel):
    id: int
    name: str


class StudentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_type: str
    owner_id: int
    user_id: Optional[int] = None
    student_no: str
    name: str


class StudentBatchCreateRequest(BaseModel):
    """批量导入/粘贴名单:已存在的学号复用原档案(不报错),可选一并加入某个班级。"""

    students: List[StudentCreateRequest] = Field(min_length=1, max_length=500)
    classroom_id: Optional[int] = None


class StudentBatchResult(BaseModel):
    created_count: int
    existing_count: int
    items: List[StudentRead] = Field(default_factory=list)


class StudentListItem(StudentRead):
    # 学生所在的全部班级(可同时在行政班、走班等多个班);空列表即“未分班”。
    classrooms: List[ClassroomBrief] = Field(default_factory=list)


class StudentPage(BaseModel):
    items: List[StudentListItem]
    total: int
    page: int
    page_size: int


class ClassroomCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class ClassroomUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class ClassroomRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_type: str
    owner_id: int
    name: str
    member_count: int = 0


class ClassroomStudentsAddRequest(BaseModel):
    student_ids: List[int] = Field(min_length=1, max_length=500)


# --------------------------------------------------------------------------- #
# 评测身份 / 版本
# --------------------------------------------------------------------------- #
class AudienceRequest(BaseModel):
    """多态受众:班级 + 指定学生;服务端按 student_id 去重并冻结分组。"""

    purpose: PurposeLiteral = "exam"
    classroom_ids: List[int] = Field(default_factory=list)
    student_ids: List[int] = Field(default_factory=list)
    session_name: Optional[str] = Field(default=None, max_length=255)
    settings: Optional[AssessmentSessionSettingsPatch] = None


QuestionLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)]


class AssessmentCreateRequest(AudienceRequest):
    """一键布置:同时创建 Assessment + v1 + 首次投放。owner 为 'me' 或 'team:{id}'。

    题目来源二选一:composition_version_id(稿件定稿),或 question_labels(题目在练习册、黑板等处,
    只提供编号,如 ["1", "2(1)", "2(2)"],之后只记对错)。
    """

    owner: str = "me"
    title: str = Field(min_length=1, max_length=255)
    composition_version_id: Optional[int] = None
    question_labels: Optional[List[QuestionLabel]] = Field(default=None, min_length=1, max_length=200)
    # 只用于 question_labels:给全部题目标注的知识点。
    knowledge_point_ids: List[int] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _exactly_one_source(self) -> "AssessmentCreateRequest":
        if (self.composition_version_id is None) == (self.question_labels is None):
            raise ValueError("composition_version_id and question_labels are mutually exclusive")
        if self.question_labels and len(set(self.question_labels)) != len(self.question_labels):
            raise ValueError("question_labels must be unique")
        return self


class SessionCreateRequest(AudienceRequest):
    """复用同一份定稿再布置(其他班级 / 补考学生)。"""


class ItemKnowledgePointsRequest(BaseModel):
    """设置若干题目的知识点(整体替换);留空表示清除标注,恢复为所关联题目的知识点。"""

    item_ids: List[int] = Field(min_length=1, max_length=200)
    knowledge_point_ids: List[int] = Field(default_factory=list, max_length=20)


class SessionSettingsUpdateRequest(BaseModel):
    """修改投放 settings;错题相关设置仅在未开始批改时可改。"""

    settings: AssessmentSessionSettingsPatch


class AssignmentPreviewItem(BaseModel):
    """布置弹窗“更多设置”中的逐题清单。"""

    item_key: str
    position: int
    item_type: str
    max_score: Decimal
    source_question_id: Optional[int] = None
    tag_names: List[str] = Field(default_factory=list)
    # 默认是否计入错题本(带“作文/写作”标签的题默认不计入)。
    default_record_mistake: bool = True


class AssignmentPreview(BaseModel):
    composition_version_id: int
    composition_id: int
    composition_title: str
    version_no: int
    total_score: Decimal
    item_count: int
    items: List[AssignmentPreviewItem] = Field(default_factory=list)


class AssessmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_type: str
    owner_id: int
    title: str
    description: Optional[str] = None
    status: str
    created_at: datetime
    updated_at: datetime


class AssessmentVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    assessment_id: int
    version_no: int
    composition_version_id: Optional[int] = None
    source_type: str
    total_score: Optional[Decimal] = None
    item_count: Optional[int] = None
    created_at: datetime


class AssessmentItemRead(BaseModel):
    """公开条目投影:不含私有 scoring_spec。"""
    id: int
    item_key: str
    position: int
    # 没有题目内容的作业:老师填写的编号,如“2(1)”。
    label: Optional[str] = None
    item_type: str
    # 题干纯文本摘要(来自冻结快照),用于成绩册表头提示与统计列表。
    stem_preview: str = ""
    max_score: Decimal
    parent_item_id: Optional[int] = None
    source_question_id: Optional[int] = None
    source_question_revision: Optional[int] = None


class AssessmentDetail(AssessmentRead):
    versions: List[AssessmentVersionRead] = Field(default_factory=list)
    current_items: List[AssessmentItemRead] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# 投放 session
# --------------------------------------------------------------------------- #
class AttemptSummary(BaseModel):
    attempt_id: int
    attempt_no: int
    mode: str
    status: str
    revision: int
    total_score: Optional[Decimal] = None
    max_score: Optional[Decimal] = None
    answered_count: int
    graded_count: int


class ParticipationRead(BaseModel):
    id: int
    participant_key: str
    student_id: Optional[int] = None
    user_id: Optional[int] = None
    display_name: Optional[str] = None
    identifier: Optional[str] = None
    attendance_status: str
    status: str
    source_classroom_id: Optional[int] = None
    group_label: Optional[str] = None
    attempts: List[AttemptSummary] = Field(default_factory=list)


class SessionComposition(BaseModel):
    """布置时引用的稿件定稿,供查看与下载原卷;标题取定稿时的快照。"""

    id: int
    title: str
    version_no: int


class SessionAiProgress(BaseModel):
    """开启 AI 阅卷的作业的识别进度:前四项为答卷数,后两项为未打分的题数。"""

    queued: int = 0
    processing: int = 0
    paused: int = 0
    failed: int = 0
    confirmable_count: int = 0
    review_count: int = 0


class AttendanceUpdateRequest(BaseModel):
    attendance_status: AttendanceStatus


class AttendanceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    attendance_status: str


class GradingItemRead(BaseModel):
    """批改用的完整题目(含答案),仅返回给有录分权限的人。"""

    item_id: int
    content: Optional[Any] = None
    options: Optional[List[Any]] = None
    answer: Optional[Any] = None
    analysis: Optional[Any] = None
    stimulus: Optional[Any] = None


class SessionRead(BaseModel):
    id: int
    assessment_id: int
    assessment_title: Optional[str] = None
    version_id: int
    # 稿件彻底删除后为空。
    composition: Optional[SessionComposition] = None
    owner_type: str
    owner_id: int
    purpose: str
    name: str
    delivery_status: str
    grading_status: str
    revision: int
    settings: AssessmentSessionSettings
    # 受众摘要:如“高一(1)班 等 2 个班 + 3 名学生”;由前端按字段自行本地化渲染。
    group_labels: List[str] = Field(default_factory=list)
    ungrouped_count: int = 0
    participant_count: int = 0
    # 应评人数:不含缺席、请假与已退出的学生。
    gradable_participant_count: int = 0
    graded_participant_count: int = 0
    # 未开启 AI 阅卷或已完成批改时为空。
    ai_progress: Optional[SessionAiProgress] = None
    # 还没核对完的整叠答卷数。
    pending_stacks: int = 0
    created_at: datetime
    updated_at: datetime


class SessionDetail(BaseModel):
    id: int
    assessment_id: int
    assessment_title: Optional[str] = None
    version_id: int
    version_no: int
    composition_version_id: Optional[int] = None
    # 稿件彻底删除后为空。
    composition: Optional[SessionComposition] = None
    owner_type: str
    owner_id: int
    purpose: str
    settings: AssessmentSessionSettings
    group_labels: List[str] = Field(default_factory=list)
    name: str
    delivery_status: str
    grading_status: str
    opens_at: Optional[datetime] = None
    closes_at: Optional[datetime] = None
    attempt_limit: Optional[int] = None
    revision: int
    created_at: datetime
    updated_at: datetime
    total_score: Optional[Decimal] = None
    item_count: Optional[int] = None
    items: List[AssessmentItemRead] = Field(default_factory=list)
    participants: List[ParticipationRead] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# 追加式评分
# --------------------------------------------------------------------------- #
class GradeItemInput(BaseModel):
    item_id: int
    score: Optional[Decimal] = None
    outcome: Optional[str] = None
    grading_method: Optional[str] = None
    feedback: Optional[Any] = None


class GradeAppendRequest(BaseModel):
    """按 attempt 追加评分;expected_revision 乐观锁,batch_id 幂等重试键。"""
    expected_revision: int
    batch_id: Optional[str] = Field(default=None, max_length=64)
    items: List[GradeItemInput] = Field(default_factory=list)

    @field_validator("items")
    @classmethod
    def _non_empty(cls, v: List[GradeItemInput]) -> List[GradeItemInput]:
        if not v:
            raise ValueError("至少需要一条评分项")
        return v


class AttemptGradeRow(BaseModel):
    item_id: int
    item_key: str
    max_score: Decimal
    response_id: Optional[int] = None
    score: Optional[Decimal] = None
    outcome: Optional[str] = None
    grade_revision: int
    status: str


class AttemptGradeResult(BaseModel):
    attempt_id: int
    participation_id: int
    attempt_no: int
    status: str
    revision: int
    total_score: Optional[Decimal] = None
    max_score: Optional[Decimal] = None
    answered_count: int
    graded_count: int
    grades: List[AttemptGradeRow] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# gradebook / 统计
# --------------------------------------------------------------------------- #
class GradebookScore(BaseModel):
    item_id: int
    score: Optional[Decimal] = None
    outcome: Optional[str] = None


class GradebookRow(BaseModel):
    participation_id: int
    participant_key: str
    display_name: Optional[str] = None
    identifier: Optional[str] = None
    group_label: Optional[str] = None
    attendance_status: str
    participation_status: str
    attempt_id: Optional[int] = None
    attempt_revision: int
    attempt_status: Optional[str] = None
    total_score: Optional[Decimal] = None
    graded_count: int
    scores: List[GradebookScore] = Field(default_factory=list)


class GradebookRead(BaseModel):
    session_id: int
    grading_status: str
    delivery_status: str
    revision: int
    total_score: Optional[Decimal] = None
    item_count: int
    items: List[AssessmentItemRead] = Field(default_factory=list)
    participants: List[GradebookRow] = Field(default_factory=list)
    page: int
    page_size: int
    total: int
    group_labels: List[str] = Field(default_factory=list)


class ItemStatistic(BaseModel):
    item_id: int
    item_key: str
    position: int
    label: Optional[str] = None
    item_type: str = ""
    stem_preview: str = ""
    max_score: Decimal
    graded_count: int
    average_score: Optional[Decimal] = None
    min_score: Optional[Decimal] = None
    max_score_awarded: Optional[Decimal] = None
    full_marks_count: int
    incorrect_count: int = 0
    # 失分率:未拿满分的比例(相对已评分作答);无评分时为 None。
    error_rate: Optional[Decimal] = None


class ItemStatisticsRead(BaseModel):
    session_id: int
    grading_status: str
    participation_count: int
    items: List[ItemStatistic] = Field(default_factory=list)


class KnowledgePointStatistic(BaseModel):
    """单个知识点在当前场次下的学情聚合指标。"""
    knowledge_point_id: int
    name: str
    slug: str
    subject_id: int
    parent_id: Optional[int] = None
    question_count: int
    item_ids: List[int] = Field(default_factory=list)
    source_question_ids: List[int] = Field(default_factory=list)
    graded_instances: int
    earned_score: Decimal
    possible_score: Decimal
    # 得分率 = earned_score / possible_score;无有效评分时为 None。
    score_rate: Optional[Decimal] = None
    full_marks_instances: int
    incorrect_instances: int
    # 失分率 = (graded_instances - full_marks_instances) / graded_instances。
    error_rate: Optional[Decimal] = None


class GroupComparison(BaseModel):
    """多班联考时单个分组(班级)的横向对比指标;group_label 为 None 表示“未分班”。"""

    group_label: Optional[str] = None
    participant_count: int
    graded_count: int
    # 已完整评分参与者的平均总分 / 平均得分率 / 满分率;无评分时为 None。
    average_score: Optional[Decimal] = None
    average_rate: Optional[Decimal] = None
    full_marks_rate: Optional[Decimal] = None


class KnowledgePointStatisticsRead(BaseModel):
    session_id: int
    grading_status: str
    participation_count: int
    untagged_item_count: int
    knowledge_points: List[KnowledgePointStatistic] = Field(default_factory=list)
    # 多班联考(>1 个分组)时返回各班对比;单班/个人任务为空。
    group_comparisons: List[GroupComparison] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# 学生个人错题本
# --------------------------------------------------------------------------- #
class StudentMistakeRead(BaseModel):
    id: int
    # 题目所属题库(跨题库错题本按此筛选/分组)。
    subject_id: Optional[int] = None
    student_id: int
    question_id: int
    status: str
    mistake_count: int
    last_session_id: Optional[int] = None
    last_session_name: Optional[str] = None
    last_score: Optional[Decimal] = None
    last_max_score: Optional[Decimal] = None
    last_mistake_at: datetime
    mastered_at: Optional[datetime] = None
    notes: Optional[str] = None
    q_type: Optional[str] = None
    difficulty: Optional[int] = None
    stem_preview: str = ""
    knowledge_point_names: List[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class StudentMistakePage(BaseModel):
    items: List[StudentMistakeRead] = Field(default_factory=list)
    # 因查看者无对应题库权限而隐藏的错题数(仅计数,不返回明细)。
    hidden_count: int = 0


class StudentMistakeUpdateRequest(BaseModel):
    status: Optional[str] = Field(default=None, pattern="^(active|practicing|mastered)$")
    notes: Optional[str] = Field(default=None, max_length=2000)


# --------------------------------------------------------------------------- #
# 一键生成巩固/变式卷
# --------------------------------------------------------------------------- #
class RemedialCompositionRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=255)
    # 仅对场次巩固卷生效:只按某个班级(group_label)的薄弱点出卷;ungrouped=True 表示“未分班”。
    group_label: Optional[str] = Field(default=None, max_length=255)
    ungrouped: bool = False
    max_questions: int = Field(default=10, ge=1, le=50)
    score_rate_threshold: Decimal = Field(
        default=Decimal("0.8"), ge=Decimal("0"), le=Decimal("1")
    )
    knowledge_point_ids: Optional[List[int]] = None
    include_variants: bool = True
    include_originals: Optional[bool] = None


class RemedialCompositionResult(BaseModel):
    composition_id: int
    title: str
    question_count: int
    variant_count: int
    kp_supplement_count: int
    original_count: int
    owner_type: str
    owner_id: int
    edit_path: str


# --------------------------------------------------------------------------- #
# 学生个人学情(跨场次聚合,全部条目计入,不受错题本设置影响)
# --------------------------------------------------------------------------- #
class ProfileKnowledgePoint(BaseModel):
    knowledge_point_id: int
    name: str
    subject_id: int
    item_count: int
    earned_score: Decimal
    possible_score: Decimal
    score_rate: Optional[Decimal] = None
    # 最近一次涉及该知识点的场次得分率(看趋势)。
    latest_score_rate: Optional[Decimal] = None


class ProfileSessionPoint(BaseModel):
    session_id: int
    session_name: str
    purpose: str
    created_at: datetime
    earned_score: Decimal
    possible_score: Decimal
    score_rate: Optional[Decimal] = None


class ProfileItemTypeStat(BaseModel):
    item_type: str
    item_count: int
    earned_score: Decimal
    possible_score: Decimal
    score_rate: Optional[Decimal] = None


class ProfileFreeResponsePoint(BaseModel):
    """解答题(如作文)逐次得分率曲线上的一个点。"""

    session_id: int
    session_name: str
    created_at: datetime
    item_key: str
    position: int
    score: Decimal
    max_score: Decimal
    score_rate: Decimal


class StudentLearningProfile(BaseModel):
    student_id: int
    session_count: int
    knowledge_points: List[ProfileKnowledgePoint] = Field(default_factory=list)
    sessions: List[ProfileSessionPoint] = Field(default_factory=list)
    items_by_type: List[ProfileItemTypeStat] = Field(default_factory=list)
    free_response_trend: List[ProfileFreeResponsePoint] = Field(default_factory=list)
    hidden_count: int = 0


# --------------------------------------------------------------------------- #
# 成绩册 Excel 导入
# --------------------------------------------------------------------------- #
class ScoreImportError(BaseModel):
    """单行级别的导入错误(可聚合)。"""
    row: int
    field: str
    message: str


class ScoreImportPreview(BaseModel):
    session_id: int
    valid: bool
    total_rows: int
    changed_rows: int
    changed_scores: int
    unchanged_rows: int
    errors: List[ScoreImportError] = Field(default_factory=list)


class ScoreImportResult(BaseModel):
    session_id: int
    batch_id: Optional[str] = None
    changed_rows: int
    changed_scores: int
    unchanged_rows: int
    applied_attempts: int
    # 幂等重放命中(相同 batch_id + 同文件)时为 True,表示未再次写库。
    replayed: bool = False
