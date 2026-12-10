import type { RichDoc, RichNode } from '@/types'

/** Rough rendered width of an option in characters: LaTeX commands and braces don't take space, images do. */
export function optionVisualLength(doc: RichDoc | null | undefined): number {
  let length = 0
  const walk = (node: RichNode): void => {
    if (node.type === 'text') length += node.text?.length ?? 0
    else if (node.type === 'inlineMath' || node.type === 'blockMath') {
      const latex = typeof node.attrs?.latex === 'string' ? node.attrs.latex : ''
      length += latex.replace(/\\[a-zA-Z]+/g, ' ').replace(/[{}^_\s]/g, '').length + 1
    } else if (node.type === 'image') length += 24
    else if (node.type === 'blank') length += 4
    for (const child of node.content ?? []) walk(child)
  }
  if (doc) walk(doc as RichNode)
  return length
}

/** Like a printed paper: short options four to a line, medium ones two, long ones one per line. */
export function optionColumns(options: (RichDoc | null | undefined)[]): 1 | 2 | 4 {
  const longest = Math.max(0, ...options.map(optionVisualLength))
  if (longest <= 10) return 4
  if (longest <= 24) return 2
  return 1
}
