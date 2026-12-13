// 斜杠菜单：不输入时原样返回全部命令（由菜单分组排成网格，位置固定好记）；
// 输入后在全部命令里按匹配度搜索，结果不超过一屏。

export interface RankableSlashItem {
  title: string
  aliases?: string[]
}

export const SLASH_MENU_LIMIT = 8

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

export function rankSlashItems<T extends RankableSlashItem>(items: T[], query: string, limit = SLASH_MENU_LIMIT): T[] {
  if (!query.trim()) return items
  return items
    .map((item, index) => ({ item, index, score: slashMatchScore(item, query) }))
    .filter((entry) => entry.score > 0)
    .sort((a, b) => b.score - a.score || a.index - b.index)
    .slice(0, limit)
    .map((entry) => entry.item)
}

/**
 * 网格里的方向键移动：每组另起一行、每行 columns 个。↑↓ 到相邻行的同一列（该行较短时落在行尾），
 * ←→ 按顺序前后移动；都在两端循环。
 */
export function moveInGrid(groups: (string | undefined)[], index: number, key: string, columns = 2): number {
  const count = groups.length
  if (!count) return 0
  if (key === 'ArrowLeft') return (index + count - 1) % count
  if (key === 'ArrowRight') return (index + 1) % count
  const rows: number[][] = []
  groups.forEach((group, i) => {
    const last = rows.at(-1)
    if (!last || last.length >= columns || groups[last[0]!] !== group) rows.push([i])
    else last.push(i)
  })
  const row = rows.findIndex((r) => r.includes(index))
  const col = rows[row]!.indexOf(index)
  const step = key === 'ArrowUp' ? -1 : key === 'ArrowDown' ? 1 : 0
  if (!step) return index
  const target = rows[(row + step + rows.length) % rows.length]!
  return target[Math.min(col, target.length - 1)]!
}
