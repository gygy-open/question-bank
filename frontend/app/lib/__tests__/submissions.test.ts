import { describe, it, expect } from 'vitest'
import { captureUrl, collectState, fitWithin, isCapturePath, isScoreInputValid, nextUncollected } from '@/lib/submissions'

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
