import type { QuestionType } from '@/types'
import {
  createHeadingNode,
  headingTextToDoc,
  type EditorDocument,
  type EditorNode,
} from '@/lib/compositionDocument'

export type GroupTypeKey = QuestionType | 'question_group' | 'other'

export const GROUP_TYPE_ORDER: readonly GroupTypeKey[] = [
  'single_choice',
  'multiple_choice',
  'true_false',
  'fill_in_the_blank',
  'option_matching',
  'free_response',
  'question_group',
  'other',
]

const KNOWN_QUESTION_TYPES = new Set<string>([
  'single_choice',
  'multiple_choice',
  'true_false',
  'fill_in_the_blank',
  'option_matching',
  'free_response',
])

export function getNodeGroupType(node: EditorNode): GroupTypeKey | null {
  if (node.nodeType === 'question') {
    const qType = node.questionContent?.q_type
    return qType && KNOWN_QUESTION_TYPES.has(qType) ? qType : 'other'
  }
  if (node.nodeType === 'question_group') {
    return 'question_group'
  }
  return null
}

export interface GroupByTypeImpact {
  hasQuestions: boolean
  questionCount: number
  lostHeadingsCount: number
  lostRichTextCount: number
  lostPageBreaksCount: number
  lostMidNodesCount: number
}

function findLeadingEndIndex(nodes: EditorNode[]): number {
  const idx = nodes.findIndex(
    (n) => n.nodeType === 'question' || n.nodeType === 'question_group' || n.nodeType === 'heading' || n.nodeType === 'question_details',
  )
  return idx === -1 ? nodes.length : idx
}

export function inspectGroupByTypeImpact(doc: EditorDocument): GroupByTypeImpact {
  const leadingEnd = findLeadingEndIndex(doc.nodes)
  let questionCount = 0
  let lostHeadingsCount = 0
  let lostRichTextCount = 0
  let lostPageBreaksCount = 0

  doc.nodes.forEach((node, index) => {
    if (node.nodeType === 'question' || node.nodeType === 'question_group') {
      questionCount += 1
      return
    }
    if (node.nodeType === 'question_details') {
      return
    }
    if (node.nodeType === 'heading') {
      lostHeadingsCount += 1
      return
    }
    if (node.nodeType === 'page_break') {
      lostPageBreaksCount += 1
      return
    }
    if (node.nodeType === 'rich_text' && index >= leadingEnd) {
      lostRichTextCount += 1
    }
  })

  return {
    hasQuestions: questionCount > 0,
    questionCount,
    lostHeadingsCount,
    lostRichTextCount,
    lostPageBreaksCount,
    lostMidNodesCount: lostHeadingsCount + lostRichTextCount + lostPageBreaksCount,
  }
}

// Content-language section numerals (e.g. "一、单选题") for exported papers.
const ZH_DIGITS = ['\u96f6', '\u4e00', '\u4e8c', '\u4e09', '\u56db', '\u4e94', '\u516d', '\u4e03', '\u516b', '\u4e5d']
const ZH_TEN = '\u5341'
const ZH_COMMA = '\u3001'

export function toChineseSectionNumber(num: number): string {
  if (num <= 0 || num >= 100) return String(num)
  if (num < 10) return ZH_DIGITS[num]!
  const tens = Math.floor(num / 10)
  const ones = num % 10
  const tensStr = tens === 1 ? ZH_TEN : `${ZH_DIGITS[tens]}${ZH_TEN}`
  return ones === 0 ? tensStr : `${tensStr}${ZH_DIGITS[ones]}`
}

export function formatGroupHeading(index: number, label: string, locale = 'zh-CN'): string {
  if (locale.startsWith('zh')) {
    return `${toChineseSectionNumber(index)}${ZH_COMMA}${label}`
  }
  return `${index}. ${label}`
}

export function groupDocumentByQuestionType(
  doc: EditorDocument,
  options: {
    labels: Record<GroupTypeKey, string>
    locale?: string
  },
): EditorDocument {
  const leadingEnd = findLeadingEndIndex(doc.nodes)
  const leadingNodes = doc.nodes
    .slice(0, leadingEnd)
    .filter((n) => n.nodeType === 'rich_text')

  const buckets = new Map<GroupTypeKey, EditorNode[]>()
  for (const key of GROUP_TYPE_ORDER) {
    buckets.set(key, [])
  }

  const trailingDetails: EditorNode[] = []

  for (const node of doc.nodes) {
    const groupKey = getNodeGroupType(node)
    if (groupKey) {
      buckets.get(groupKey)!.push(node)
      continue
    }
    if (node.nodeType === 'question_details') {
      trailingDetails.push(node)
    }
  }

  const groupedNodes: EditorNode[] = []
  let sectionIndex = 0

  for (const key of GROUP_TYPE_ORDER) {
    const items = buckets.get(key)!
    if (!items.length) continue
    sectionIndex += 1
    const heading = createHeadingNode(2)
    heading.content = headingTextToDoc(
      formatGroupHeading(sectionIndex, options.labels[key], options.locale),
    )
    groupedNodes.push(heading, ...items)
  }

  return {
    nodes: [...leadingNodes, ...groupedNodes, ...trailingDetails],
  }
}
