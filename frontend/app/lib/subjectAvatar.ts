import type { Component } from 'vue'
import {
  Atom,
  BookMarked,
  BookOpenText,
  Calculator,
  Code,
  Dna,
  Dumbbell,
  FlaskConical,
  FolderKanban,
  Globe,
  GraduationCap,
  Landmark,
  Languages,
  Layers,
  Music,
  Palette,
  ScrollText,
  Sigma,
  Target,
  Trophy,
} from '@lucide/vue'

export interface SubjectColorOption {
  key: string
  bgClass: string
}

export interface SubjectIconOption {
  key: string
  component: Component
}

// 12 个精选色板：同时用于用户手动选择和按 id 取模的默认回退，保持历史题库色块稳定。
export const SUBJECT_COLOR_OPTIONS: SubjectColorOption[] = [
  { key: 'red', bgClass: 'bg-red-500' },
  { key: 'orange', bgClass: 'bg-orange-500' },
  { key: 'amber', bgClass: 'bg-amber-500' },
  { key: 'lime', bgClass: 'bg-lime-500' },
  { key: 'emerald', bgClass: 'bg-emerald-500' },
  { key: 'teal', bgClass: 'bg-teal-500' },
  { key: 'cyan', bgClass: 'bg-cyan-500' },
  { key: 'blue', bgClass: 'bg-blue-500' },
  { key: 'indigo', bgClass: 'bg-indigo-500' },
  { key: 'violet', bgClass: 'bg-violet-500' },
  { key: 'fuchsia', bgClass: 'bg-fuchsia-500' },
  { key: 'pink', bgClass: 'bg-pink-500' },
]

// 20 个常见教学与通用题库图标，供题库管理外观选择器使用。
export const SUBJECT_ICON_OPTIONS: SubjectIconOption[] = [
  { key: 'sigma', component: Sigma },
  { key: 'calculator', component: Calculator },
  { key: 'atom', component: Atom },
  { key: 'flask', component: FlaskConical },
  { key: 'dna', component: Dna },
  { key: 'languages', component: Languages },
  { key: 'book-open', component: BookOpenText },
  { key: 'scroll', component: ScrollText },
  { key: 'globe', component: Globe },
  { key: 'landmark', component: Landmark },
  { key: 'code', component: Code },
  { key: 'music', component: Music },
  { key: 'palette', component: Palette },
  { key: 'dumbbell', component: Dumbbell },
  { key: 'book-marked', component: BookMarked },
  { key: 'graduation-cap', component: GraduationCap },
  { key: 'target', component: Target },
  { key: 'layers', component: Layers },
  { key: 'folder', component: FolderKanban },
  { key: 'trophy', component: Trophy },
]

const COLOR_MAP: Record<string, string> = Object.fromEntries(
  SUBJECT_COLOR_OPTIONS.map((item) => [item.key, item.bgClass]),
)

const ICON_MAP: Record<string, Component> = Object.fromEntries(
  SUBJECT_ICON_OPTIONS.map((item) => [item.key, item.component]),
)

// 未显式指定图标时，按名称关键词自动匹配（中英文兼顾，顺序敏感）。
const SUBJECT_ICONS: Array<[RegExp, Component]> = [
  [/数学|math|算术|代数|几何|calculus|algebra|geometry|statistic|统计/i, Sigma],
  [/物理|physic/i, Atom],
  [/化学|chem/i, FlaskConical],
  [/生物|biolog|生命科学/i, Dna],
  [/英语|外语|日语|法语|德语|俄语|韩语|english|language|french|german|japanese|spanish/i, Languages],
  [/语文|文学|国学|literature|chinese|reading|writing/i, BookOpenText],
  [/历史|histor/i, ScrollText],
  [/地理|geograph/i, Globe],
  [/政治|道德|法治|法律|politic|civic|law\b|ethic/i, Landmark],
  [/信息|计算机|编程|程序|computer|informatic|program|coding|\bcs\b/i, Code],
  [/音乐|music/i, Music],
  [/美术|艺术|绘画|\bart\b|design/i, Palette],
  [/体育|健康|sport|physical education|\bpe\b/i, Dumbbell],
]

export const getSubjectColor = (id: number, color?: string | null): string => {
  if (color && COLOR_MAP[color]) return COLOR_MAP[color]!
  const safeId = Math.abs(id)
  return SUBJECT_COLOR_OPTIONS[safeId % SUBJECT_COLOR_OPTIONS.length]!.bgClass
}

export const getSubjectIcon = (name: string, icon?: string | null): Component | null => {
  // 'initial' 表示用户显式选择首字/首字母头像，跳过正则自动匹配
  if (icon === 'initial') return null
  if (icon && ICON_MAP[icon]) return ICON_MAP[icon]!
  return SUBJECT_ICONS.find(([pattern]) => pattern.test(name))?.[1] ?? null
}

// Fallback label: initials of the first two Latin words ("HM"), or the first character (e.g. CJK).
export const getSubjectInitial = (name: string): string => {
  const trimmed = name.trim()
  const words = trimmed.split(/[\s_-]+/).filter(Boolean)
  const isLatin = /^[A-Za-z]/.test(trimmed)
  if (isLatin && words.length > 1) {
    return words.slice(0, 2).map((w) => w.charAt(0)).join('').toUpperCase()
  }
  return Array.from(trimmed)[0]?.toUpperCase() ?? '?'
}
