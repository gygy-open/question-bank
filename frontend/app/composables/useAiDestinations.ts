import type { EffectiveAiDestinations } from '@/types/ai-config'

// Cached per session; call refresh() where the user is about to send content.
export const useAiDestinations = () => {
  const effective = useState<EffectiveAiDestinations | null>('ai-destinations', () => null)
  const { $api } = useNuxtApp()
  const refresh = async () => {
    try {
      effective.value = await $api<EffectiveAiDestinations>('/ai-config/me/effective')
    } catch {
      effective.value = null
    }
  }
  return { effective, refresh }
}
