// 教学闭环(名册 / 任务 / 成绩 / 学情)前端契约。
//
// 与后端 app/schemas/assessment.py 对齐。资源归属个人或团队空间(owner_type + owner_id),
// 与题库无关;空间在请求里用 SpaceKey(`me` | `team:{id}`)表示。注意:后端分值/得分是 Decimal,
// 经 FastAPI(jsonable_encoder)序列化为 JSON **字符串**(如 "40.00")。
// 因此读取投影里的分值一律为 string;写入时后端 Decimal 兼容 number 或 string。

import type { AnswerSpec, OptionSpec } from '@/types/question'
import type { RichDoc } from '@/types/richContent'

/** 空间键:个人空间 `me`,团队空间 `team:{id}`。 */
export type SpaceKey = 'me' | `team:${number}`

/** 归属类型(与组稿一致)。 */
export type OwnerType = 'user' | 'team'

/** 投放场景:考试 / 作业 / 练习。 */
export type AssessmentPurpose = 'exam' | 'homework'

/**
 * 投放 settings(强类型,后端 extra=forbid)。本轮三项只控制错题本沉淀,
 * 不影响成绩册与任何学情统计。mistake_threshold 为 (0, 1] 的十进制字符串。
 */
export interface AssessmentSessionSettings {
  record_mistakes: boolean
  mistake_threshold: string
  mistake_excluded_item_keys: string[]
  /** 收卷后是否自动交给 AI 给出建议分。 */
  ai_grading: boolean
}

/** settings 局部覆盖:未提供的字段沿用 purpose 预设或当前值。 */
export interface AssessmentSessionSettingsPatch {
  record_mistakes?: boolean
  mistake_threshold?: number | string
  mistake_excluded_item_keys?: string[]
  ai_grading?: boolean
}

/** 评测身份生命周期。 */
export type AssessmentStatus = 'active' | 'archived'

/** 投放状态。线下默认 closed。 */
export type DeliveryStatus = 'draft' | 'open' | 'closed'

/** 评分状态。finalized 之后只读。 */
export type GradingStatus = 'not_started' | 'in_progress' | 'finalized'

/** 参与者出勤状态。 */
export type AttendanceStatus = 'present' | 'absent' | 'excused' | 'not_submitted'

/** 参与状态。 */
export type ParticipationStatus = 'invited' | 'active' | 'completed' | 'withdrawn'

/** attempt 投放模式。 */
export type AttemptMode = 'offline' | 'online'

/** attempt 状态。 */
export type AttemptStatus =
  | 'not_started'
  | 'in_progress'
  | 'submitted'
  | 'grading'
  | 'graded'
  | 'void'

/** 评分结果分类。 */
export type GradeOutcome = 'correct' | 'partial' | 'incorrect' | 'unscored'

/** 评分方式。 */
export type GradingMethod = 'manual' | 'imported' | 'automatic'

/** 读取投影里的分值(后端 Decimal 序列化为字符串)。 */
export type ScoreValue = string

/** 写入分值:后端 Decimal 兼容 number / string;null 表示清除该题得分。 */
export type ScoreInput = number | string | null

// --------------------------------------------------------------------------- //
// 学生 / 班级名册
// --------------------------------------------------------------------------- //
export interface Student {
  id: number
  owner_type: OwnerType
  owner_id: number
  user_id: number | null
  student_no: string
  name: string
}

/** 学生列表项:附带所在的全部班级,空数组即“未分班”。 */
export interface StudentListItem extends Student {
  classrooms: Array<{ id: number; name: string }>
}

export interface Classroom {
  id: number
  owner_type: OwnerType
  owner_id: number
  name: string
  member_count: number
}

export interface StudentCreateRequest {
  student_no: string
  name: string
  user_id?: number | null
}

export interface StudentUpdateRequest {
  student_no?: string
  name?: string
}

export interface StudentBatchCreateRequest {
  students: Array<{ student_no: string; name: string }>
  classroom_id?: number | null
}

export interface StudentBatchResult {
  created_count: number
  existing_count: number
  items: Student[]
}

export interface StudentPage {
  items: StudentListItem[]
  total: number
  page: number
  page_size: number
}

export interface ClassroomCreateRequest {
  name: string
}

// --------------------------------------------------------------------------- //
// 评测身份 / 版本 / 条目
// --------------------------------------------------------------------------- //
export interface Assessment {
  id: number
  owner_type: OwnerType
  owner_id: number
  title: string
  description: string | null
  status: AssessmentStatus | string
  created_at: string
  updated_at: string
}

