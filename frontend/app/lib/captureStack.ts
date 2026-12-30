/** 整叠收卷的纯逻辑:分份、归属、按名单顺序填名、问题判定与文件排序。 */

import type { AssignedBy, CaptureBatch, CaptureBatchDetail, CapturePage, RosterEntry } from '@/types/capture'

// region 路径

export const captureBatchesPath = (sessionId: number) => `/assessment-sessions/${sessionId}/capture-batches`
export const captureBatchPath = (batchId: number) => `/capture-batches/${batchId}`
export const captureBatchPageUrl = (pageId: number, thumb = false) =>
  `/api/v1/capture-batch-pages/${pageId}/content${thumb ? '?thumb=true' : ''}`
export const stackRoute = (sessionId: number, batchId?: number) =>
  `/assessments/sessions/${sessionId}/stack${batchId ? `?batch=${batchId}` : ''}`

/** 未处理完的整叠答卷数与页数。 */
export function summarizeStacks(batches: Array<Pick<CaptureBatch, 'status' | 'pending_pages' | 'source_page_count'>>) {
  return {
    batches: batches.length,
    pages: batches.reduce((sum, b) => sum + (b.status === 'processing' ? b.source_page_count ?? 0 : b.pending_pages), 0),
  }
}

// endregion

// region 分份与归属

export interface Sheet {
  /** 分隔页的 id,用作稳定的键。 */
  id: number
  head: CapturePage
  pages: CapturePage[]
  attemptId: number | null
  assignedBy: AssignedBy | null
}

/** 按分隔页切成份;尚未分开时返回空数组。 */
export function buildSheets(pages: CapturePage[]): Sheet[] {
  if (!pages.some((p) => p.starts_sheet)) return []
  const sheets: Sheet[] = []
  for (const page of pages) {
    if (page.starts_sheet || sheets.length === 0) {
      sheets.push({ id: page.id, head: page, pages: [], attemptId: page.attempt_id, assignedBy: page.assigned_by })
    }
    sheets[sheets.length - 1]!.pages.push(page)
  }
  return sheets
}

export const includedPages = (sheet: Sheet) => sheet.pages.filter((p) => !p.excluded)

const sheetKey = (ids: number[]) => [...ids].sort((a, b) => a - b).join(',')

/**
 * 分份或页序变化后重新安放归属:页面没变的份(只调了页序)沿用原归属;
 * 范围变了就清空由老师重选,除非它由原本就属于同一人的几份合并而成。
 */
export function carryOwners(before: CapturePage[], after: CapturePage[]): CapturePage[] {
  const oldSheets = buildSheets(before)
  const byKey = new Map(oldSheets.map((s) => [sheetKey(s.pages.map((p) => p.id)), s]))
  const owners = new Map<number, { attempt_id: number; assigned_by: AssignedBy | null }>()
  for (const sheet of buildSheets(after)) {
    const ids = sheet.pages.map((p) => p.id)
    let source = byKey.get(sheetKey(ids))
    if (!source) {
      const members = new Set(ids)
      const parts = oldSheets.filter((s) => s.pages.every((p) => members.has(p.id)))
      const covered = parts.reduce((sum, s) => sum + s.pages.length, 0)
      if (covered === ids.length && parts.length > 1 && parts.every((s) => s.attemptId === parts[0]!.attemptId)) source = parts[0]
    }
    if (source?.attemptId != null) owners.set(sheet.id, { attempt_id: source.attemptId, assigned_by: source.assignedBy })
  }
  return after.map((page) => {
    const owner = owners.get(page.id)
    return { ...page, attempt_id: owner?.attempt_id ?? null, assigned_by: owner?.assigned_by ?? null }
  })
}

/** 从 fromIndex 起每 size 页一份,之前的分法不变。 */
export function splitEvery(pages: CapturePage[], size: number, fromIndex = 0): CapturePage[] {
  if (size < 1) return pages
  const next = pages.map((page, index) => {
    if (index < fromIndex) return { ...page, starts_sheet: page.starts_sheet || index === 0 }
    return { ...page, starts_sheet: (index - fromIndex) % size === 0 }
  })
  return carryOwners(pages, next)
}

/** 从这一页分开;已经是分隔页时和上一份合并。第一页总是分隔页。 */
export function toggleSplit(pages: CapturePage[], pageId: number): CapturePage[] {
  const next = pages.map((page, index) => ({
    ...page,
    starts_sheet: index === 0 || (page.id === pageId ? !page.starts_sheet : page.starts_sheet),
  }))
  return carryOwners(pages, next)
}

