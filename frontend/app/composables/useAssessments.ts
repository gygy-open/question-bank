import type {
  Classroom,
  ClassroomCreateRequest,
  SpaceKey,
  Student,
  StudentBatchCreateRequest,
  StudentBatchResult,
  StudentCreateRequest,
  StudentPage,
  StudentUpdateRequest,
} from '@/types/assessment'
import {
  classroomPath,
  classroomStudentsPath,
  classroomsPath,
  studentPath,
  studentsBatchPath,
  studentsPath,
} from '@/lib/assessments'

/**
 * 409 冲突的可识别错误:
 * - kind='revision':乐观锁失败(评测状态/成绩被他人改动)。
 * - kind='status':评分状态前置不满足(如非评分中不能录分 / 已定稿只读)。
 * - kind='batch':batch_id 被其它请求复用。
 * - kind='duplicate':唯一约束冲突(学号 / 班级名 / 用户绑定)。
 * - kind='other':其它 409。
 */
export class AssessmentConflictError extends Error {
  readonly status = 409
  readonly kind: 'revision' | 'status' | 'batch' | 'duplicate' | 'other'
  readonly detail: string
  /** 后端稳定错误码(如 assessment.source_not_shared);无则为 null。 */
  readonly code: string | null

  constructor(detail: string, code: string | null = null) {
    super(detail || 'conflict')
    this.name = 'AssessmentConflictError'
    this.detail = detail
    this.code = code
    if (/版本冲突|已变更|revision/i.test(detail)) this.kind = 'revision'
    else if (/batch_id/i.test(detail)) this.kind = 'batch'
    else if (/只有|已定稿|状态|不能再修改/i.test(detail)) this.kind = 'status'
    else if (/已存在|绑定/i.test(detail)) this.kind = 'duplicate'
    else this.kind = 'other'
  }
}

function extractStatus(err: unknown): number | undefined {
  const e = err as { status?: number; statusCode?: number; response?: { status?: number } }
  return e?.status ?? e?.statusCode ?? e?.response?.status
}

function extractDetail(err: unknown): string {
  const e = err as {
    data?: { detail?: string }
    response?: { _data?: { detail?: string } }
  }
  return e?.data?.detail ?? e?.response?._data?.detail ?? ''
}

function extractCode(err: unknown): string | null {
  const e = err as {
    data?: { code?: unknown }
    response?: { _data?: { code?: unknown } }
  }
  const code = e?.data?.code ?? e?.response?._data?.code
  return typeof code === 'string' ? code : null
}

function mapConflict(err: unknown): never {
  if (extractStatus(err) === 409) {
    throw new AssessmentConflictError(extractDetail(err), extractCode(err))
  }
  throw err
}

/** 名册数据层(学生 / 班级 / 批量导入)。列表与新建以 `owner` 指定空间,实体按 id 访问。 */
export function useAssessments() {
  const { $api } = useNuxtApp()

  // region Students

  const listStudents = (
    space: SpaceKey,
    opts: { keyword?: string; classroomId?: number; unassigned?: boolean; page?: number; pageSize?: number } = {},
  ) => {
    const query: Record<string, string | number> = { owner: space }
    if (opts.keyword) query.keyword = opts.keyword
    if (opts.classroomId != null) query.classroom_id = opts.classroomId
    if (opts.unassigned) query.unassigned = 'true'
    if (opts.page != null) query.page = opts.page
    if (opts.pageSize != null) query.page_size = opts.pageSize
    return $api<StudentPage>(studentsPath(), { query })
  }

  const createStudent = (space: SpaceKey, payload: StudentCreateRequest) =>
    $api<Student>(studentsPath(), {
      method: 'POST',
      query: { owner: space },
      body: payload,
    }).catch(mapConflict)

  // 名册的修改 / 删除不映射冲突:后端返回稳定错误码,由 getApiErrorDetail 转成本地化提示
  const updateStudent = (studentId: number, payload: StudentUpdateRequest) =>
    $api<Student>(studentPath(studentId), { method: 'PATCH', body: payload })

  const deleteStudent = (studentId: number) =>
    $api<void>(studentPath(studentId), { method: 'DELETE' })

  /** 批量导入 / 粘贴名单:已存在学号复用原档案,可选一并加入班级。 */
  const createStudentsBatch = (space: SpaceKey, payload: StudentBatchCreateRequest) =>
    $api<StudentBatchResult>(studentsBatchPath(), {
      method: 'POST',
      query: { owner: space },
      body: payload,
    }).catch(mapConflict)

  // endregion

  // region Classrooms

  const listClassrooms = (space: SpaceKey) =>
    $api<Classroom[]>(classroomsPath(), { query: { owner: space } })

  const createClassroom = (space: SpaceKey, payload: ClassroomCreateRequest) =>
    $api<Classroom>(classroomsPath(), {
      method: 'POST',
      query: { owner: space },
      body: payload,
    })

  const renameClassroom = (classroomId: number, name: string) =>
    $api<Classroom>(classroomPath(classroomId), { method: 'PATCH', body: { name } })

  /** 删除班级:学生档案与以往成绩都保留。 */
  const deleteClassroom = (classroomId: number) =>
    $api<void>(classroomPath(classroomId), { method: 'DELETE' })

  const listClassroomStudents = (classroomId: number) =>
    $api<Student[]>(classroomStudentsPath(classroomId))

  /** 把已有学生加入班级(已在班内的跳过)。 */
  const addClassroomStudents = (classroomId: number, studentIds: number[]) =>
    $api<Classroom>(classroomStudentsPath(classroomId), {
      method: 'POST',
      body: { student_ids: studentIds },
    })

  const removeClassroomStudent = (classroomId: number, studentId: number) =>
    $api<void>(`${classroomStudentsPath(classroomId)}/${studentId}`, { method: 'DELETE' })

  // endregion

  return {
    listStudents,
    createStudent,
    updateStudent,
    deleteStudent,
    createStudentsBatch,
    listClassrooms,
    createClassroom,
    renameClassroom,
    deleteClassroom,
    listClassroomStudents,
    addClassroomStudents,
    removeClassroomStudent,
  }
}
