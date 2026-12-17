import { useEventListener } from '@vueuse/core'
import { isMacPlatform } from '@/lib/platform'
import { hasOpenModal, matchHelpShortcut, matchShortcut, shortcutAllowedIn } from '@/lib/shortcuts'
import { useGlobalChat } from '@/composables/useGlobalChat'

type NewHandler = () => unknown
const newHandlers: NewHandler[] = []

/**
 * Register the active page's "New" (⌘N / Ctrl+N) action. Pages are kept alive, so the handler
 * is only live while the page is active.
 */
export function useNewShortcut(handler: NewHandler) {
  const add = () => { if (!newHandlers.includes(handler)) newHandlers.push(handler) }
  const remove = () => {
    const i = newHandlers.indexOf(handler)
    if (i >= 0) newHandlers.splice(i, 1)
  }
  onMounted(add)
  onActivated(add)
  onDeactivated(remove)
  onBeforeUnmount(remove)
}

/** Focuses the visible page search field (marked with data-page-search). */
function focusPageSearch(): boolean {
  const fields = Array.from(document.querySelectorAll<HTMLElement>('[data-page-search]'))
  const field = fields.find(el => el.offsetParent !== null)
  if (!field) return false
  const input = field.matches('input, textarea') ? field : field.querySelector<HTMLElement>('input, textarea')
  input?.focus()
  ;(input as HTMLInputElement | null)?.select?.()
  return !!input
}

/** Global app shortcuts; mount once per layout. */
export function useGlobalShortcuts() {
  const router = useRouter()
  const pane = useRightPane()
  const chat = useGlobalChat()
  const { quickGuideOpen } = useOnboardingGuide()
  const isMac = isMacPlatform()

  useEventListener('keydown', (e: KeyboardEvent) => {
    if (e.defaultPrevented || e.repeat) return
    // Yield global shortcuts while a modal Dialog/Sheet/AlertDialog is open so
    // layout-level modals cannot stack behind a page modal.
    if (hasOpenModal()) return
    if (matchHelpShortcut(e, e.target)) {
      e.preventDefault()
      quickGuideOpen.value = !quickGuideOpen.value
      return
    }
    const action = matchShortcut(e, isMac)
    if (!action || !shortcutAllowedIn(action, e.target)) return
    switch (action) {
      case 'settings':
        e.preventDefault()
        if (!router.currentRoute.value.path.startsWith('/settings')) router.push('/settings')
        break
      case 'search':
        // Without a page search field, fall through to the browser's own find.
        if (focusPageSearch()) e.preventDefault()
        break
      case 'new': {
        const handler = newHandlers[newHandlers.length - 1]
        if (handler) {
          e.preventDefault()
          handler()
        }
        break
      }
      case 'inspector':
        if (pane.hasInspector.value) {
          e.preventDefault()
          pane.toggleInspector()
        }
        break
      case 'ai':
        e.preventDefault()
        chat.toggle()
        break
    }
  })
}