/** 页面前移或后移一位;分隔位置不动,因此同一份内调序时首页随之改变。 */
export function movePage(pages: CapturePage[], pageId: number, offset: -1 | 1): CapturePage[] {
  const from = pages.findIndex((p) => p.id === pageId)
  const to = from + offset
  if (from < 0 || to < 0 || to >= pages.length) return pages
  const starts = pages.map((p) => p.starts_sheet)
  const order = [...pages]
  ;[order[from], order[to]] = [order[to]!, order[from]!]
  return carryOwners(pages, order.map((page, index) => ({ ...page, starts_sheet: starts[index]! })))
}

/** 恢复上传或扫描时的顺序;分份与归属一并清空。 */
export function restoreOrder(pages: CapturePage[]): CapturePage[] {
  return [...pages]
    .sort((a, b) => a.source_seq - b.source_seq)
    .map((page) => ({ ...page, starts_sheet: false, attempt_id: null, assigned_by: null }))
}

export function patchPages(pages: CapturePage[], ids: number[], patch: Partial<CapturePage>): CapturePage[] {
  const targets = new Set(ids)
  return pages.map((page) => (targets.has(page.id) ? { ...page, ...patch } : page))
}

export function assignSheet(pages: CapturePage[], sheetId: number, attemptId: number | null, by: AssignedBy = 'teacher'): CapturePage[] {
  return patchPages(pages, [sheetId], { attempt_id: attemptId, assigned_by: attemptId == null ? null : by })
}

export function toLayout(pages: CapturePage[]) {
  return pages.map(({ id, starts_sheet, attempt_id, assigned_by, excluded, rotation }) => ({
    id, starts_sheet, attempt_id, assigned_by, excluded, rotation,
  }))
}

// endregion

// region 名单顺序

const UNAVAILABLE = new Set(['absent', 'excused'])

export function eligibleForOrder(entry: RosterEntry, skipCollected: boolean): boolean {
  if (UNAVAILABLE.has(entry.attendance_status) || entry.attendance_status === 'not_submitted') return false
  return !skipCollected || entry.page_ids.length === 0
}

export interface FillOptions {
  startAttemptId: number
  reverse: boolean
  skipCollected: boolean
  /** 从第几份开始填;之前的份保持不变。 */
  fromSheet?: number
}

/** 从指定学生起按名单顺序填名字,缺席、请假、未交自动跳过。整份不收的不占名额。 */
export function fillByOrder(pages: CapturePage[], roster: RosterEntry[], options: FillOptions): CapturePage[] {
  const ordered = options.reverse ? [...roster].reverse() : roster
  const start = ordered.findIndex((e) => e.attempt_id === options.startAttemptId)
  if (start < 0) return pages
  const queue = ordered.slice(start).filter((e) => eligibleForOrder(e, options.skipCollected))
  const assigned = new Map<number, number | null>()
  buildSheets(pages)
    .slice(options.fromSheet ?? 0)
    .filter((sheet) => includedPages(sheet).length > 0)
    .forEach((sheet, index) => assigned.set(sheet.id, queue[index]?.attempt_id ?? null))
  return pages.map((page) => {
    if (!assigned.has(page.id)) return page
    const attemptId = assigned.get(page.id)!
    return { ...page, attempt_id: attemptId, assigned_by: attemptId == null ? null : 'order' }
  })
}

/** 当前这份的学生没交:从这份起改填他后面的学生。 */
export function skipStudent(
  pages: CapturePage[],
  roster: RosterEntry[],
  sheetIndex: number,
  options: { reverse: boolean; skipCollected: boolean },
): CapturePage[] {
  const owner = buildSheets(pages)[sheetIndex]?.attemptId
  const ordered = options.reverse ? [...roster].reverse() : roster
  const at = ordered.findIndex((e) => e.attempt_id === owner)
  if (at < 0) return pages
  const next = ordered.slice(at + 1).find((e) => eligibleForOrder(e, options.skipCollected))
  if (!next) return assignSheet(pages, buildSheets(pages)[sheetIndex]!.id, null)
  return fillByOrder(pages, roster, { ...options, startAttemptId: next.attempt_id, fromSheet: sheetIndex })
}

// endregion

// region 问题判定

export type Blocker = 'unassigned' | 'duplicate' | 'absent' | 'tooMany' | 'unreadable' | 'allExcluded'
export type Warning = 'pageCount' | 'blank' | 'existing'

export interface SheetState {
  sheet: Sheet
  index: number
  blockers: Blocker[]
  warnings: Warning[]
}

/** 多数份的页数,用于提示页数异常的份。 */
export function commonPageCount(sheets: Sheet[]): number | null {
  const counts = new Map<number, number>()
  for (const sheet of sheets) counts.set(sheet.pages.length, (counts.get(sheet.pages.length) ?? 0) + 1)
  let best: number | null = null
  for (const [size, count] of counts) if (best == null || count > counts.get(best)!) best = size
  return best
}

