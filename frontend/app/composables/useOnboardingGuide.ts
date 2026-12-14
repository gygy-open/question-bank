import { useLocalStorage } from '@vueuse/core'
import { WORKSPACE_HINT_KEYS } from '@/lib/onboardingGuide'

export const useOnboardingGuide = () => {
  const checklistDismissed = useLocalStorage('qb-onboarding-checklist-dismissed', false)
  const seenMoments = useLocalStorage<string[]>('qb-moments-seen', [])
  const quickGuideOpen = useState('quick-guide-open', () => false)

  const dismissChecklist = () => {
    checklistDismissed.value = true
  }

  const reopenChecklist = () => {
    checklistDismissed.value = false
  }

  const openQuickGuide = () => {
    quickGuideOpen.value = true
  }

  const closeQuickGuide = () => {
    quickGuideOpen.value = false
  }

  const resetWorkspaceHints = () => {
    const hintSet = new Set<string>(WORKSPACE_HINT_KEYS)
    seenMoments.value = seenMoments.value.filter((key) => !hintSet.has(key))
  }

  return {
    checklistDismissed,
    quickGuideOpen,
    dismissChecklist,
    reopenChecklist,
    openQuickGuide,
    closeQuickGuide,
    resetWorkspaceHints,
  }
}
