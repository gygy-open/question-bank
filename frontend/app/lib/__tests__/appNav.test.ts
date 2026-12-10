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
    expect(isNavItemActive(item('shared'), '/compositions/shared/12')).toBe(true)
    expect(isNavItemActive(item('shared'), '/compositions/personal')).toBe(false)
    expect(isNavItemActive(item('imports'), '/import/smart')).toBe(true)
  })

  it('lists every destination exactly once', () => {
    const paths = APP_NAV.flatMap((g) => g.items.map((i) => i.to))
    expect(new Set(paths).size).toBe(paths.length)
    expect(paths).toHaveLength(9)
  })
})
