import type { InjectionKey } from 'vue'
import { useMediaQuery } from '@vueuse/core'
import { useGlobalChat } from '@/composables/useGlobalChat'

export const INSPECTOR_TARGET_ID = 'qb-inspector-target'
/** Page toolbar row of the default layout: spans the page content and its inspector. */
export const TOOLBAR_TARGET_ID = 'qb-toolbar-target'
/** Provided by layouts that host the page toolbar row; PageHeader renders inline elsewhere. */
export const PAGE_TOOLBAR_KEY: InjectionKey<boolean> = Symbol('page-toolbar-slot')

/** Below this width the inspector is a sheet and the AI assistant a full-screen sheet. */
export const COMPACT_QUERY = '(max-width: 1023px)'
/** From this width the inspector stays beside the AI assistant; below it, opening AI folds the inspector away. */
const ROOMY_QUERY = '(min-width: 1500px)'

/**
 * Two independent right-hand surfaces:
 * - the inspector is part of the page (only pages rendering an <Inspector> have one), a column next to the content;
 * - the AI assistant is global (useGlobalChat) and docks at the window's right edge.
 * When both don't fit, the inspector yields to AI temporarily and comes back when AI closes.
 */
export const useRightPane = () => {
  const chat = useGlobalChat()
  const compact = useMediaQuery(COMPACT_QUERY)
  const roomy = useMediaQuery(ROOMY_QUERY)
  // User preference (⌥⌘I), persisted for the session; the column is shown by default.
  const inspectorHidden = useState('inspector-hidden', () => false)
  const inspectorSheetOpen = useState('inspector-sheet-open', () => false)
  const inspectorProviders = useState('right-pane-inspector-providers', () => 0)

  const hasInspector = computed(() => inspectorProviders.value > 0)
  /** The inspector column is visible (desktop only; compact widths use the sheet). */
  const inspectorShown = computed(() =>
    hasInspector.value && !compact.value && !inspectorHidden.value && (!chat.isOpen.value || roomy.value),
  )
  /** Anything is docked on the right (the layout uses this to give the content room). */
  const isOpen = computed(() => inspectorShown.value || (chat.isOpen.value && !compact.value))

  /** A page item was activated: on compact widths bring up the inspector sheet. */
  const revealInspector = () => {
    if (compact.value && hasInspector.value) inspectorSheetOpen.value = true
  }
  const toggleInspector = () => {
    if (compact.value) inspectorSheetOpen.value = !inspectorSheetOpen.value
    else if (chat.isOpen.value && !roomy.value) {
      // Asking for the inspector while AI has the space: the user wants the inspector now.
      chat.close()
      inspectorHidden.value = false
    } else inspectorHidden.value = !inspectorHidden.value
  }

  /** Explicit "Show properties": bring the inspector up whatever its current state. */
  const showInspector = () => {
    if (compact.value) inspectorSheetOpen.value = true
    else if (!inspectorShown.value) toggleInspector()
  }

  const registerInspector = () => { inspectorProviders.value++ }
  const unregisterInspector = () => {
    inspectorProviders.value = Math.max(0, inspectorProviders.value - 1)
    if (inspectorProviders.value === 0) inspectorSheetOpen.value = false
  }

  return { compact, hasInspector, inspectorShown, inspectorSheetOpen, isOpen, revealInspector, showInspector, toggleInspector, registerInspector, unregisterInspector }
}