export interface AssessmentVersion {
  id: number
  assessment_id: number
  version_no: number
  composition_version_id: number | null
  source_type: string
  total_score: ScoreValue | null
  item_count: number | null
  created_at: string
}

/** 公开条目投影:不含私有 scoring_spec。 */
export interface AssessmentItem {
  id: number
  item_key: string
  position: number
  /** 老师填写的题目编号;从稿件布置的没有,按顺序显示。 */
  label: string | null
  item_type: string
  /** 题干纯文本摘要(来自冻结快照)。 */
  stem_preview: string
  max_score: ScoreValue
  parent_item_id: number | null
  source_question_id: number | null
  source_question_revision: number | null
}

export interface AssessmentDetail extends Assessment {
  versions: AssessmentVersion[]
  current_items: AssessmentItem[]
}

/** 多态受众 + 场景设置(一键布置与再布置共用)。 */
export interface AudienceRequest {
  purpose?: AssessmentPurpose
  classroom_ids?: number[]
  student_ids?: number[]
  session_name?: string | null
  settings?: AssessmentSessionSettingsPatch | null
}

/** 一键布置:同时创建评测 + v1 + 首次投放。 */
export interface AssessmentCreateRequest extends AudienceRequest {
  owner: SpaceKey
  title: string
  /** 题目来源二选一:稿件定稿,或只有编号(题目在练习册、黑板等处)。 */
  composition_version_id?: number
  question_labels?: string[]
  /** 只用于 question_labels:给全部题目标注的知识点。 */
  knowledge_point_ids?: number[]
}

/** 复用同一份定稿再布置。 */
export type SessionCreateRequest = AudienceRequest

export interface AssignmentPreviewItem {
  item_key: string
  position: number
  item_type: string
  max_score: ScoreValue
  source_question_id: number | null
  tag_names: string[]
  /** 默认是否计入错题本(带“作文 / 写作”标签的题默认不计入)。 */
  default_record_mistake: boolean
}

export interface AssignmentPreview {
  composition_version_id: number
  composition_id: number
  composition_title: string
  version_no: number
  total_score: ScoreValue
  item_count: number
  items: AssignmentPreviewItem[]
}

// --------------------------------------------------------------------------- //
// 投放 session / 参与 / attempt
// --------------------------------------------------------------------------- //
export interface AttemptSummary {
  attempt_id: number
  attempt_no: number
  mode: AttemptMode | string
  status: AttemptStatus | string
  revision: number
  total_score: ScoreValue | null
  max_score: ScoreValue | null
  answered_count: number
  graded_count: number
}

export interface Participation {
  id: number
  participant_key: string
  student_id: number | null
  user_id: number | null
  display_name: string | null
  identifier: string | null
  attendance_status: AttendanceStatus | string
  status: ParticipationStatus | string
  /** 投放时冻结的来源班级(班级删除后为 null)与班级名;单独加入的学生两者均为 null。 */
  source_classroom_id: number | null
  group_label: string | null
  attempts: AttemptSummary[]
}

/** 布置时引用的稿件定稿;稿件彻底删除后为 null。 */
export interface SessionComposition {
  id: number
  title: string
  version_no: number
}

/** 开启 AI 阅卷的作业的识别进度:前四项为答卷数,后两项为未打分的题数。 */
export interface SessionAiProgress {
  queued: number
  processing: number
  paused: number
  failed: number
  confirmable_count: number
  review_count: number
}

/** 批改用的完整题目(含答案与解析),均为布置时冻结的内容。 */
export interface GradingItem {
  item_id: number
  content: RichDoc
  options: OptionSpec[] | null
  answer: AnswerSpec | null
  analysis: RichDoc
  /** 题组的共享材料。 */
  stimulus: RichDoc
}

export interface Session {
  id: number
  assessment_id: number
  assessment_title: string | null
  version_id: number
  composition: SessionComposition | null
  owner_type: OwnerType
  owner_id: number
  purpose: AssessmentPurpose
  name: string
  delivery_status: DeliveryStatus | string
  grading_status: GradingStatus | string
  revision: number
  settings: AssessmentSessionSettings
  /** 受众摘要:分组(班级)标签、未分班人数、总人数、已完整评分人数。 */
  group_labels: string[]
  ungrouped_count: number
  participant_count: number
  /** 应评人数:不含缺席、请假与已退出的学生。 */
  gradable_participant_count: number
  graded_participant_count: number
  /** 未开启 AI 阅卷或已完成批改时为 null。 */
  ai_progress: SessionAiProgress | null
  /** 还没核对完的整叠答卷数。 */
  pending_stacks?: number
  created_at: string
  updated_at: string
}

