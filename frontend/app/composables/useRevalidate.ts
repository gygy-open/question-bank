import { onActivated, onDeactivated, ref, watch, type Ref } from 'vue'
import { useEventListener } from '@vueuse/core'

// visibilitychange and focus usually fire together when the window comes back.
export const REVALIDATE_FOCUS_DEDUPE_MS = 2000

/**
 * Keep read-only data fresh without tracking who changed it (editor, import worker, AI, other users):
 * re-run the same request when a kept-alive page is shown again or the window regains focus.
 * The query itself is untouched, so filters and the current page are preserved.
 *
 * `revalidating` marks these background refreshes so callers keep showing the current rows
 * instead of a loading skeleton.
 */
export function useRevalidate(refresh: () => Promise<unknown>, status: Ref<string>) {
  const revalidating = ref(false)
  let active = true
  let lastFetchedAt = 0
  watch(status, (s) => { if (s === 'success' || s === 'error') lastFetchedAt = Date.now() }, { immediate: true })

  const revalidate = async () => {
    // Never-fetched (immediate: false) or in-flight requests are left to their owner.
    if (status.value === 'idle' || status.value === 'pending') return
    revalidating.value = true
    try {
      await refresh()
    } finally {
      revalidating.value = false
    }
  }

  // Key off a real deactivation rather than counting activations: when this is registered after an
  // `await` in async setup, the first-mount activation has already passed and never reaches us.
  onActivated(() => {
    if (!active) revalidate()
    active = true
  })
  onDeactivated(() => { active = false })

  const onWindowBack = () => {
    if (!active || document.visibilityState !== 'visible') return
    if (Date.now() - lastFetchedAt < REVALIDATE_FOCUS_DEDUPE_MS) return
    revalidate()
  }
  useEventListener(document, 'visibilitychange', onWindowBack)
  useEventListener(window, 'focus', onWindowBack)

  return { revalidating, revalidate }
}
