import { describe, expect, it } from 'vitest'
import { compositionSections } from '../compositionSections'
import type { EditorDocument, EditorNode } from '../compositionDocument'

const node = (id: string, nodeType: EditorNode['nodeType'], text?: string): EditorNode => ({
  id,
  nodeType,
  content: text ? { type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'text', text }] }] } as EditorNode['content'] : null,
  props: nodeType === 'heading' ? { level: 2 } as EditorNode['props'] : null,
  questionId: null,
  questionRevision: null,
  questionContent: null,
  sourceQuestionNodeId: null,
  anchorBeforeNodeId: null,
  children: [],
})

describe('compositionSections', () => {
  it('lists headings with the questions under each', () => {
    const doc: EditorDocument = {
      nodes: [
        node('q0', 'question'),
        node('h1', 'heading', '一、选择题'),
        node('q1', 'question'),
        node('g1', 'question_group'),
        node('t', 'rich_text', 'note'),
        node('h2', 'heading', '二、解答题'),
        node('a', 'answer_space'),
      ],
    }
    expect(compositionSections(doc)).toEqual({
      leading: 1,
      entries: [
        { nodeId: 'h1', title: '一、选择题', level: 2, questionCount: 2 },
        { nodeId: 'h2', title: '二、解答题', level: 2, questionCount: 0 },
      ],
    })
  })
})
