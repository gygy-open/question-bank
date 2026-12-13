import { ArrowDownToLine, ArrowUpToLine } from '@lucide/vue'
import type { BlockAction } from './BlockMenu.vue'

/** 顶层块菜单的“在上方 / 下方插入段落”，与选中块时的 ⇧↩ / ↩ 一致。 */
export function insertParagraphActions(
  t: (key: string) => string,
  insert: ((before: boolean) => void) | null,
): BlockAction[] {
  if (!insert) return []
  return [
    { key: 'insert-above', label: t('compositionEditor.canvas.insertAbove'), icon: ArrowUpToLine, kbd: '⇧↩', separatorBefore: true, run: () => insert(true) },
    { key: 'insert-below', label: t('compositionEditor.canvas.insertBelow'), icon: ArrowDownToLine, kbd: '↩', run: () => insert(false) },
  ]
}