export function sheetStates(detail: Pick<CaptureBatchDetail, 'pages' | 'roster' | 'max_pages'>): SheetState[] {
  const sheets = buildSheets(detail.pages)
  const roster = new Map(detail.roster.map((e) => [e.attempt_id, e]))
  const owners = new Map<number, number>()
  for (const sheet of sheets) {
    if (sheet.attemptId != null && includedPages(sheet).length) owners.set(sheet.attemptId, (owners.get(sheet.attemptId) ?? 0) + 1)
  }
  const common = commonPageCount(sheets)
  return sheets.map((sheet, index) => {
    const included = includedPages(sheet)
    const entry = sheet.attemptId == null ? undefined : roster.get(sheet.attemptId)
    const blockers: Blocker[] = []
    const warnings: Warning[] = []
    if (!included.length) blockers.push('allExcluded')
    else {
      if (!entry) blockers.push('unassigned')
      else if ((owners.get(entry.attempt_id) ?? 0) > 1) blockers.push('duplicate')
      if (entry && UNAVAILABLE.has(entry.attendance_status)) blockers.push('absent')
      if (included.length > detail.max_pages) blockers.push('tooMany')
      if (included.some((p) => !p.has_image)) blockers.push('unreadable')
    }
    if (common != null && sheet.pages.length !== common) warnings.push('pageCount')
    if (included.some((p) => p.is_blank)) warnings.push('blank')
    if (entry?.page_ids.length) warnings.push('existing')
    return { sheet, index, blockers, warnings }
  })
}

/** 有阻止项或页数异常、疑似空白的份需要老师看一眼。 */
export const needsAttention = (state: SheetState) =>
  state.blockers.some((b) => b !== 'allExcluded') || state.warnings.includes('pageCount') || state.warnings.includes('blank')

/** 页数能被出席人数整除时预填每人页数。 */
export function suggestedPageSize(pageCount: number, roster: RosterEntry[]): number | null {
  const present = roster.filter((e) => eligibleForOrder(e, false)).length
  return present > 0 && pageCount % present === 0 && pageCount >= present ? pageCount / present : null
}

// endregion

// region 文件顺序

export const naturalCompare = (a: string, b: string) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' })

/**
 * 读取 JPEG 的 EXIF 拍摄时间(“YYYY:MM:DD HH:MM:SS”加毫秒),读不到返回 null。
 * 上传前的压缩会丢掉 EXIF,所以要先读。
 */
export function exifCaptureTime(buffer: ArrayBuffer): string | null {
  const view = new DataView(buffer)
  if (view.byteLength < 4 || view.getUint16(0) !== 0xffd8) return null
  let offset = 2
  while (offset + 4 <= view.byteLength) {
    const marker = view.getUint16(offset)
    const length = view.getUint16(offset + 2)
    if (marker === 0xffe1 && offset + 10 <= view.byteLength && view.getUint32(offset + 4) === 0x45786966) {
      return readTiffTime(view, offset + 10)
    }
    if ((marker & 0xff00) !== 0xff00 || marker === 0xffda) break
    offset += 2 + length
  }
  return null
}

function readTiffTime(view: DataView, base: number): string | null {
  try {
    const little = view.getUint16(base) === 0x4949
    const u16 = (at: number) => view.getUint16(base + at, little)
    const u32 = (at: number) => view.getUint32(base + at, little)
    const find = (ifd: number, tag: number) => {
      const count = u16(ifd)
      for (let i = 0; i < count; i++) if (u16(ifd + 2 + i * 12) === tag) return ifd + 2 + i * 12
      return null
    }
    const text = (entry: number) => {
      const count = u32(entry + 4)
      const start = count > 4 ? u32(entry + 8) : entry + 8
      let value = ''
      for (let i = 0; i < count; i++) {
        const code = view.getUint8(base + start + i)
        if (code) value += String.fromCharCode(code)
      }
      return value
    }
    const pointer = find(u32(4), 0x8769)
    if (pointer == null) return null
    const exif = u32(pointer + 8)
    const time = find(exif, 0x9003)
    if (time == null) return null
    const subsec = find(exif, 0x9291)
    return `${text(time)}.${subsec == null ? '0' : text(subsec)}`
  } catch {
    return null
  }
}

/** 照片按拍摄时间排序;有任何一张读不到时间就整批按文件名排。 */
export async function sortByCaptureTime<T extends Blob & { name: string }>(files: T[]): Promise<T[]> {
  const stamped = await Promise.all(
    files.map(async (file) => ({ file, time: exifCaptureTime(await file.slice(0, 256 * 1024).arrayBuffer()) })),
  )
  const byName = (a: T, b: T) => naturalCompare(a.name, b.name)
  if (stamped.some((s) => s.time == null)) return [...files].sort(byName)
  return stamped.sort((a, b) => a.time!.localeCompare(b.time!) || byName(a.file, b.file)).map((s) => s.file)
}

export const isPdf = (file: { name: string; type: string }) => file.type === 'application/pdf' || /\.pdf$/i.test(file.name)

// endregion
