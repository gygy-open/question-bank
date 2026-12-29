import { describe, it, expect } from 'vitest'
import type { StudentAnswer, SubmissionParticipant } from '@/types/submission'
import { aiProgressLabel, answerScoreMismatch, captureUrl, collectState, fitWithin, formatAnswer, isCapturePath, isScoreInputValid, nextNeedingReview, nextUncollected, summarizeAiGrading } from '@/lib/submissions'

const student = (id: number, pages: number, submitted: boolean, attendance = 'present') => ({
  attempt_id: id,
  page_count: pages,
  submitted_at: submitted ? '2026-12-24T08:00:00' : null,
  attendance_status: attendance,
})

describe('收卷状态与下一位', () => {
  it('照片清空后即使曾经提交过也算未拍', () => {
    expect(collectState(student(1, 0, true))).toBe('none')
    expect(collectState(student(1, 2, false))).toBe('partial')
    expect(collectState(student(1, 2, true))).toBe('done')
  })

  it('跳过已拍和缺席的学生,到末尾后回头找漏拍的', () => {
    const list = [student(1, 0, false), student(2, 1, true), student(3, 0, false, 'absent'), student(4, 1, false)]
    expect(nextUncollected(list, 2)?.attempt_id).toBe(4)
    expect(nextUncollected(list, 4)?.attempt_id).toBe(1)
    expect(nextUncollected([student(1, 1, true), student(2, 1, true)], 1)).toBeNull()
  })
})

describe('二维码地址', () => {
  it('静态服务补上的末尾斜杠不影响识别收卷页', () => {
    expect(['/capture', '/capture/', '/captures', '/login'].map(isCapturePath)).toEqual([true, true, false, false])
  })

  it('手机能访问的地址直接使用,凭证放在 URL 片段', () => {
    expect(captureUrl('tok', { origin: 'https://qb.example.com', hostname: 'qb.example.com' }, null))
      .toBe('https://qb.example.com/capture#tok')
  })

  it('本机地址改用局域网地址,未开启共享时返回 null', () => {
    for (const hostname of ['localhost', '127.0.0.1', '[::1]']) {
      const location = { origin: `http://${hostname}:8000`, hostname }
      expect(captureUrl('tok', location, 'http://192.168.1.5:8000/')).toBe('http://192.168.1.5:8000/capture#tok')
      expect(captureUrl('tok', location, null)).toBeNull()
    }
  })
})

it('照片按长边缩小,小图不放大', () => {
  expect(fitWithin(4800, 3600)).toEqual({ width: 2400, height: 1800 })
  expect(fitWithin(800, 600)).toEqual({ width: 800, height: 600 })
})

it('分数允许留空,拒绝超过满分、负数与三位小数', () => {
  for (const ok of ['', ' 3 ', '2.5', '10']) expect(isScoreInputValid(ok, 10)).toBe(true)
  for (const bad of ['10.5', '-1', '1.234', '1e1', 'abc']) expect(isScoreInputValid(bad, 10)).toBe(false)
})

describe('AI 阅卷汇总', () => {
  const row = (id: number, status: string | null, confirmable = 0, review = 0, attendance = 'present'): SubmissionParticipant => ({
    participation_id: id, attempt_id: id, display_name: null, group_label: null, identifier: null, attendance_status: attendance,
    page_count: 1, submitted_at: '2026-12-24T08:00:00', graded_count: 0, total_score: null,
    recognition: status ? { status, paused_reason: status === 'paused' ? 'quota' : null, error_code: null } as SubmissionParticipant['recognition'] : null,
    confirmable_count: confirmable, review_count: review,
  })

  it('缺席学生不计入,失败的算作待识别,没拍完的算作未收', () => {
    const list = [row(1, 'completed', 5, 1), row(2, 'processing'), row(3, 'failed'), row(4, null), row(5, 'completed', 9, 9, 'absent'),
      { ...row(6, null), submitted_at: null }, { ...row(7, null, 0, 0, 'absent'), page_count: 0 }]
    expect(summarizeAiGrading(list)).toEqual({
      uncollected: 1, queued: 0, processing: 1, paused: 0, waiting: 2, failed: 1, pausedReason: null, confirmableItems: 5, confirmableStudents: 1, reviewItems: 1,
    })
    expect(summarizeAiGrading([row(1, 'paused')])).toMatchObject({ pausedReason: 'quota', waiting: 0 })
  })

  it('列表只显示最需要知道的一项:卡住 > 进行中 > 待处理', () => {
    const base = { queued: 0, processing: 0, paused: 0, failed: 0, confirmable_count: 0, review_count: 0 }
    expect(aiProgressLabel({ ...base, paused: 1, queued: 3, review_count: 2 })).toEqual({ key: 'paused', count: 1 })
    expect(aiProgressLabel({ ...base, queued: 3, processing: 2, confirmable_count: 9 })).toEqual({ key: 'recognizing', count: 5 })
    expect(aiProgressLabel({ ...base, confirmable_count: 9, review_count: 2, failed: 1 })).toEqual({ key: 'review', count: 2 })
    expect(aiProgressLabel({ ...base, failed: 1 })).toEqual({ key: 'failed', count: 1 })
    expect(aiProgressLabel(base)).toBeNull()
  })

  it('下一个需处理的学生循环查找,跳过缺席', () => {
    const list = [row(1, 'completed', 0, 1), row(2, 'completed'), row(3, 'completed', 0, 2, 'absent')]
    expect(nextNeedingReview(list, 2)?.attempt_id).toBe(1)
    expect(nextNeedingReview(list, 1)?.attempt_id).toBe(1)
    expect(nextNeedingReview([row(2, 'completed')], 2)).toBeNull()
  })
})

describe('学生作答', () => {
  const answer = (values: Partial<StudentAnswer>): StudentAnswer => ({
    item_id: 1, state: 'answered', choices: [], parts: [], text: '', source: 'recognition', original: null, expected_score: null, ...values,
  })

  it('按题型显示作答,未写的空用破折号占位', () => {
    expect(formatAnswer(answer({ choices: ['A', 'C'] }))).toBe('A C')
    expect(formatAnswer(answer({ parts: ['x=1', ''] }))).toBe('(1) x=1  (2) —')
    expect(formatAnswer(answer({ state: 'blank' }))).toBeNull()
  })

  it('只对还没更正过的识别结果提示应得分与所给分不一致', () => {
    expect(answerScoreMismatch(answer({ expected_score: '3.00' }), '0')).toBe(3)
    expect(answerScoreMismatch(answer({ expected_score: '3.00' }), '3')).toBeNull()
    expect(answerScoreMismatch(answer({ expected_score: '3.00' }), '')).toBeNull()
    expect(answerScoreMismatch(answer({ expected_score: '3.00', source: 'teacher' }), '0')).toBeNull()
  })
})
