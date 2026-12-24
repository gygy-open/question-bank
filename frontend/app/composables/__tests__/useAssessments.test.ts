import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { useAssessments, AssessmentConflictError } from '@/composables/useAssessments'

// 捕获 $api 调用参数;useNuxtApp 在测试环境用全局桩替代。
let calls: Array<{ url: string; opts: any }>
let apiImpl: (url: string, opts: any) => Promise<any>

const $api = vi.fn((url: string, opts: any) => {
  calls.push({ url, opts })
  return apiImpl(url, opts ?? {})
})

beforeEach(() => {
  calls = []
  apiImpl = () => Promise.resolve({})
  vi.stubGlobal('useNuxtApp', () => ({ $api }))
})

afterEach(() => {
  vi.unstubAllGlobals()
  $api.mockClear()
})

describe('AssessmentConflictError 分类', () => {
  it('识别 revision / status / batch / duplicate / other', () => {
    expect(new AssessmentConflictError('成绩版本冲突,请刷新后重试').kind).toBe('revision')
    expect(new AssessmentConflictError('批改状态已变更,请刷新后重试').kind).toBe('revision')
    expect(new AssessmentConflictError('batch_id 已用于其他录分请求').kind).toBe('batch')
    expect(new AssessmentConflictError('batch_id 已用于其他成绩导入请求').kind).toBe('batch')
    expect(new AssessmentConflictError('只有评分中的投放可以录分').kind).toBe('status')
    expect(new AssessmentConflictError('只有未开始评分的投放可以开始录分').kind).toBe('status')
    expect(new AssessmentConflictError('只有完成批改后才能重新打开').kind).toBe('status')
    expect(new AssessmentConflictError('已完成批改,不能再修改成绩').kind).toBe('status')
    expect(new AssessmentConflictError('学号已存在').kind).toBe('duplicate')
    expect(new AssessmentConflictError('该用户已在该空间绑定学生').kind).toBe('duplicate')
    expect(new AssessmentConflictError('班级名称已存在').kind).toBe('duplicate')
    expect(new AssessmentConflictError('nope').kind).toBe('other')
  })
})

