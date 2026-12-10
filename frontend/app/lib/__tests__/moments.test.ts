import { describe, expect, it } from 'vitest'
import { crossedMilestone, dayPeriod } from '../moments'

describe('crossedMilestone', () => {
  it('reports the highest milestone passed, only when crossing it', () => {
    expect(crossedMilestone(98, 103)).toBe(100)
    expect(crossedMilestone(100, 140)).toBeNull()
    expect(crossedMilestone(90, 1200)).toBe(1000)
    expect(crossedMilestone(1200, 90)).toBeNull()
  })
})

describe('dayPeriod', () => {
  it('maps hours to greeting periods', () => {
    expect([5, 11, 12, 17, 18, 22, 23, 3].map(dayPeriod)).toEqual(
      ['morning', 'morning', 'afternoon', 'afternoon', 'evening', 'evening', 'night', 'night'],
    )
  })
})
