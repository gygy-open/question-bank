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
