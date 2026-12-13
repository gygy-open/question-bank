// 斜杠菜单的排序：不输入时只给常用项（最近用过的置顶），输入后在全部命令里按匹配度搜索。
// 两种情况都不超过一屏，不需要滚动查找。

export interface RankableSlashItem {
  key: string
  title: string
  aliases?: string[]
}

export interface SlashMenuOptions {
  /** 不输入时显示的常用项（按此顺序）。 */
  featured: string[]
  /** 最近使用（最新在前），在常用区置顶，至多 RECENT_LIMIT 个。 */
  recent?: string[]
  limit?: number
}

export const SLASH_MENU_LIMIT = 8
export const RECENT_LIMIT = 2

/** 匹配度：标题开头 > 标题包含 > 别名开头 > 别名包含；0 表示不匹配。 */
export function slashMatchScore(item: RankableSlashItem, query: string): number {
  const q = query.trim().toLowerCase()
  if (!q) return 0
  const title = item.title.toLowerCase()
  if (title.startsWith(q)) return 4
  if (title.includes(q)) return 3
  const aliases = item.aliases ?? []
  if (aliases.some((alias) => alias.toLowerCase().startsWith(q))) return 2
  if (aliases.some((alias) => alias.toLowerCase().includes(q))) return 1
  return 0
}

export function rankSlashItems<T extends RankableSlashItem>(
  items: T[],
  query: string,
  { featured, recent = [], limit = SLASH_MENU_LIMIT }: SlashMenuOptions,
): { items: T[]; searching: boolean } {
  const byKey = new Map(items.map((item) => [item.key, item]))
  if (!query.trim()) {
    const recentKeys = recent.filter((key) => byKey.has(key)).slice(0, RECENT_LIMIT)
    const keys = [...recentKeys, ...featured.filter((key) => !recentKeys.includes(key))]
    return { items: keys.map((key) => byKey.get(key)).filter((item): item is T => !!item).slice(0, limit), searching: false }
  }
  const ranked = items
    .map((item, index) => ({ item, index, score: slashMatchScore(item, query) }))
    .filter((entry) => entry.score > 0)
    .sort((a, b) => b.score - a.score || a.index - b.index)
  return { items: ranked.slice(0, limit).map((entry) => entry.item), searching: true }
}

/** 记录一次使用：移到最前，去重，保留最近 5 个。 */
export function pushRecent(recent: string[], key: string): string[] {
  return [key, ...recent.filter((k) => k !== key)].slice(0, 5)
}
