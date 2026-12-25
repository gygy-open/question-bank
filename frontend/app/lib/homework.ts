/** 不建题库的作业(题目在练习册、黑板等处):题目编号解析与记错题的纯逻辑。 */

import type { AssessmentItem } from '@/types/assessment'

/** 只记对错的题目类型,与后端 MARK_ITEM_TYPE 一致。 */
export const MARK_ITEM_TYPE = 'mark'
export const MAX_QUESTIONS = 200
const MAX_LABEL_LENGTH = 16

/** 对 1、半对 0.5、错 0;null 表示还没批。 */
export type Mark = 1 | 0.5 | 0 | null
export type Marks = Record<number, Mark>

export function isMarkedHomework(items: Pick<AssessmentItem, 'item_type'>[]): boolean {
  return items.length > 0 && items.every((i) => i.item_type === MARK_ITEM_TYPE)
}

/** 题目编号:老师填过的用原样,否则用顺序。 */
export function questionLabel(item: { label?: string | null }, index: number): string {
  return item.label ?? String(index + 1)
}

// region 题目编号

export function numberedLabels(count: number): string[] {
  return Array.from({ length: Math.min(Math.max(Math.floor(count) || 0, 0), MAX_QUESTIONS) }, (_, i) => String(i + 1))
}

export interface ParsedLabels {
  labels: string[]
  /** 看不懂的片段,原样返回供提示。 */
  invalid: string[]
  duplicates: string[]
  tooMany: boolean
}

/**
 * 解析“1-8, 9(1), 9(2)”这类写法。中英文逗号、顿号、空格都可分隔;
 * 支持 9(1-3) 连写小题;“附加题”这类文字原样作为一道题。
 */
export function parseQuestionLabels(text: string): ParsedLabels {
  const normalized = text
    .replace(/（/g, '(').replace(/）/g, ')')
    .replace(/\s*[-~～—–至到]+\s*/g, '-')
    .replace(/\s*\(\s*/g, '(').replace(/\s*\)/g, ')')
  const labels: string[] = []
  const invalid: string[] = []
  const range = (from: string, to: string, format: (n: number) => string): string[] | null => {
    const [a, b] = [Number(from), Number(to)]
    // 上限只为避免误输入一个很大的数卡住页面,总数另外检查
    if (a > b || b - a > MAX_QUESTIONS) return null
    return Array.from({ length: b - a + 1 }, (_, i) => format(a + i))
  }
  for (const token of normalized.split(/[,，、;；\s]+/).filter(Boolean)) {
    const whole = token.match(/^(\d+)-(\d+)$/)
    const parts = token.match(/^(\d+)\((\d+)-(\d+)\)$/) ?? token.match(/^(\d+)\((\d+)\)-(?:\1)?\((\d+)\)$/)
    const expanded = whole
      ? range(whole[1]!, whole[2]!, String)
      : parts
        ? range(parts[2]!, parts[3]!, (n) => `${parts[1]}(${n})`)
        : /^\d+(\(\d+\))?$/.test(token) || (!/[-()]/.test(token) && token.length <= MAX_LABEL_LENGTH)
          ? [token]
          : null
    if (expanded) labels.push(...expanded)
    else invalid.push(token)
  }
  const duplicates = [...new Set(labels.filter((label, i) => labels.indexOf(label) !== i))]
  return { labels, invalid, duplicates, tooMany: labels.length > MAX_QUESTIONS }
}

// endregion

// region 记错题

/** 成绩 → 标记;整份作业都没有分数时表示还没批。 */
export function toMark(score: string | number | null): Mark {
  if (score == null || score === '') return null
  const value = Number(score)
  return value >= 1 ? 1 : value <= 0 ? 0 : 0.5
}

export function isMarked(marks: Marks): boolean {
  return Object.values(marks).some((m) => m != null)
}

/**
 * 点一道题。还没批的学生:这道题记错,其余都算对;
 * 已批的学生:按 对 → 错 → 半对 → 对 循环。
 */
export function toggleMark(marks: Marks, itemId: number): Marks {
  const next = Object.fromEntries(Object.entries(marks).map(([id, m]) => [id, m ?? 1])) as Marks
  const current = marks[itemId] ?? 1
  next[itemId] = current === 1 ? 0 : current === 0 ? 0.5 : 1
  return next
}

export function fillMarks(marks: Marks, value: Mark): Marks {
  return Object.fromEntries(Object.keys(marks).map((id) => [id, value])) as Marks
}

export function changedMarks(marks: Marks, saved: Marks): Array<{ item_id: number; score: Mark }> {
  return Object.entries(marks)
    .filter(([id, m]) => m !== saved[Number(id)])
    .map(([id, score]) => ({ item_id: Number(id), score }))
}

/** 没做对(错或半对)人数最多的几道题;只有一个人错的不算。 */
export function mostMissed(rows: Marks[], itemIds: number[], limit = 3): Array<{ itemId: number; count: number }> {
  return itemIds
    .map((itemId) => ({ itemId, count: rows.filter((m) => m[itemId] != null && m[itemId]! < 1).length }))
    .filter((entry) => entry.count > 1)
    .sort((a, b) => b.count - a.count)
    .slice(0, limit)
}

// endregion

// region 题目原件

export const attachmentsPath = (sessionId: number) => `/assessment-sessions/${sessionId}/attachments`
export const itemQuestionPath = (sessionId: number, itemId: number) =>
  `/assessment-sessions/${sessionId}/items/${itemId}/question`
/** 供 <img> 直接使用的完整地址(凭 cookie 鉴权,不经 $api)。 */
export const attachmentContentUrl = (sessionId: number, attachmentId: number) =>
  `/api/v1${attachmentsPath(sessionId)}/${attachmentId}/content`

export interface Point { x: number; y: number }
/** 框选范围,按图片宽高的比例(0 ~ 1)表示,与显示大小无关。 */
export interface CropArea { x: number; y: number; width: number; height: number }

/** 由起点和终点得到框选范围:方向不限,超出图片的部分截掉;框得太小视为没框。 */
export function cropBetween(from: Point, to: Point, minSize = 0.02): CropArea | null {
  const clamp = (value: number) => Math.min(1, Math.max(0, value))
  const [x1, x2] = [clamp(from.x), clamp(to.x)].sort((a, b) => a - b) as [number, number]
  const [y1, y2] = [clamp(from.y), clamp(to.y)].sort((a, b) => a - b) as [number, number]
  if (x2 - x1 < minSize || y2 - y1 < minSize) return null
  return { x: x1, y: y1, width: x2 - x1, height: y2 - y1 }
}

/** 按框选范围从原图截取;没框选时取整页。 */
export async function cropImage(url: string, area: CropArea | null): Promise<Blob> {
  const image = new Image()
  image.src = url
  await image.decode()
  const { naturalWidth: w, naturalHeight: h } = image
  const source = area ?? { x: 0, y: 0, width: 1, height: 1 }
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(source.width * w))
  canvas.height = Math.max(1, Math.round(source.height * h))
  const context = canvas.getContext('2d')
  if (!context) throw new Error('canvas is not available')
  // JPEG 没有透明通道,先铺白底
  context.fillStyle = '#fff'
  context.fillRect(0, 0, canvas.width, canvas.height)
  context.drawImage(image, source.x * w, source.y * h, canvas.width, canvas.height, 0, 0, canvas.width, canvas.height)
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.92))
  if (!blob) throw new Error('image cannot be encoded')
  return blob
}

// endregion
