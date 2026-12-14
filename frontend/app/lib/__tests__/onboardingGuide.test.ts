import { describe, expect, it } from 'vitest'
import { buildOnboardingSteps, shouldShowOnboardingChecklist } from '../onboardingGuide'

describe('buildOnboardingSteps', () => {
  const emptyOverview = {
    total_questions: 0,
    knowledge_points: 0,
    tags: 0,
    compositions: 0,
  }

  it('includes AI setup step for admins and omits it for non-admins', () => {
    const adminSteps = buildOnboardingSteps({
      isAdmin: true,
      overview: emptyOverview,
      aiConfigured: false,
    })
    const teacherSteps = buildOnboardingSteps({
      isAdmin: false,
      overview: emptyOverview,
      aiConfigured: false,
    })

    expect(adminSteps.map((s) => s.id)).toEqual(['ai', 'questions', 'syllabus', 'composition'])
    expect(teacherSteps.map((s) => s.id)).toEqual(['questions', 'syllabus', 'composition'])
  })

  it('marks steps completed based on overview counts and aiConfigured', () => {
    const steps = buildOnboardingSteps({
      isAdmin: true,
      overview: {
        total_questions: 5,
        knowledge_points: 0,
        tags: 2,
        compositions: 1,
      },
      aiConfigured: true,
    })

    expect(steps.every((s) => s.completed)).toBe(true)
  })
})

describe('shouldShowOnboardingChecklist', () => {
  it('hides when dismissed or when all steps are completed', () => {
    const incomplete = buildOnboardingSteps({
      isAdmin: false,
      overview: { total_questions: 1, knowledge_points: 0, tags: 0, compositions: 0 },
      aiConfigured: true,
    })
    const complete = buildOnboardingSteps({
      isAdmin: false,
      overview: { total_questions: 1, knowledge_points: 1, tags: 0, compositions: 1 },
      aiConfigured: true,
    })

    expect(shouldShowOnboardingChecklist({ dismissed: false, steps: incomplete })).toBe(true)
    expect(shouldShowOnboardingChecklist({ dismissed: true, steps: incomplete })).toBe(false)
    expect(shouldShowOnboardingChecklist({ dismissed: false, steps: complete })).toBe(false)
  })
})
