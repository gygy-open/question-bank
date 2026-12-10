/** True on macOS (and iPadOS), where shortcuts use ⌘ and the ⌃⌘S sidebar convention. */
export function isMacPlatform(): boolean {
  if (typeof navigator === 'undefined') return false
  const nav = navigator as Navigator & { userAgentData?: { platform?: string } }
  const platform = nav.userAgentData?.platform || nav.platform || nav.userAgent
  return /mac|iphone|ipad/i.test(platform)
}

/** Formats a shortcut for display, e.g. modKey('K') → "⌘K" on macOS, "Ctrl+K" elsewhere. */
export function modKey(key: string): string {
  return isMacPlatform() ? `⌘${key}` : `Ctrl+${key}`
}

/** ⌥⌘ / Ctrl+Alt shortcut label, e.g. altModKey('I') → "⌥⌘I" or "Ctrl+Alt+I". */
export function altModKey(key: string): string {
  return isMacPlatform() ? `⌥⌘${key}` : `Ctrl+Alt+${key}`
}
