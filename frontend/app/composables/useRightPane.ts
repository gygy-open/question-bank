import { useGlobalChat } from '@/composables/useGlobalChat'

export type RightPaneMode = 'inspector' | 'ai'

export const INSPECTOR_TARGET_ID = 'qb-inspector-target'

/**
 * The right pane hosts either the page inspector or the AI assistant — never both.
 * AI open state stays in useGlobalChat (persisted); the inspector is available only
 * while the active page renders an <Inspector>.
 */
export const useRightPane = () => {
  const chat = useGlobalChat()
  const inspectorWanted = useState('right-pane-inspector-open', () => true)
  const inspectorProviders = useState('right-pane-inspector-providers', () => 0)

  const hasInspector = computed(() => inspectorProviders.value > 0)
  const mode = computed<RightPaneMode | null>(() => {
    if (chat.isOpen.value) return 'ai'
    if (hasInspector.value && inspectorWanted.value) return 'inspector'
    return null
  })
  const isOpen = computed(() => mode.value !== null)

  const openInspector = () => {
    inspectorWanted.value = true
    if (chat.isOpen.value) chat.close()
  }
  const openAi = () => {
    if (!chat.isOpen.value) chat.open()
  }
  const close = () => {
    if (chat.isOpen.value) chat.close()
    inspectorWanted.value = false
  }
  const toggleInspector = () => {
    if (mode.value === 'inspector') inspectorWanted.value = false
    else openInspector()
  }
  const setMode = (next: RightPaneMode) => (next === 'ai' ? openAi() : openInspector())

  const registerInspector = () => { inspectorProviders.value++ }
  const unregisterInspector = () => { inspectorProviders.value = Math.max(0, inspectorProviders.value - 1) }

  return { mode, isOpen, hasInspector, openInspector, openAi, close, toggleInspector, setMode, registerInspector, unregisterInspector }
}
