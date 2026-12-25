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

/** 老师端:一名学生的收卷与批改进度。 */
export interface SubmissionParticipant extends ParticipantProgress {
  participation_id: number
  identifier: string | null
  graded_count: number
  total_score: ScoreValue | null
}

export interface SubmissionOverview {
  session_id: number
  session_name: string
  grading_status: GradingStatus | string
  item_count: number
  active_ticket_count: number
  participants: SubmissionParticipant[]
}

export interface SubmissionDetail {
  attempt: AttemptGradeResult
  submitted_at: string | null
  pages: SubmissionPage[]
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
