import { describe, it, expect } from 'vitest'
import {
  normalizeSpace,
  parseStudentLines,
  spaceOf,
  spaceTeamId,
} from '@/lib/assessments'

describe('教学闭环空间键', () => {
  it('normalizeSpace 只接受 me / team:{id},其余回落个人空间', () => {
    expect(normalizeSpace('team:12')).toBe('team:12')
    expect(normalizeSpace('team:abc')).toBe('me')
    expect(normalizeSpace(undefined)).toBe('me')
    expect(normalizeSpace(['team:1'])).toBe('me')
  })

  it('spaceOf / spaceTeamId 互转', () => {
    expect(spaceOf({ owner_type: 'team', owner_id: 3 })).toBe('team:3')
    expect(spaceOf({ owner_type: 'user', owner_id: 3 })).toBe('me')
    expect(spaceTeamId('team:3')).toBe(3)
    expect(spaceTeamId('me')).toBeNull()
  })
})

describe('名单粘贴解析', () => {
  it('支持空格 / Tab / 中英文逗号,姓名可含空格,记录无效行号', () => {
    const { rows, invalidLines } = parseStudentLines('001 张三\n002\t李四\n\n003，王 五\n仅一列\n004,赵六')
    expect(rows).toEqual([
      { student_no: '001', name: '张三' },
      { student_no: '002', name: '李四' },
      { student_no: '003', name: '王 五' },
      { student_no: '004', name: '赵六' },
    ])
    expect(invalidLines).toEqual([5])
  })

  it('跳过从表格复制时带上的表头', () => {
    expect(parseStudentLines('学号\t姓名\n001\t张三')).toEqual({
      rows: [{ student_no: '001', name: '张三' }],
      invalidLines: [],
    })
  })
})