export interface SessionDetail {
  id: number
  assessment_id: number
  assessment_title: string | null
  version_id: number
  version_no: number
  composition_version_id: number | null
  composition: SessionComposition | null
  owner_type: OwnerType
  owner_id: number
  purpose: AssessmentPurpose
  settings: AssessmentSessionSettings
  group_labels: string[]
  name: string
  delivery_status: DeliveryStatus | string
  grading_status: GradingStatus | string
  opens_at: string | null
  closes_at: string | null
  attempt_limit: number | null
  revision: number
  created_at: string
  updated_at: string
  total_score: ScoreValue | null
  item_count: number | null
  items: AssessmentItem[]
  participants: Participation[]
}

// --------------------------------------------------------------------------- //
// 追加式评分
// --------------------------------------------------------------------------- //
export interface GradeItemInput {
  item_id: number
  // null 表示清除该题得分。
  score?: ScoreInput
  outcome?: GradeOutcome | string | null
  grading_method?: GradingMethod | string | null
  feedback?: unknown
}

export interface GradeAppendRequest {
  expected_revision: number
  batch_id?: string | null
  items: GradeItemInput[]
}

export interface AttemptGradeRow {
  item_id: number
  item_key: string
  max_score: ScoreValue
  response_id: number | null
  score: ScoreValue | null
  outcome: GradeOutcome | string | null
  grade_revision: number
  status: string
}

export interface AttemptGradeResult {
  attempt_id: number
  participation_id: number
  attempt_no: number
  status: AttemptStatus | string
  revision: number
  total_score: ScoreValue | null
  max_score: ScoreValue | null
  answered_count: number
  graded_count: number
  grades: AttemptGradeRow[]
}

// --------------------------------------------------------------------------- //
// gradebook 读取(分页)
// --------------------------------------------------------------------------- //
export interface GradebookScore {
  item_id: number
  score: ScoreValue | null
  outcome: GradeOutcome | string | null
}

export interface GradebookRow {
  participation_id: number
  participant_key: string
  display_name: string | null
  identifier: string | null
  group_label: string | null
  attendance_status: AttendanceStatus | string
  participation_status: ParticipationStatus | string
  attempt_id: number | null
  attempt_revision: number
  attempt_status: AttemptStatus | string | null
  total_score: ScoreValue | null
  graded_count: number
  scores: GradebookScore[]
}

export interface Gradebook {
  session_id: number
  grading_status: GradingStatus | string
  delivery_status: DeliveryStatus | string
  revision: number
  total_score: ScoreValue | null
  item_count: number
  items: AssessmentItem[]
  participants: GradebookRow[]
  page: number
  page_size: number
  total: number
  group_labels: string[]
}

// --------------------------------------------------------------------------- //
// item 统计
// --------------------------------------------------------------------------- //
export interface ItemStatistic {
  item_id: number
  item_key: string
  position: number
  /** 老师填写的题目编号;从稿件布置的没有,按顺序显示。 */
  label: string | null
  item_type: string
  stem_preview: string
  max_score: ScoreValue
  graded_count: number
  average_score: ScoreValue | null
  min_score: ScoreValue | null
  max_score_awarded: ScoreValue | null
  full_marks_count: number
  incorrect_count: number
  // 失分率:未拿满分的比例(相对已评分作答);无评分时为 null。
  error_rate: ScoreValue | null
}

export interface ItemStatistics {
  session_id: number
  grading_status: GradingStatus | string
  participation_count: number
  items: ItemStatistic[]
}

export interface KnowledgePointStatistic {
  knowledge_point_id: number
  name: string
  slug: string
  subject_id: number
  parent_id: number | null
  question_count: number
  item_ids: number[]
  source_question_ids: number[]
  graded_instances: number
  earned_score: ScoreValue
  possible_score: ScoreValue
  score_rate: ScoreValue | null
  full_marks_instances: number
  incorrect_instances: number
  error_rate: ScoreValue | null
}

