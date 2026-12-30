import { describe, expect, it } from 'vitest'
import {
  assignSheet,
  buildSheets,
  carryOwners,
  exifCaptureTime,
  fillByOrder,
  movePage,
  sheetStates,
  skipStudent,
  sortByCaptureTime,
  splitEvery,
  suggestedPageSize,
  toggleSplit,
} from '../captureStack'
import { matchStackKey } from '../shortcuts'
import type { CapturePage, RosterEntry } from '@/types/capture'

function pages(count: number): CapturePage[] {
  return Array.from({ length: count }, (_, i) => ({
    id: i + 1, position: i, source_seq: i, starts_sheet: false, attempt_id: null, assigned_by: null, is_blank: false,
    excluded: false, rotation: 0, width: 10, height: 10, has_image: true, error_code: null, ai_name: null,
  }))
}

function student(attempt: number, attendance = 'present', pageIds: number[] = []): RosterEntry {
  return {
    attempt_id: attempt, display_name: `S${attempt}`, group_label: null, identifier: String(attempt),
    attendance_status: attendance, page_ids: pageIds, submitted_at: null,
  }
}

const owners = (list: CapturePage[]) => buildSheets(list).map((s) => s.attemptId)
const sizes = (list: CapturePage[]) => buildSheets(list).map((s) => s.pages.length)

describe('splitting and ownership', () => {
  const roster = [student(1), student(2), student(3)]
  const filled = fillByOrder(splitEvery(pages(6), 2), roster, { startAttemptId: 1, reverse: false, skipCollected: true })

  it('keeps earlier sheets when re-splitting from a later page', () => {
    const next = splitEvery(filled, 3, 2)
    expect(sizes(next)).toEqual([2, 3, 1])
    expect(owners(next)).toEqual([1, null, null])
  })

  it('keeps the name when pages only move within a sheet', () => {
    const next = movePage(filled, 3, 1)
    expect(buildSheets(next)[1]!.pages.map((p) => p.id)).toEqual([4, 3])
    expect(owners(next)).toEqual([1, 2, 3])
  })

  it('clears the name when a sheet changes, but keeps it when merging one student', () => {
    expect(owners(toggleSplit(filled, 3))).toEqual([null, 3])
    const twice = assignSheet(filled, 3, 1)
    expect(owners(toggleSplit(twice, 3))).toEqual([1, 3])
  })

  it('does not move names across a boundary', () => {
    expect(owners(movePage(filled, 2, 1))).toEqual([null, null, 3])
    expect(carryOwners(filled, filled)).toEqual(filled)
  })
})

describe('filling names by roster order', () => {
  const roster = [student(1), student(2, 'absent'), student(3), student(4, 'present', [99]), student(5), student(6, 'not_submitted')]
  const sheets = splitEvery(pages(3), 1)

  it('skips unavailable and already collected students, forwards or backwards', () => {
    expect(owners(fillByOrder(sheets, roster, { startAttemptId: 1, reverse: false, skipCollected: true }))).toEqual([1, 3, 5])
    expect(owners(fillByOrder(sheets, roster, { startAttemptId: 5, reverse: true, skipCollected: false }))).toEqual([5, 4, 3])
  })

  it('shifts later sheets when a student did not hand in', () => {
    const filled = fillByOrder(sheets, roster, { startAttemptId: 1, reverse: false, skipCollected: true })
    expect(owners(skipStudent(filled, roster, 1, { reverse: false, skipCollected: true }))).toEqual([1, 5, null])
  })
})

describe('sheet problems', () => {
  it('separates blockers from reminders', () => {
    let list = splitEvery(pages(5), 2)
    list = assignSheet(assignSheet(list, 1, 1), 3, 1)
    list = list.map((p) => (p.id === 5 ? { ...p, is_blank: true } : p))
    const states = sheetStates({ pages: list, roster: [student(1, 'present', [7])], max_pages: 12 })
    expect(states[0]!.blockers).toEqual(['duplicate'])
    expect(states[0]!.warnings).toEqual(['existing'])
    expect(states[2]!.blockers).toEqual(['unassigned'])
    expect(states[2]!.warnings).toEqual(['pageCount', 'blank'])
  })

  it('suggests a page size only when the stack divides evenly', () => {
    const roster = [student(1), student(2), student(3, 'excused')]
    expect(suggestedPageSize(8, roster)).toBe(4)
    expect(suggestedPageSize(9, roster)).toBeNull()
  })
})

function jpegTakenAt(time: string): Uint8Array<ArrayBuffer> {
  const text = new TextEncoder().encode(`${time}\0`)
  const tiff = new DataView(new ArrayBuffer(8 + 18 + 18 + text.length))
  tiff.setUint16(0, 0x4d4d)
  tiff.setUint16(2, 42)
  tiff.setUint32(4, 8)
  tiff.setUint16(8, 1)
  tiff.setUint16(10, 0x8769)
  tiff.setUint16(12, 4)
  tiff.setUint32(14, 1)
  tiff.setUint32(18, 26)
  tiff.setUint16(26, 1)
  tiff.setUint16(28, 0x9003)
  tiff.setUint16(30, 2)
  tiff.setUint32(32, text.length)
  tiff.setUint32(36, 44)
  new Uint8Array(tiff.buffer).set(text, 44)
  const header = [0xff, 0xd8, 0xff, 0xe1, 0, tiff.byteLength + 8, 0x45, 0x78, 0x69, 0x66, 0, 0]
  return new Uint8Array([...header, ...new Uint8Array(tiff.buffer)])
}

describe('photo order', () => {
  it('sorts by capture time, falling back to names when any photo has none', async () => {
    expect(exifCaptureTime(jpegTakenAt('2026:01:02 08:00:00').buffer as ArrayBuffer)).toBe('2026:01:02 08:00:00.0')
    const late = new File([jpegTakenAt('2026:01:02 09:00:00')], 'a.jpg')
    const early = new File([jpegTakenAt('2026:01:02 08:00:00')], 'b.jpg')
    expect((await sortByCaptureTime([late, early])).map((f) => f.name)).toEqual(['b.jpg', 'a.jpg'])
    const plain = new File(['x'], 'p10.jpg')
    const other = new File(['x'], 'p2.jpg')
    expect((await sortByCaptureTime([plain, other])).map((f) => f.name)).toEqual(['p2.jpg', 'p10.jpg'])
  })
})

it('maps review keys without touching browser or app shortcuts', () => {
  const key = (code: string, mods: Partial<Record<'metaKey' | 'ctrlKey' | 'altKey' | 'shiftKey', boolean>> = {}) =>
    matchStackKey({ code, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, ...mods }, false)
  expect(key('Enter')).toBe('accept')
  expect(key('Enter', { ctrlKey: true })).toBe('confirm')
  expect(key('Backspace', { shiftKey: true })).toBe('excludeSheet')
  expect(key('KeyR', { ctrlKey: true })).toBeNull()
  expect(key('ArrowLeft', { altKey: true })).toBeNull()
})
