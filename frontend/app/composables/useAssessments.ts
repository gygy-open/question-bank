import type {
  AttendanceStatus,
  GradingItem,
  Assessment,
  AssessmentCreateRequest,
  AssessmentDetail,
  AssessmentPurpose,
  AssessmentSessionSettingsPatch,
  AssignmentPreview,
  AttemptGradeResult,
  Classroom,
  ClassroomCreateRequest,
  GradeAppendRequest,
  Gradebook,
  GradingStatus,
  ItemStatistics,
  KnowledgePointStatistics,
  MistakeStatus,
  RemedialCompositionRequest,
  RemedialCompositionResult,
  ScoreImportPreview,
  ScoreImportResult,
  Session,
  SessionCreateRequest,
  SessionDetail,
  SpaceKey,
  Student,
  StudentBatchCreateRequest,
  StudentBatchResult,
  StudentCreateRequest,
  StudentLearningProfile,
  StudentMistake,
  StudentMistakeUpdateRequest,
  StudentPage,
  StudentMistakePage,
  StudentUpdateRequest,
} from '@/types/assessment'
import {
  assessmentItemPath,
  assessmentsPath,
  assessmentSessionItemPath,
  assessmentSessionsCreatePath,
  assessmentSessionsPath,
  assignmentPreviewPath,
  attemptGradesPath,
  classroomPath,
  classroomStudentsPath,
  classroomsPath,
  gradebookExcelPath,
  gradebookPath,
  gradeImportPath,
  gradingItemsPath,
  participationAttendancePath,
  gradingFinalizePath,
  gradingReopenPath,
  gradingStartPath,
  groupFilterQuery,
  itemKnowledgePointsPath,
  itemStatisticsPath,
  knowledgePointStatisticsPath,
  sessionRemedialCompositionPath,
  sessionSettingsPath,
  studentLearningProfilePath,
  studentMistakeItemPath,
  studentMistakesPath,
  studentPath,
  studentRemedialCompositionPath,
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

/**
 * 教学闭环数据层:名册(学生 / 班级 / 批量导入)、布置(预览 / 一键布置 / 再布置)、
 * 投放列表 / 详情 / 设置、评分状态流转、分页 gradebook、统计(支持按班级筛选)、
 * 错题本、个人学情、巩固卷、追加式录分与成绩册 Excel。
 *
 * 空间级请求用 `space`(`me` | `team:{id}`)指定归属空间;实体级请求直接按 id。
 * 分组筛选 `group` 取值见 {@link groupFilterQuery}('' 全部 / 班级名 / 未分班)。
 * 409 统一映射为 {@link AssessmentConflictError};其余错误原样抛出。
 */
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

  // region Assessments(布置)

  const listAssessments = (space: SpaceKey, opts: { status?: string } = {}) => {
    const query: Record<string, string> = { owner: space }
    if (opts.status) query.status = opts.status
    return $api<Assessment[]>(assessmentsPath(), { query })
  }

  /** 布置预览:定稿的可评分条目 + 默认“计入错题本”勾选。 */
  const previewAssignment = (compositionVersionId: number) =>
    $api<AssignmentPreview>(assignmentPreviewPath(), {
      query: { composition_version_id: compositionVersionId },
    })

  /** 一键布置:同时创建评测 + v1 + 首次投放。 */
  const createAssessment = (payload: AssessmentCreateRequest) =>
    $api<SessionDetail>(assessmentsPath(), {
      method: 'POST',
      body: payload,
    }).catch(mapConflict)

  /** 复用同一份定稿再布置给其他班级 / 学生。 */
  const createSession = (assessmentId: number, payload: SessionCreateRequest) =>
    $api<SessionDetail>(assessmentSessionsCreatePath(assessmentId), {
      method: 'POST',
      body: payload,
    }).catch(mapConflict)

  const getAssessment = (assessmentId: number) =>
    $api<AssessmentDetail>(assessmentItemPath(assessmentId))

  // endregion

  // region Sessions

  const listSessions = (
    space: SpaceKey,
    opts: { gradingStatus?: GradingStatus; assessmentId?: number; purpose?: AssessmentPurpose } = {},
  ) => {
    const query: Record<string, string | number> = { owner: space }
    if (opts.gradingStatus) query.grading_status = opts.gradingStatus
    if (opts.assessmentId != null) query.assessment_id = opts.assessmentId
    if (opts.purpose) query.purpose = opts.purpose
    return $api<Session[]>(assessmentSessionsPath(), { query })
  }

  const getSession = (sessionId: number) =>
    $api<SessionDetail>(assessmentSessionItemPath(sessionId))

  /** 修改投放 settings;开始批改后错题相关设置锁定(409)。 */
  const updateSessionSettings = (sessionId: number, settings: AssessmentSessionSettingsPatch) =>
    $api<SessionDetail>(sessionSettingsPath(sessionId), {
      method: 'PATCH',
      body: { settings },
    }).catch(mapConflict)

  const startGrading = (sessionId: number) =>
    $api<SessionDetail>(gradingStartPath(sessionId), { method: 'POST' }).catch(mapConflict)

  const finalizeGrading = (sessionId: number) =>
    $api<SessionDetail>(gradingFinalizePath(sessionId), { method: 'POST' }).catch(mapConflict)

  /** 撤销“完成批改”,回到录分中以便继续改分。 */
  const reopenGrading = (sessionId: number) =>
    $api<SessionDetail>(gradingReopenPath(sessionId), { method: 'POST' }).catch(mapConflict)

  // endregion

  // region Gradebook / 统计

  const getGradebook = (
    sessionId: number,
    opts: { page?: number; pageSize?: number; group?: string } = {},
  ) => {
    const query: Record<string, string | number> = { ...groupFilterQuery(opts.group) }
    if (opts.page != null) query.page = opts.page
    if (opts.pageSize != null) query.page_size = opts.pageSize
    return $api<Gradebook>(gradebookPath(sessionId), { query })
  }

  const getItemStatistics = (sessionId: number, opts: { group?: string } = {}) =>
    $api<ItemStatistics>(itemStatisticsPath(sessionId), { query: groupFilterQuery(opts.group) })

  const getKnowledgePointStatistics = (sessionId: number, opts: { group?: string } = {}) =>
    $api<KnowledgePointStatistics>(knowledgePointStatisticsPath(sessionId), {
      query: groupFilterQuery(opts.group),
    })

  /** 替换若干题目的知识点标注。 */
  const setItemKnowledgePoints = (sessionId: number, itemIds: number[], knowledgePointIds: number[]) =>
    $api<void>(itemKnowledgePointsPath(sessionId), {
      method: 'PUT',
      body: { item_ids: itemIds, knowledge_point_ids: knowledgePointIds },
    })

  // endregion

  // region 错题本 / 个人学情 / 巩固卷

  const listStudentMistakes = (
    studentId: number,
    opts: { status?: MistakeStatus; subjectId?: number | null; knowledgePointId?: number | null } = {},
  ) => {
    const query: Record<string, string | number> = {}
    if (opts.status) query.status = opts.status
    if (opts.subjectId != null) query.subject_id = opts.subjectId
    if (opts.knowledgePointId != null) query.knowledge_point_id = opts.knowledgePointId
    return $api<StudentMistakePage>(studentMistakesPath(studentId), { query })
  }

  const updateStudentMistake = (
    studentId: number,
    mistakeId: number,
    payload: StudentMistakeUpdateRequest,
  ) =>
    $api<StudentMistake>(studentMistakeItemPath(studentId, mistakeId), {
      method: 'PATCH',
      body: payload,
    })

  /** 学生个人学情(跨场次;默认统计全部任务类型)。 */
  const getStudentLearningProfile = (
    studentId: number,
    opts: { subjectId?: number | null; purpose?: AssessmentPurpose | null } = {},
  ) => {
    const query: Record<string, string | number> = {}
    if (opts.subjectId != null) query.subject_id = opts.subjectId
    if (opts.purpose) query.purpose = opts.purpose
    return $api<StudentLearningProfile>(studentLearningProfilePath(studentId), { query })
  }

  const generateSessionRemedialComposition = (
    sessionId: number,
    payload: RemedialCompositionRequest = {},
  ) =>
    $api<RemedialCompositionResult>(sessionRemedialCompositionPath(sessionId), {
      method: 'POST',
      body: payload,
    })

  const generateStudentRemedialComposition = (
    studentId: number,
    payload: RemedialCompositionRequest = {},
  ) =>
    $api<RemedialCompositionResult>(studentRemedialCompositionPath(studentId), {
      method: 'POST',
      body: payload,
    })

  // endregion

  // region Excel / 录分

  const exportGradebook = (sessionId: number) =>
    $api<Blob>(gradebookExcelPath(sessionId), { responseType: 'blob' })

  const previewGradeImport = (sessionId: number, file: File) => {
    const body = new FormData()
    body.append('file', file)
    return $api<ScoreImportPreview>(gradeImportPath(sessionId, 'preview'), {
      method: 'POST',
      body,
    })
  }

  const applyGradeImport = (sessionId: number, file: File, batchId?: string) => {
    const body = new FormData()
    body.append('file', file)
    if (batchId != null) body.append('batch_id', batchId)
    return $api<ScoreImportResult>(gradeImportPath(sessionId, 'apply'), {
      method: 'POST',
      body,
    }).catch(mapConflict)
  }

  /** 标记出席 / 缺席 / 请假;后两者不需要录分,也不计入统计。 */
  const setAttendance = (participationId: number, status: AttendanceStatus) =>
    $api<{ id: number; attendance_status: AttendanceStatus }>(participationAttendancePath(participationId), {
      method: 'PATCH',
      body: { attendance_status: status },
    }).catch(mapConflict)

  /** 批改用的完整题目(含答案与解析),需要录分权限。 */
  const getGradingItems = (sessionId: number) => $api<GradingItem[]>(gradingItemsPath(sessionId))

  const appendGrades = (attemptId: number, payload: GradeAppendRequest) =>
    $api<AttemptGradeResult>(attemptGradesPath(attemptId), {
      method: 'PATCH',
      body: payload,
    }).catch(mapConflict)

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
    listAssessments,
    previewAssignment,
    createAssessment,
    createSession,
    getAssessment,
    listSessions,
    getSession,
    updateSessionSettings,
    startGrading,
    finalizeGrading,
    reopenGrading,
    getGradebook,
    getItemStatistics,
    getKnowledgePointStatistics,
    setItemKnowledgePoints,
    listStudentMistakes,
    updateStudentMistake,
    getStudentLearningProfile,
    generateSessionRemedialComposition,
    generateStudentRemedialComposition,
    exportGradebook,
    previewGradeImport,
    applyGradeImport,
    appendGrades,
    setAttendance,
    getGradingItems,
  }
}
