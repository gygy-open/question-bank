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
