export type ShortcutAction = 'settings' | 'search' | 'new' | 'inspector' | 'ai'

type KeyLike = Pick<KeyboardEvent, 'code' | 'metaKey' | 'ctrlKey' | 'altKey' | 'shiftKey'>

/**
 * Global shortcuts (spec 6.5): ⌘, ⌘F ⌘N ⌥⌘I ⌘J on macOS; Ctrl+, Ctrl+F Ctrl+N Ctrl+Alt+I Ctrl+J elsewhere.
 * Letters are matched by `code`, because ⌥ changes `key` on macOS.
 */
export function matchShortcut(e: KeyLike, isMac: boolean): ShortcutAction | null {
  if (e.shiftKey) return null
  // The primary modifier must be exactly ⌘ on macOS / Ctrl elsewhere (⌃⌘ combos belong to others, e.g. ⌃⌘S).
  const primary = isMac ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey
  if (!primary) return null
  if (e.altKey) return e.code === 'KeyI' ? 'inspector' : null
  switch (e.code) {
    case 'Comma': return 'settings'
    case 'KeyF': return 'search'
    case 'KeyN': return 'new'
    case 'KeyJ': return 'ai'
    default: return null
  }
}

/** Rich text and formula editors own their key bindings; plain inputs don't bind these keys. */
export function isRichEditable(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  return !!el?.closest?.('[contenteditable="true"], .ProseMirror, math-field')
}

/** Settings stays available everywhere; everything else yields to rich editors. */
export function shortcutAllowedIn(action: ShortcutAction, target: EventTarget | null): boolean {
  return action === 'settings' || !isRichEditable(target)
}

/** List keys (Space, arrows…) apply only when nothing else has focus or a list row itself is focused. */
export function isListKeyTarget(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  if (!el || el === document.body || el === document.documentElement) return true
  return !!el.matches?.('[data-list-row]')
}
