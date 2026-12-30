/** 整叠收卷(docs/specs/assessment-grading.md §6)。 */

export type BatchStatus = 'processing' | 'draft' | 'completed' | 'failed'
export type NamingStatus = 'pending' | 'processing' | 'paused' | 'completed' | 'failed'
export type AssignedBy = 'teacher' | 'order' | 'ai'

export interface CaptureBatch {
  id: number
  session_id: number
  source: 'mobile' | 'upload'
  status: BatchStatus
  name: string | null
  revision: number
  expected_pages: number | null
  uploaded_pages: number
  pending_pages: number
  source_page_count: number | null
  source_done_pages: number
  /** 页数已到齐(或老师选择按现有页面继续);否则整批只读。 */
  finished: boolean
  error_code: 'encrypted' | 'damaged' | 'empty' | 'too_many_pages' | null
  naming_status: NamingStatus | null
  naming_paused_reason: 'quota' | 'auth' | 'model' | 'unavailable' | null
  naming_error_code: string | null
  created_at: string
}

export interface CapturePage {
  id: number
  position: number
  source_seq: number
  starts_sheet: boolean
  attempt_id: number | null
  assigned_by: AssignedBy | null
  is_blank: boolean
  excluded: boolean
  rotation: number
  width: number | null
  height: number | null
  has_image: boolean
  error_code: string | null
  ai_name: string | null
}

export interface RosterEntry {
  attempt_id: number
  display_name: string | null
  group_label: string | null
  identifier: string | null
  attendance_status: string
  /** 已有的正式答卷页。 */
  page_ids: number[]
  submitted_at: string | null
}

export interface CaptureBatchDetail extends CaptureBatch {
  max_pages: number
  pages: CapturePage[]
  /** 按班级、学号排序。 */
  roster: RosterEntry[]
}

export interface NamingPreview {
  configured: boolean
  provider_name: string | null
  model_name: string | null
  page_count: number
}

export interface ShiftMove {
  from_attempt_id: number
  from_name: string | null
  to_attempt_id: number
  to_name: string | null
  page_count: number
  graded: boolean
}

export interface ShiftPreview {
  moves: ShiftMove[]
  token: string
  applied: boolean
}
