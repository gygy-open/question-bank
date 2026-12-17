import { describe, expect, it } from 'vitest'
import { APP_NAV, isNavItemActive } from '../appNav'

const item = (key: string) => APP_NAV.flatMap((g) => g.items).find((i) => i.key === key)!

describe('isNavItemActive', () => {
  it('matches the dashboard only on the root path', () => {
    expect(isNavItemActive(item('dashboard'), '/')).toBe(true)
    expect(isNavItemActive(item('dashboard'), '/questions')).toBe(false)
  })

  it('keeps a destination active on its detail pages but not on sibling prefixes', () => {
    expect(isNavItemActive(item('materials'), '/materials/3/edit')).toBe(true)
    expect(isNavItemActive(item('my-compositions'), '/compositions/me')).toBe(true)
    expect(isNavItemActive(item('my-compositions'), '/compositions/shared-with-me')).toBe(false)
    expect(isNavItemActive(item('imports'), '/import/smart')).toBe(true)
    expect(isNavItemActive(item('assessments'), '/assessments/sessions/12')).toBe(true)
  })

  it('lists every destination exactly once', () => {
    const paths = APP_NAV.flatMap((g) => g.items.map((i) => i.to))
    expect(new Set(paths).size).toBe(paths.length)
    expect(paths).toHaveLength(11)
  })

  it('places the subject selector on the bank group and absorbs syllabus items', () => {
    const bank = APP_NAV.find((g) => g.key === 'bank')
    expect(bank?.header).toBe('subject-selector')
    expect(bank?.items.map((i) => i.key)).toEqual([
      'questions',
      'materials',
      'media',
      'knowledge-points',
      'tags',
    ])
  })
})
