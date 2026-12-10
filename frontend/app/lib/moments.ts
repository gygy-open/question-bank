/** Question-count milestones worth a word of recognition (spec 1.2). */
export const QUESTION_MILESTONES = [100, 500, 1000, 2000, 5000, 10000]

/** The highest milestone passed when going from `previous` to `current`, if any. */
export function crossedMilestone(previous: number, current: number, steps: number[] = QUESTION_MILESTONES): number | null {
  let hit: number | null = null
  for (const step of steps) if (previous < step && current >= step) hit = step
  return hit
}

export type DayPeriod = 'morning' | 'afternoon' | 'evening' | 'night'

/** Greeting period for the given local hour. */
export function dayPeriod(hour: number): DayPeriod {
  if (hour >= 5 && hour < 12) return 'morning'
  if (hour >= 12 && hour < 18) return 'afternoon'
  if (hour >= 18 && hour < 23) return 'evening'
  return 'night'
}
