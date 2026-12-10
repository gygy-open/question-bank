import { useLocalStorage, usePreferredReducedMotion } from '@vueuse/core'
import { toast } from 'vue-sonner'

/** "Reduce prompts and motion" preference; the OS reduced-motion setting also counts. */
export const useReduceEffects = () => {
  const preference = useLocalStorage('qb-reduce-effects', false)
  const system = usePreferredReducedMotion()
  const active = computed(() => preference.value || system.value === 'reduce')
  return { preference, active }
}

interface MomentOptions {
  description?: string
  action?: { label: string; onClick: () => unknown }
}

/**
 * Key moments (spec 1.2): warm feedback with a next step, limited in frequency.
 * `once` keys are remembered per browser so the same congratulation never repeats.
 */
export const useMoments = () => {
  const { active: reduced } = useReduceEffects()
  const seen = useLocalStorage<string[]>('qb-moments-seen', [])

  const hasSeen = (key: string) => seen.value.includes(key)
  const markSeen = (key: string) => { if (!hasSeen(key)) seen.value = [...seen.value, key] }

  /** Shows a celebratory toast; with reduced effects it becomes a plain, shorter toast. */
  const celebrate = (title: string, options: MomentOptions = {}) => {
    toast.success(title, {
      description: options.description,
      action: options.action,
      duration: reduced.value ? 5000 : 9000,
      class: reduced.value ? undefined : 'qb-moment',
    })
  }

  /** Celebrate only the first time `key` happens; returns whether it fired. */
  const celebrateOnce = (key: string, title: string, options?: MomentOptions) => {
    if (hasSeen(key)) return false
    markSeen(key)
    celebrate(title, options)
    return true
  }

  return { celebrate, celebrateOnce, hasSeen, markSeen, reduced }
}
