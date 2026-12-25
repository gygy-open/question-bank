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

})
