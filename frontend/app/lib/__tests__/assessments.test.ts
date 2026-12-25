import { describe, it, expect } from 'vitest'
import {
  defaultSessionName,
  groupFilterQuery,
  normalizeSpace,
  parseStudentLines,
  spaceOf,
  spaceTeamId,
  UNGROUPED_FILTER,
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

describe('分组筛选参数', () => {
  it('全部 / 班级 / 未分班', () => {
    expect(groupFilterQuery('')).toEqual({})
    expect(groupFilterQuery('一班')).toEqual({ group_label: '一班' })
    expect(groupFilterQuery(UNGROUPED_FILTER)).toEqual({ ungrouped: 'true' })
  })
})

describe('布置名称预填', () => {
  const templates = {
    manyClasses: (first: string, count: number) => `${first} 等 ${count} 个班`,
    students: (count: number) => `${count} 名学生`,
  }

  it('单班 / 多班 / 仅学生 / 未选', () => {
    expect(defaultSessionName('月考', ['一班'], 0, templates)).toBe('月考 · 一班')
    expect(defaultSessionName('月考', ['一班', '二班'], 2, templates)).toBe('月考 · 一班 等 2 个班')
    expect(defaultSessionName('月考', [], 3, templates)).toBe('月考 · 3 名学生')
    expect(defaultSessionName(' 月考 ', [], 0, templates)).toBe('月考')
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