/** 多班联考时单个分组(班级)的对比指标;group_label 为 null 表示“未分班”。 */
export interface GroupComparison {
  group_label: string | null
  participant_count: number
  graded_count: number
  average_score: ScoreValue | null
  average_rate: ScoreValue | null
  full_marks_rate: ScoreValue | null
}

export interface KnowledgePointStatistics {
  session_id: number
  grading_status: GradingStatus | string
  participation_count: number
  untagged_item_count: number
  knowledge_points: KnowledgePointStatistic[]
  /** 多班联考(>1 个分组)时返回;单班 / 个人任务为空数组。 */
  group_comparisons: GroupComparison[]
}

// --------------------------------------------------------------------------- //
// 学生个人错题本 (B2)
// --------------------------------------------------------------------------- //
export type MistakeStatus = 'active' | 'practicing' | 'mastered'

export interface StudentMistake {
  id: number
  /** 题目所属题库(错题本跨题库,按此筛选)。 */
  subject_id: number | null
  student_id: number
  question_id: number
  status: MistakeStatus | string
  mistake_count: number
  last_session_id: number | null
  last_session_name: string | null
  last_score: ScoreValue | null
  last_max_score: ScoreValue | null
  last_mistake_at: string
  mastered_at: string | null
  notes: string | null
  q_type: string | null
  difficulty: number | null
  stem_preview: string
  knowledge_point_names: string[]
  created_at: string
  updated_at: string
}

export interface StudentMistakePage {
  items: StudentMistake[]
  /** 因查看者无对应题库权限而隐藏的错题数。 */
  hidden_count: number
}

export interface StudentMistakeUpdateRequest {
  status?: MistakeStatus
  notes?: string | null
}

// --------------------------------------------------------------------------- //
// 一键生成巩固/变式卷 (B3)
// --------------------------------------------------------------------------- //
export interface RemedialCompositionRequest {
  title?: string | null
  /** 仅场次巩固卷:只按某个班级的薄弱点出卷;ungrouped=true 表示“未分班”。 */
  group_label?: string | null
  ungrouped?: boolean
  max_questions?: number
  score_rate_threshold?: number
  knowledge_point_ids?: number[] | null
  include_variants?: boolean
  include_originals?: boolean | null
}

export interface RemedialCompositionResult {
  composition_id: number
  title: string
  question_count: number
  variant_count: number
  kp_supplement_count: number
  original_count: number
  owner_type: OwnerType
  owner_id: number
  edit_path: string
}

// --------------------------------------------------------------------------- //
// 学生个人学情(跨场次聚合,全部条目计入,不受错题本设置影响)
// --------------------------------------------------------------------------- //
export interface ProfileKnowledgePoint {
  knowledge_point_id: number
  name: string
  subject_id: number
  item_count: number
  earned_score: ScoreValue
  possible_score: ScoreValue
  score_rate: ScoreValue | null
  latest_score_rate: ScoreValue | null
}

export interface ProfileSessionPoint {
  session_id: number
  session_name: string
  purpose: AssessmentPurpose
  created_at: string
  earned_score: ScoreValue
  possible_score: ScoreValue
  score_rate: ScoreValue | null
}

export interface ProfileItemTypeStat {
  item_type: string
  item_count: number
  earned_score: ScoreValue
  possible_score: ScoreValue
  score_rate: ScoreValue | null
}

export interface ProfileFreeResponsePoint {
  session_id: number
  session_name: string
  created_at: string
  item_key: string
  position: number
  score: ScoreValue
  max_score: ScoreValue
  score_rate: ScoreValue
}

export interface StudentLearningProfile {
  student_id: number
  session_count: number
  knowledge_points: ProfileKnowledgePoint[]
  sessions: ProfileSessionPoint[]
  items_by_type: ProfileItemTypeStat[]
  free_response_trend: ProfileFreeResponsePoint[]
  hidden_count: number
}

// --------------------------------------------------------------------------- //
// 成绩册 Excel 导入
// --------------------------------------------------------------------------- //
export interface ScoreImportError {
  row: number
  field: string
  message: string
}

export interface ScoreImportPreview {
  session_id: number
  valid: boolean
  total_rows: number
  changed_rows: number
  changed_scores: number
  unchanged_rows: number
  errors: ScoreImportError[]
}

export interface ScoreImportResult {
  session_id: number
  batch_id: string | null
  changed_rows: number
  changed_scores: number
  unchanged_rows: number
  applied_attempts: number
  // 幂等重放命中(相同 batch_id + 同文件)时为 true,表示未再次写库。
  replayed: boolean
}
