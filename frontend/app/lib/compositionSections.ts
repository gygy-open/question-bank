import { headingLevelOf, type EditorDocument } from '@/lib/compositionDocument'
import { richDocToPlainText } from '@/components/rich-editor/richDoc'

export interface SectionEntry {
  nodeId: string
  title: string
  level: number
  /** Questions (single or material groups) between this heading and the next one. */
  questionCount: number
}

/** Headings in document order with the number of questions under each; questions before the first heading are counted in `leading`. */
export function compositionSections(doc: EditorDocument): { leading: number; entries: SectionEntry[] } {
  const entries: SectionEntry[] = []
  let leading = 0
  for (const node of doc.nodes) {
    if (node.nodeType === 'heading') {
      entries.push({ nodeId: node.id, title: richDocToPlainText(node.content as Parameters<typeof richDocToPlainText>[0]).trim(), level: headingLevelOf(node), questionCount: 0 })
    } else if (node.nodeType === 'question' || node.nodeType === 'question_group') {
      const last = entries[entries.length - 1]
      if (last) last.questionCount++
      else leading++
    }
  }
  return { leading, entries }
}
