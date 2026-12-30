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

/** Single-key shortcuts (like `?`) yield to inputs, selects, textareas, and rich editors. */
export function isTextInputTarget(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  if (!el?.closest) return false
  return isRichEditable(el) || !!el.closest('input, textarea, select')
}

export function matchHelpShortcut(
  e: Pick<KeyboardEvent, 'key' | 'metaKey' | 'ctrlKey' | 'altKey'>,
  target: EventTarget | null,
): boolean {
  if (e.metaKey || e.ctrlKey || e.altKey) return false
  if (e.key !== '?') return false
  return !isTextInputTarget(target)
}

/**
 * Whether any modal Dialog / Sheet / AlertDialog is currently open.
 * Global shortcuts yield while a modal is active so layout-level modals
 * (e.g. CommandPalette, QuickGuideDialog, mobile ChatSidePanel) cannot stack
 * behind an already-open page-level modal of the same z-index.
 */
export function hasOpenModal(
  root: Pick<Document, 'querySelector'> | null = typeof document !== 'undefined' ? document : null,
): boolean {
  return !!root?.querySelector('[role="dialog"][data-state="open"], [role="alertdialog"][data-state="open"]')
}

/** List keys (Space, arrows…) apply only when nothing else has focus or a list row itself is focused. */
export function isListKeyTarget(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  if (!el || el === document.body || el === document.documentElement) return true
  return !!el.matches?.('[data-list-row]')
}

export type StackKey =
  | 'nextSheet' | 'prevSheet' | 'nextPage' | 'prevPage' | 'accept' | 'pick' | 'zoom' | 'rotate'
  | 'split' | 'excludePage' | 'excludeSheet' | 'nextIssue' | 'confirm'

/** Keys of the answer sheet stack review page (assessment-grading.md §6.8.5). ⌘↩ / Ctrl+↩ opens the confirm dialog. */
export function matchStackKey(e: KeyLike, isMac: boolean): StackKey | null {
  if (e.altKey) return null
  const primary = isMac ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey
  const enter = e.code === 'Enter' || e.code === 'NumpadEnter'
  if (primary) return enter && !e.shiftKey ? 'confirm' : null
  if (e.metaKey || e.ctrlKey) return null
  if (e.shiftKey) return e.code === 'Backspace' || e.code === 'Delete' ? 'excludeSheet' : null
  if (enter) return 'accept'
  switch (e.code) {
    case 'ArrowDown': return 'nextSheet'
    case 'ArrowUp': return 'prevSheet'
    case 'ArrowRight': return 'nextPage'
    case 'ArrowLeft': return 'prevPage'
    case 'KeyS': return 'pick'
    case 'Space': return 'zoom'
    case 'KeyR': return 'rotate'
    case 'KeyD': return 'split'
    case 'Delete':
    case 'Backspace': return 'excludePage'
    case 'KeyP': return 'nextIssue'
    default: return null
  }
}

export type ListAction =
  | 'next' | 'prev' | 'extendNext' | 'extendPrev'
  | 'open' | 'preview' | 'delete' | 'basket' | 'selectAll' | 'clearSelection'

/**
 * Keys for a focused list (question library): ↑↓ move, ⇧↑↓ extend the selection, ↩ open, Space Quick Look,
 * Delete / ⌫ (⌘⌫ on macOS) delete, B basket, ⌘A / Ctrl+A select the page, Esc clear the selection.
 */
export function matchListKey(e: KeyLike, isMac: boolean): ListAction | null {
  if (e.altKey) return null
  const primary = isMac ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey
  if (primary) {
    if (e.shiftKey) return null
    if (e.code === 'KeyA') return 'selectAll'
    if (isMac && e.code === 'Backspace') return 'delete'
    return null
  }
  if (e.metaKey || e.ctrlKey) return null
  if (e.code === 'ArrowDown') return e.shiftKey ? 'extendNext' : 'next'
  if (e.code === 'ArrowUp') return e.shiftKey ? 'extendPrev' : 'prev'
  if (e.shiftKey) return null
  switch (e.code) {
    case 'Enter':
    case 'NumpadEnter': return 'open'
    case 'Space': return 'preview'
    case 'Delete':
    case 'Backspace': return 'delete'
    case 'KeyB': return 'basket'
    case 'Escape': return 'clearSelection'
    default: return null
  }
}
