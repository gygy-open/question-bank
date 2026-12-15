import { describe, expect, it } from 'vitest'
import { getSubjectColor, getSubjectIcon, getSubjectInitial } from '../subjectAvatar'

describe('subjectAvatar', () => {
  it('maps common subject names to an icon', () => {
    for (const name of ['High School Mathematics', '初中物理', 'Chemistry', '生物', '英语', '语文', '历史', '地理', '信息技术']) {
      expect(getSubjectIcon(name), name).not.toBeNull()
    }
  })

  it('returns null for unknown subjects', () => {
    expect(getSubjectIcon('Zzz Qqq')).toBeNull()
  })

  it('supports explicit icon keys and initial override', () => {
    expect(getSubjectIcon('Zzz Qqq', 'target')).not.toBeNull()
    expect(getSubjectIcon('初中数学', 'initial')).toBeNull()
    expect(getSubjectIcon('初中数学', 'unknown-key')).not.toBeNull()
  })

  it('supports explicit color keys with id fallback', () => {
    expect(getSubjectColor(1, 'emerald')).toBe('bg-emerald-500')
    expect(getSubjectColor(0, null)).toBe('bg-red-500')
    expect(getSubjectColor(0, 'nonexistent')).toBe('bg-red-500')
  })

  it('uses two initials for multi-word Latin names', () => {
    expect(getSubjectInitial('Zzz Qqq Www')).toBe('ZQ')
    expect(getSubjectInitial('Philosophy')).toBe('P')
  })

  it('uses the first character for CJK names', () => {
    expect(getSubjectInitial('哲学')).toBe('哲')
    expect(getSubjectInitial('  ')).toBe('?')
  })
})
