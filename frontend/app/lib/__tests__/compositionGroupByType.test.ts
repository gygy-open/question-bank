import { describe, expect, it } from 'vitest'
import {
  createHeadingNode,
  createPageBreakNode,
  createQuestionDetailsModule,
  createQuestionGroupNode,
  createQuestionNode,
  createRichTextNode,
  type EditorDocument,
  type EditorNode,
} from '../compositionDocument'
import {
  formatGroupHeading,
  groupDocumentByQuestionType,
  inspectGroupByTypeImpact,
  type GroupTypeKey,
} from '../compositionGroupByType'
import type { Question, QuestionType } from '@/types'

const LABELS: Record<GroupTypeKey, string> = {
  single_choice: '单选题',
  multiple_choice: '多选题',
  true_false: '判断题',
  fill_in_the_blank: '填空题',
  option_matching: '选词填空',
  free_response: '解答题',
  question_group: '材料题',
  other: '其他题型',
}

function makeQuestion(id: number, qType: QuestionType): EditorNode {
  return createQuestionNode({
    id,
    subject_id: 1,
    q_type: qType,
    difficulty: 3,
    status: 'published',
    visibility: 'shared',
    content: { type: 'doc', content: [] },
    options: [],
    answer: null,
    thinking: null,
    analysis: null,
    summary: null,
    content_revision: 1,
    created_at: '',
    updated_at: '',
    created_by: 1,
    knowledge_points: [],
    tags: [],
  } as unknown as Question)
}

function getHeadingText(node: EditorNode): string {
  const first = node.content?.content?.[0]
  return first?.content?.map((c) => c.text ?? '').join('') ?? ''
}

describe('formatGroupHeading', () => {
  it('formats Chinese and English section headings', () => {
    expect(formatGroupHeading(1, '单选题', 'zh-CN')).toBe('一、单选题')
    expect(formatGroupHeading(12, '解答题', 'zh-CN')).toBe('十二、解答题')
    expect(formatGroupHeading(1, 'Single Choice', 'en-US')).toBe('1. Single Choice')
  })
})

describe('inspectGroupByTypeImpact', () => {
  it('ignores leading intro and trailing question_details while counting mid headings/paragraphs/page breaks', () => {
    const doc: EditorDocument = {
      nodes: [
        createRichTextNode(),
        createHeadingNode(2),
        makeQuestion(1, 'free_response'),
        createRichTextNode(),
        createPageBreakNode(),
        makeQuestion(2, 'single_choice'),
        createQuestionDetailsModule('all'),
      ],
    }

    expect(inspectGroupByTypeImpact(doc)).toEqual({
      hasQuestions: true,
      questionCount: 2,
      lostHeadingsCount: 1,
      lostRichTextCount: 1,
      lostPageBreaksCount: 1,
      lostMidNodesCount: 3,
    })
  })
})

describe('groupDocumentByQuestionType', () => {
  it('groups questions by standard type order with section headings and preserves intro + answer module', () => {
    const intro = createRichTextNode()
    const qFree1 = makeQuestion(1, 'free_response')
    const qSingle1 = makeQuestion(2, 'single_choice')
    const qMulti1 = makeQuestion(3, 'multiple_choice')
    const qSingle2 = makeQuestion(4, 'single_choice')
    const groupNode = createQuestionGroupNode(10, [])
    const answerModule = createQuestionDetailsModule('all')

    const doc: EditorDocument = {
      nodes: [
        intro,
        createHeadingNode(2),
        qFree1,
        createPageBreakNode(),
        qSingle1,
        groupNode,
        qMulti1,
        qSingle2,
        answerModule,
      ],
    }

    const result = groupDocumentByQuestionType(doc, { labels: LABELS, locale: 'zh-CN' })

    expect(result.nodes[0]).toBe(intro)
    expect(result.nodes[result.nodes.length - 1]).toBe(answerModule)

    const headings = result.nodes.filter((n) => n.nodeType === 'heading').map(getHeadingText)
    expect(headings).toEqual(['一、单选题', '二、多选题', '三、解答题', '四、材料题'])

    const questionIds = result.nodes
      .filter((n) => n.nodeType === 'question' || n.nodeType === 'question_group')
      .map((n) => n.questionId ?? `group-${n.stimulusId}`)
    expect(questionIds).toEqual([2, 4, 3, 1, 'group-10'])
  })
})
