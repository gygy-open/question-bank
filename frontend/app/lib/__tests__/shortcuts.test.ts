import { describe, expect, it } from 'vitest'
import { hasOpenModal, isListKeyTarget, matchHelpShortcut, matchListKey, matchShortcut } from '../shortcuts'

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

describe('list keys', () => {
  it('maps navigation, selection and actions without stealing modified browser shortcuts', () => {
    expect(matchListKey(key('ArrowDown'), true)).toBe('next')
    expect(matchListKey(key('ArrowUp', { shiftKey: true }), true)).toBe('extendPrev')
    expect(matchListKey(key('Enter'), false)).toBe('open')
    expect(matchListKey(key('Space'), false)).toBe('preview')
    expect(matchListKey(key('KeyB'), false)).toBe('basket')
    expect(matchListKey(key('Escape'), false)).toBe('clearSelection')
    expect(matchListKey(key('KeyA', { metaKey: true }), true)).toBe('selectAll')
    expect(matchListKey(key('KeyA', { ctrlKey: true }), false)).toBe('selectAll')
    expect(matchListKey(key('KeyA', { ctrlKey: true }), true)).toBeNull()
    expect(matchListKey(key('Backspace', { metaKey: true }), true)).toBe('delete')
    expect(matchListKey(key('KeyB', { shiftKey: true }), false)).toBeNull()
    expect(matchListKey(key('KeyC', { metaKey: true }), true)).toBeNull()
  })
})

describe('help shortcut', () => {
  it('matches ? outside inputs and rich editors', () => {
    document.body.innerHTML = '<input id="i"><div class="ProseMirror" contenteditable="true"><p>hi</p></div><button id="b">ok</button>'
    const input = document.getElementById('i')
    const editor = document.querySelector('.ProseMirror p')
    const button = document.getElementById('b')
    const helpEvent = { key: '?', metaKey: false, ctrlKey: false, altKey: false }

    expect(matchHelpShortcut(helpEvent, document.body)).toBe(true)
    expect(matchHelpShortcut(helpEvent, button)).toBe(true)
    expect(matchHelpShortcut(helpEvent, input)).toBe(false)
    expect(matchHelpShortcut(helpEvent, editor)).toBe(false)
    expect(matchHelpShortcut({ ...helpEvent, metaKey: true }, document.body)).toBe(false)
  })
})

describe('hasOpenModal', () => {
  it('detects open dialog/sheet and alertdialog layers while ignoring closed dialogs and popovers', () => {
    document.body.innerHTML = ''
    expect(hasOpenModal()).toBe(false)

    document.body.innerHTML = '<div role="dialog" data-state="closed"></div><div data-state="open"></div>'
    expect(hasOpenModal()).toBe(false)

    document.body.innerHTML = '<div role="dialog" data-state="open"></div>'
    expect(hasOpenModal()).toBe(true)

    document.body.innerHTML = '<div role="alertdialog" data-state="open"></div>'
    expect(hasOpenModal()).toBe(true)
  })
})
