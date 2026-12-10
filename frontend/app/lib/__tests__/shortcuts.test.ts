import { describe, expect, it } from 'vitest'
import { isListKeyTarget, matchShortcut } from '../shortcuts'

const key = (code: string, mods: Partial<Record<'metaKey' | 'ctrlKey' | 'altKey' | 'shiftKey', boolean>> = {}) => ({
  code, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, ...mods,
})

describe('matchShortcut', () => {
  it('uses ⌘ on macOS and Ctrl elsewhere', () => {
    expect(matchShortcut(key('Comma', { metaKey: true }), true)).toBe('settings')
    expect(matchShortcut(key('Comma', { ctrlKey: true }), true)).toBeNull()
    expect(matchShortcut(key('KeyF', { ctrlKey: true }), false)).toBe('search')
    expect(matchShortcut(key('KeyF', { metaKey: true }), false)).toBeNull()
  })

  it('maps the inspector to ⌥⌘I / Ctrl+Alt+I and leaves other alt combos alone', () => {
    expect(matchShortcut(key('KeyI', { metaKey: true, altKey: true }), true)).toBe('inspector')
    expect(matchShortcut(key('KeyI', { ctrlKey: true, altKey: true }), false)).toBe('inspector')
    expect(matchShortcut(key('KeyJ', { metaKey: true, altKey: true }), true)).toBeNull()
    expect(matchShortcut(key('KeyI', { metaKey: true }), true)).toBeNull()
  })

  it('ignores ⌃⌘ and shifted combos', () => {
    expect(matchShortcut(key('KeyN', { metaKey: true, ctrlKey: true }), true)).toBeNull()
    expect(matchShortcut(key('KeyJ', { ctrlKey: true, shiftKey: true }), false)).toBeNull()
    expect(matchShortcut(key('KeyN', { ctrlKey: true }), false)).toBe('new')
    expect(matchShortcut(key('KeyJ', { metaKey: true }), true)).toBe('ai')
  })
})

describe('list key target', () => {
  it('accepts the page body and a focused list row, but not controls inside the row', () => {
    document.body.innerHTML = '<div data-list-row tabindex="-1"><button>edit</button><input></div>'
    const row = document.querySelector('[data-list-row]')
    expect(isListKeyTarget(document.body)).toBe(true)
    expect(isListKeyTarget(row)).toBe(true)
    expect(isListKeyTarget(row!.querySelector('button'))).toBe(false)
    expect(isListKeyTarget(row!.querySelector('input'))).toBe(false)
  })
})
