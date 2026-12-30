import type { AttemptGradeResult, GradingStatus, ScoreValue } from '@/types/assessment'

/** 新签发的收卷凭证;token 只在创建时返回一次。 */
export interface CaptureTicket {
  token: string
  expires_at: string
}

export interface SubmissionPage {
  id: number
  attempt_id: number
  position: number
  source: 'mobile' | 'upload' | string
  width: number | null
  height: number | null
  /** 保存的顺时针旋转角度。 */
  rotation: number
  created_at: string
}

interface ParticipantProgress {
  attempt_id: number
  display_name: string | null
  group_label: string | null
  attendance_status: string
  page_count: number
  submitted_at: string | null
}

export interface Recognition {
  status: 'pending' | 'processing' | 'paused' | 'completed' | 'failed'
  paused_reason: 'quota' | 'auth' | 'model' | 'unavailable' | null
  /** 仅失败时有值。 */
  error_code: 'photo_missing' | 'too_long' | 'bad_output' | 'rejected' | 'unknown' | null
}

/** 一道题的 AI 建议分;确认前不计入成绩。 */
export interface GradeSuggestion {
  id: number
  item_id: number
  recognized_answer: string | null
  method: 'rule' | 'ai'
  score: ScoreValue | null
  max_score: ScoreValue
  rationale: string | null
  confidence: 'high' | 'medium' | 'low'
  /** 非空表示需要老师单独处理,不参与一键确认。 */
  review_reason: 'blank' | 'unreadable' | 'low_confidence' | 'mismatch' | 'no_answer' | 'no_score' | null
}

/** 老师端:一名学生的收卷与批改进度。 */
export interface SubmissionParticipant extends ParticipantProgress {
  participation_id: number
  recognition: Recognition | null
  confirmable_count: number
  review_count: number
  identifier: string | null
  graded_count: number
  total_score: ScoreValue | null
}

export interface SubmissionOverview {
  session_id: number
  /** 还没核对完的整叠答卷。 */
  pending_stacks: { batches: number; pages: number }
  session_name: string
  grading_status: GradingStatus | string
  item_count: number
  active_ticket_count: number
  ai_grading: boolean
  latest_suggestion_id: number
  /** 排在本作业之前的其他作业答卷数。 */
  queued_ahead: number
  /** 排队很久却没有任何处理动静,识别服务可能没有运行。 */
  queue_stalled: boolean
  participants: SubmissionParticipant[]
}

export interface SubmissionDetail {
  attempt: AttemptGradeResult
  submitted_at: string | null
  pages: SubmissionPage[]
  recognition: Recognition | null
  suggestions: GradeSuggestion[]
  /** 每题的作答;认不出作答的题不在其中。 */
  answers: StudentAnswer[]
}

/** 一道题的作答:选择 / 判断题记选项字母或 √×,填空 / 匹配题逐空记录,其余记原文。 */
export interface AnswerContent {
  state: 'answered' | 'blank'
  choices: string[]
  parts: string[]
  text: string
}

export interface StudentAnswer extends AnswerContent {
  item_id: number
  /** recognition:AI 识别(成绩确认前只是建议);teacher:老师更正过。 */
  source: 'recognition' | 'teacher'
  /** 老师更正前的识别结果。 */
  original: AnswerContent | null
  /** 按标准答案对这份作答判出的分数;不能按规则判分的题为 null。 */
  expected_score: ScoreValue | null
}

export interface AnswerSetResult {
  attempt: AttemptGradeResult
  answer: StudentAnswer | null
}

/** 手机端名单项:不含完整学号与成绩。 */
export interface CaptureParticipant extends ParticipantProgress {
  /** 仅重名时给出学号后四位。 */
  identifier_hint: string | null
  /** 本凭证上传、可在手机上删除的页面。 */
  own_page_ids: number[]
}

export interface CaptureView {
  session_name: string
  expires_at: string
  finalized: boolean
  max_pages: number
  participants: CaptureParticipant[]
}