describe('useAssessments 请求构建', () => {
  it('名册请求携带 owner 空间参数', async () => {
    const api = useAssessments()
    await api.listStudents('me')
    expect(calls[0]!.url).toBe('/students')
    expect(calls[0]!.opts.query).toEqual({ owner: 'me' })

    await api.listStudents('team:4', { keyword: '张', page: 2, pageSize: 20 })
    expect(calls[1]!.opts.query).toEqual({ owner: 'team:4', keyword: '张', page: 2, page_size: 20 })

    await api.createStudent('team:4', { student_no: 'S1', name: '张三' })
    expect(calls[2]!.opts).toMatchObject({ method: 'POST', query: { owner: 'team:4' }, body: { student_no: 'S1', name: '张三' } })

    await api.listClassrooms('me')
    expect(calls[3]!.url).toBe('/classrooms')
    expect(calls[3]!.opts.query).toEqual({ owner: 'me' })
  })

  it('批量导入学生 POST /students/batch', async () => {
    const api = useAssessments()
    const payload = { students: [{ student_no: 'S1', name: '张三' }], classroom_id: 7 }
    await api.createStudentsBatch('me', payload)
    expect(calls[0]!.url).toBe('/students/batch')
    expect(calls[0]!.opts).toMatchObject({ method: 'POST', query: { owner: 'me' }, body: payload })
  })

  it('班级成员按班级 id 访问', async () => {
    const api = useAssessments()
    await api.listClassroomStudents(7)
    expect(calls[0]!.url).toBe('/classrooms/7/students')
    await api.addClassroomStudents(7, [1, 2])
    expect(calls[1]!.opts).toMatchObject({ method: 'POST', body: { student_ids: [1, 2] } })
    await api.removeClassroomStudent(7, 2)
    expect(calls[2]).toMatchObject({ url: '/classrooms/7/students/2', opts: { method: 'DELETE' } })
    await api.listStudents('me', { classroomId: 7 })
    expect(calls[3]!.opts.query).toEqual({ owner: 'me', classroom_id: 7 })
    await api.listStudents('me', { unassigned: true })
    expect(calls[4]!.opts.query).toEqual({ owner: 'me', unassigned: 'true' })
  })

  it('一键布置 / 再布置 / 布置预览', async () => {
    const api = useAssessments()
    const payload = {
      owner: 'team:4' as const,
      title: '期中考',
      composition_version_id: 5,
      purpose: 'exam' as const,
      classroom_ids: [7, 8],
      student_ids: [3],
    }
    await api.createAssessment(payload)
    expect(calls[0]!.url).toBe('/assessments')
    expect(calls[0]!.opts).toMatchObject({ method: 'POST', body: payload })

    await api.createSession(5, { purpose: 'homework', classroom_ids: [9] })
    expect(calls[1]!.url).toBe('/assessments/5/sessions')
    expect(calls[1]!.opts.body).toEqual({ purpose: 'homework', classroom_ids: [9] })

    await api.previewAssignment(12)
    expect(calls[2]!.url).toBe('/assessments/assignment-preview')
    expect(calls[2]!.opts.query).toEqual({ composition_version_id: 12 })
  })

  it('listSessions 带空间 / 类型 / 状态筛选', async () => {
    const api = useAssessments()
    await api.listSessions('me', { gradingStatus: 'in_progress', purpose: 'practice' })
    expect(calls[0]!.url).toBe('/assessment-sessions')
    expect(calls[0]!.opts.query).toEqual({ owner: 'me', grading_status: 'in_progress', purpose: 'practice' })
  })

  it('投放详情 / 设置 / 状态流转', async () => {
    const api = useAssessments()
    await api.getSession(9)
    expect(calls[0]!.url).toBe('/assessment-sessions/9')
    await api.updateSessionSettings(9, { mistake_threshold: 0.6 })
    expect(calls[1]!.url).toBe('/assessment-sessions/9/settings')
    expect(calls[1]!.opts).toMatchObject({ method: 'PATCH', body: { settings: { mistake_threshold: 0.6 } } })
    await api.startGrading(9)
    expect(calls[2]!.url).toBe('/assessment-sessions/9/grading/start')
    await api.finalizeGrading(9)
    expect(calls[3]!.url).toBe('/assessment-sessions/9/grading/finalize')
    await api.reopenGrading(9)
    expect(calls[4]!.url).toBe('/assessment-sessions/9/grading/reopen')
    expect(calls[4]!.opts.method).toBe('POST')
  })

  it('成绩册与统计支持按班级 / 未分班筛选', async () => {
    const api = useAssessments()
    await api.getGradebook(9, { page: 2, pageSize: 25, group: '一班' })
    expect(calls[0]!.url).toBe('/assessment-sessions/9/gradebook')
    expect(calls[0]!.opts.query).toEqual({ group_label: '一班', page: 2, page_size: 25 })

    await api.getItemStatistics(9, { group: '__ungrouped__' })
    expect(calls[1]!.opts.query).toEqual({ ungrouped: 'true' })

    await api.getKnowledgePointStatistics(9)
    expect(calls[2]!.url).toBe('/assessment-sessions/9/knowledge-point-statistics')
    expect(calls[2]!.opts.query).toEqual({})
  })

  it('错题本 / 个人学情按学生 id 访问', async () => {
    const api = useAssessments()
    await api.listStudentMistakes(5, { status: 'active', subjectId: 2, knowledgePointId: 9 })
    expect(calls[0]!.url).toBe('/students/5/mistakes')
    expect(calls[0]!.opts.query).toEqual({ status: 'active', subject_id: 2, knowledge_point_id: 9 })

    await api.getStudentLearningProfile(5, { purpose: 'exam' })
    expect(calls[1]!.url).toBe('/students/5/learning-profile')
    expect(calls[1]!.opts.query).toEqual({ purpose: 'exam' })
  })

  it('appendGrades PATCH body', async () => {
    const api = useAssessments()
    const payload = { expected_revision: 1, batch_id: 'b-1', items: [{ item_id: 11, score: 10 }] }
    await api.appendGrades(42, payload)
    expect(calls[0]!.url).toBe('/assessment-attempts/42/grades')
    expect(calls[0]!.opts.method).toBe('PATCH')
    expect(calls[0]!.opts.body).toBe(payload)
  })

  it('Excel 导出为 blob，预检与应用使用 multipart', async () => {
    const api = useAssessments()
    const file = new File(['xlsx'], 'scores.xlsx')

    await api.exportGradebook(9)
    expect(calls[0]!.url).toBe('/assessment-sessions/9/gradebook.xlsx')
    expect(calls[0]!.opts.responseType).toBe('blob')

    await api.previewGradeImport(9, file)
    expect(calls[1]!.url).toBe('/assessment-sessions/9/grade-imports/preview')
    expect(calls[1]!.opts.body.get('file')).toBe(file)

    await api.applyGradeImport(9, file, 'batch-1')
    expect(calls[2]!.url).toBe('/assessment-sessions/9/grade-imports/apply')
    expect(calls[2]!.opts.body.get('batch_id')).toBe('batch-1')
  })
})

describe('409 冲突映射', () => {
  it('appendGrades 版本冲突翻译为 revision', async () => {
    apiImpl = () => Promise.reject({ status: 409, data: { detail: '成绩版本冲突,请刷新后重试' } })
    const api = useAssessments()
    await expect(
      api.appendGrades(42, { expected_revision: 1, items: [{ item_id: 11, score: 1 }] }),
    ).rejects.toMatchObject({ name: 'AssessmentConflictError', kind: 'revision' })
  })

  it('布置时稿件未共享给团队:保留后端错误码', async () => {
    apiImpl = () =>
      Promise.reject({
        status: 409,
        data: { detail: 'Composition is not shared with the target team', code: 'assessment.source_not_shared' },
      })
    const api = useAssessments()
    await expect(
      api.createAssessment({ owner: 'team:4', title: 't', composition_version_id: 1, classroom_ids: [1] }),
    ).rejects.toMatchObject({ name: 'AssessmentConflictError', code: 'assessment.source_not_shared' })
  })

  it('非 409 错误原样抛出', async () => {
    apiImpl = () => Promise.reject({ status: 404, data: { detail: 'Assessment session not found' } })
    const api = useAssessments()
    await expect(api.getSession(9)).rejects.not.toBeInstanceOf(AssessmentConflictError)
  })
})
