import type { DashboardOverview } from '@/types/dashboard'

export type OnboardingStepId = 'ai' | 'questions' | 'syllabus' | 'composition'

export interface OnboardingStep {
  id: OnboardingStepId
  titleKey: string
  descriptionKey: string
  actionLabelKey: string
  to: string
  completed: boolean
}

export interface BuildOnboardingStepsInput {
  isAdmin: boolean
  overview: Pick<DashboardOverview, 'total_questions' | 'knowledge_points' | 'tags' | 'compositions'>
  aiConfigured: boolean
}

export const WORKSPACE_HINT_KEYS = [
  'hint-questions-workspace',
  'hint-composition-editor',
] as const

export type WorkspaceHintKey = typeof WORKSPACE_HINT_KEYS[number]

export function buildOnboardingSteps({
  isAdmin,
  overview,
  aiConfigured,
}: BuildOnboardingStepsInput): OnboardingStep[] {
  const steps: OnboardingStep[] = []

  if (isAdmin) {
    steps.push({
      id: 'ai',
      titleKey: 'onboardingGuide.steps.ai.title',
      descriptionKey: 'onboardingGuide.steps.ai.description',
      actionLabelKey: 'onboardingGuide.steps.ai.action',
      to: '/settings/global-ai',
      completed: aiConfigured,
    })
  }

  steps.push(
    {
      id: 'questions',
      titleKey: 'onboardingGuide.steps.questions.title',
      descriptionKey: 'onboardingGuide.steps.questions.description',
      actionLabelKey: 'onboardingGuide.steps.questions.action',
      to: '/imports?new=1',
      completed: overview.total_questions > 0,
    },
    {
      id: 'syllabus',
      titleKey: 'onboardingGuide.steps.syllabus.title',
      descriptionKey: 'onboardingGuide.steps.syllabus.description',
      actionLabelKey: 'onboardingGuide.steps.syllabus.action',
      to: '/knowledge-points',
      completed: overview.knowledge_points > 0 || overview.tags > 0,
    },
    {
      id: 'composition',
      titleKey: 'onboardingGuide.steps.composition.title',
      descriptionKey: 'onboardingGuide.steps.composition.description',
      actionLabelKey: 'onboardingGuide.steps.composition.action',
      to: '/compositions/personal',
      completed: overview.compositions > 0,
    },
  )

  return steps
}

export function shouldShowOnboardingChecklist({
  dismissed,
  steps,
}: {
  dismissed: boolean
  steps: OnboardingStep[]
}): boolean {
  if (dismissed) return false
  return steps.some((step) => !step.completed)
}
