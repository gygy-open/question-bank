import { describe, it, expect } from 'vitest'
import {
  answerItemPropsOf,
  answerSpacePropsOf,
  collectDocumentIssues,
  collectStaleQuestionNodeIds,
  createAnswerSpaceNode,
  createHeadingNode,
  createPageBreakNode,
  createQuestionDetailsModule,
  createQuestionNode,
  createQuestionGroupNode,
  createRichTextNode,
  DETAIL_PRESETS,
  detailPropsOf,
  documentFromNodes,
  documentToReplaceRequest,
  effectiveQuestionField,
  generateNodeId,
  hasAnyQuestionNumber,
  applyQuestionNumbers,
  headingTextToDoc,
  normalizeDocument,
  patchNode,
  questionNodeStatus,
  questionNumberOf,
  questionOptionLayoutOf,
  questionPropsWithNumber,
  questionPropsWithOptionLayout,
  questionPropsWithScore,
  questionPropsWithShow,
  questionScoreOf,
  questionShowOverride,
  resolveOptionColumns,
  snapshotDocument,
  orderedScorableQuestions,
  totalScore,
  collectStaleQuestionGroupNodeIds,
  appendQuestionsToDocument,
  mergeQuestionsIntoGroupNode,
  questionsToRootNodes,
  removeQuestionFromGroupNode,
  questionPropsWithSlot,
  questionSlotsOf,
  stemWithSlotNumbers,
} from '@/lib/compositionDocument'
import { resolveAnswerSpacePropsOrFallback } from '@/lib/answerSpaceRules'
import type { EditorDocument, EditorNode } from '@/lib/compositionDocument'
import type { CompositionNode, QuestionRevisionStatus } from '@/types/composition'
import type { Question } from '@/types'

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

function richDoc(text: string) {
  return { type: 'doc' as const, content: [{ type: 'paragraph', content: [{ type: 'text', text }] }] }
}

function fakeQuestion(id: number, revision = 1, stimulus?: { id: number; position: number }): Question {
  return {
    id,
    content_revision: revision,
    content_schema_version: 2,
    content: richDoc(`题干${id}`),
    options: [{ id: 'opt_a', label: 'A', content: richDoc('A') }],
    answer: { kind: 'single_choice', correct: 'opt_a' },
    thinking: null,
    analysis: richDoc(`解析${id}`),
    summary: null,
    q_type: 'single_choice',
    status: 'approved',
    difficulty: 3,
    knowledge_points: [],
    tags: [],
    created_at: '',
    updated_at: '',
    review_count: 0,
    source: 'seed',
    stimulus_id: stimulus?.id ?? null,
    stimulus_position: stimulus?.position ?? null,
  } as unknown as Question
}

function doc(nodes: EditorNode[]): EditorDocument {
  return normalizeDocument({ nodes })
}

describe('UUID 创建', () => {
  it('generateNodeId 产出合法且唯一的 v4 UUID', () => {
    const ids = Array.from({ length: 100 }, () => generateNodeId())
    expect(new Set(ids).size).toBe(100)
    ids.forEach((id) => expect(id).toMatch(UUID_RE))
  })

  it('工厂节点 id 均为合法 UUID', () => {
    expect(createRichTextNode().id).toMatch(UUID_RE)
    expect(createHeadingNode().id).toMatch(UUID_RE)
    expect(createQuestionNode(fakeQuestion(1)).id).toMatch(UUID_RE)
  })
})

describe('根节点工厂与预设', () => {
  it('各类型默认值合理', () => {
    expect(createRichTextNode().content).toEqual({ type: 'doc', content: [{ type: 'paragraph' }] })
    expect(detailPropsOf(createHeadingNode()).scope).toBeUndefined()
    expect(createHeadingNode(3).props).toEqual({ level: 3 })
    expect(createPageBreakNode().content).toBeNull()
    const q = createQuestionNode(fakeQuestion(7, 4))
    expect(q.questionId).toBe(7)
    expect(q.questionRevision).toBe(4)
    expect(q.questionContent?.q_type).toBe('single_choice')
  })

  it('作答空间缺省值取兜底规则，属性可读回', () => {
    const a = createAnswerSpaceNode()
    expect(a.nodeType).toBe('answer_space')
    expect(a.content).toBeNull()
    expect(answerSpacePropsOf(a)).toEqual(resolveAnswerSpacePropsOrFallback(null, null))
    expect(answerSpacePropsOf(createAnswerSpaceNode(8, 'lined'))).toEqual({ lines: 8, style: 'lined' })
  })

  it('汇总模块预设：默认仅答案、标题「参考答案」', () => {
    const summary = DETAIL_PRESETS.summary()
    expect(detailPropsOf(summary).fields).toEqual({
      answer: true, thinking: false, analysis: false, summary: false,
    })
    expect(summary.children[0]!.content?.content?.[0]?.content?.[0]).toEqual({ type: 'text', text: '参考答案' })
  })
})

describe('规范化 answer_item（scope=all / before）', () => {
  it('scope=all 为整篇每个 question 节点产出一条 answer_item', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    const q2 = createQuestionNode(fakeQuestion(2))
    const mod = createQuestionDetailsModule('all')
    const d = doc([q1, q2, mod])
    const module = d.nodes[2]!
    expect(module.children.map((c) => c.sourceQuestionNodeId)).toEqual([q1.id, q2.id])
    expect(module.children.every((c) => c.nodeType === 'answer_item')).toBe(true)
  })

  it('scope=before 只汇总 module 之前的 question 节点', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    const mod = createQuestionDetailsModule('before')
    const q2 = createQuestionNode(fakeQuestion(2))
    const d = doc([q1, mod, q2])
    const module = d.nodes[1]!
    expect(module.children.map((c) => c.sourceQuestionNodeId)).toEqual([q1.id])
  })

  it('重复 question_id 因 question 节点 UUID 不同而各自保留 answer_item', () => {
    const qa = createQuestionNode(fakeQuestion(5))
    const qb = createQuestionNode(fakeQuestion(5))
    const mod = createQuestionDetailsModule('all')
    const d = doc([qa, qb, mod])
    const module = d.nodes[2]!
    expect(module.children).toHaveLength(2)
    expect(module.children.map((c) => c.sourceQuestionNodeId)).toEqual([qa.id, qb.id])
  })

  it('再规范化保留已有 answer_item 的 id 与配置（included/overrides）', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    const mod = createQuestionDetailsModule('all')
    let d = doc([q1, mod])
    const ai = d.nodes[1]!.children[0]!
    // 用户改配置。
    d = patchNode(d, ai.id, { props: { included: false, overrides: { answer: true, thinking: null, analysis: null, summary: null } } })
    // 触发再规范化。
    d = normalizeDocument(d)
    const again = d.nodes.find((n) => n.nodeType === 'question_details')!.children[0]!
    expect(again.id).toBe(ai.id)
    expect(answerItemPropsOf(again).included).toBe(false)
    expect(answerItemPropsOf(again).overrides.answer).toBe(true)
  })

  it('未锚定且位于 answer_item 之前的自定义节点置顶', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    const q2 = createQuestionNode(fakeQuestion(2))
    const mod = createQuestionDetailsModule('all')
    const heading = createHeadingNode(2)
    heading.content = richDoc('参考答案')
    // 预设写法：标题作为模块首个子节点、无锚点。
    mod.children = [heading]
    const d = doc([q1, q2, mod])
    const kids = d.nodes.find((n) => n.id === mod.id)!.children
    expect(kids[0]!.nodeType).toBe('heading')
    expect(kids[0]!.anchorBeforeNodeId).toBeNull()
    expect(kids.slice(1).every((c) => c.nodeType === 'answer_item')).toBe(true)
  })
})

describe('序列化 documentToReplaceRequest', () => {
  it('root 先 module 子后；question 不带 content，module 子带 parent/slot', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    const mod = createQuestionDetailsModule('all')
    const d = doc([q1, mod])
    const req = documentToReplaceRequest(d, 3, 'batch-1')
    expect(req.expected_revision).toBe(3)
    expect(req.batch_id).toBe('batch-1')
    // nodes: question(root), module(root), answer_item(child)
    const [qNode, modNode, aiNode] = req.nodes
    expect(qNode!.node_type).toBe('question')
    expect(qNode!.content).toBeUndefined()
    expect(qNode!.question_id).toBe(1)
    expect(qNode!.parent_id).toBeUndefined()
    expect(modNode!.node_type).toBe('question_details')
    expect(aiNode!.node_type).toBe('answer_item')
    expect(aiNode!.parent_id).toBe(mod.id)
    expect(aiNode!.slot).toBe('body')
    expect(aiNode!.source_question_node_id).toBe(q1.id)
  })

  it('无 batchId 时不带 batch_id', () => {
    const req = documentToReplaceRequest(doc([createPageBreakNode()]), 1)
    expect(req.batch_id).toBeUndefined()
  })

  it('answer_space 序列化为带 lines/style 的 block 输入', () => {
    const req = documentToReplaceRequest(doc([createAnswerSpaceNode(5, 'lined')]), 1)
    const node = req.nodes[0]!
    expect(node.node_kind).toBe('block')
    expect(node.node_type).toBe('answer_space')
    expect(node.props).toEqual({ lines: 5, style: 'lined' })
  })
})

describe('题号填充 applyQuestionNumbers / hasAnyQuestionNumber', () => {
  it('global 模式按顺序 1,2,3…（跳过非题目节点）', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    const q2 = createQuestionNode(fakeQuestion(2))
    const q3 = createQuestionNode(fakeQuestion(3))
    const d = doc([q1, createHeadingNode(2), q2, createPageBreakNode(), q3])
    const out = applyQuestionNumbers(d, 'global')
    const numbers = out.nodes.filter((n) => n.nodeType === 'question').map(questionNumberOf)
    expect(numbers).toEqual(['1', '2', '3'])
  })

  it('heading 模式以 H2 分组，组内 g.n；H1 不分组，首个 H2 前归第 1 组', () => {
    const h1 = createHeadingNode(1)
    const q1 = createQuestionNode(fakeQuestion(1))
    const h2a = createHeadingNode(2)
    const q2 = createQuestionNode(fakeQuestion(2))
    const q3 = createQuestionNode(fakeQuestion(3))
    const h2b = createHeadingNode(2)
    const q4 = createQuestionNode(fakeQuestion(4))
    const d = doc([h1, q1, h2a, q2, q3, h2b, q4])
    const out = applyQuestionNumbers(d, 'heading')
    const numbers = out.nodes.filter((n) => n.nodeType === 'question').map(questionNumberOf)
    expect(numbers).toEqual(['1.1', '2.1', '2.2', '3.1'])
  })

  it('heading 模式跳过空组（连续 H2 无题目）', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    const q2 = createQuestionNode(fakeQuestion(2))
    const d = doc([q1, createHeadingNode(2), createHeadingNode(2), q2])
    const out = applyQuestionNumbers(d, 'heading')
    const numbers = out.nodes.filter((n) => n.nodeType === 'question').map(questionNumberOf)
    expect(numbers).toEqual(['1.1', '2.1'])
  })

  it('填充结果覆盖已有，且 hasAnyQuestionNumber 反映状态', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    const d = doc([q1])
    expect(hasAnyQuestionNumber(d)).toBe(false)
    const filled = applyQuestionNumbers(d, 'global')
    expect(hasAnyQuestionNumber(filled)).toBe(true)
    expect(questionNumberOf(filled.nodes[0]!)).toBe('1')
  })

  it('题号随 question 节点序列化进 props', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    const filled = applyQuestionNumbers(doc([q1]), 'global')
    const req = documentToReplaceRequest(filled, 1)
    const qNode = req.nodes.find((n) => n.node_type === 'question')
    expect(qNode!.props).toEqual({ number: '1' })
  })

  it('自动填充题号时保留已有分值，不被覆盖清空', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    q1.props = questionPropsWithScore(q1, 5)
    const filled = applyQuestionNumbers(doc([q1]), 'global')
    expect(questionNumberOf(filled.nodes[0]!)).toBe('1')
    expect(questionScoreOf(filled.nodes[0]!)).toBe(5)
  })
})

describe('赋分 questionScoreOf / questionPropsWithScore', () => {
  it('未设置时为 null，可写入并读取分值', () => {
    const q = createQuestionNode(fakeQuestion(1))
    expect(questionScoreOf(q)).toBeNull()
    q.props = questionPropsWithScore(q, 2.5)
    expect(questionScoreOf(q)).toBe(2.5)
  })

  it('写入分值时保留已有题号', () => {
    const q = createQuestionNode(fakeQuestion(1))
    q.props = questionPropsWithNumber(q, '1.1')
    q.props = questionPropsWithScore(q, 10)
    expect(questionNumberOf(q)).toBe('1.1')
    expect(questionScoreOf(q)).toBe(10)
  })

  it('清除分值（传 null）后题号仍保留', () => {
    const q = createQuestionNode(fakeQuestion(1))
    q.props = questionPropsWithScore(q, 10)
    q.props = questionPropsWithNumber(q, '1')
    q.props = questionPropsWithScore(q, null)
    expect(questionScoreOf(q)).toBeNull()
    expect(questionNumberOf(q)).toBe('1')
  })

  it('分值随 question 节点序列化进 props', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    q1.props = questionPropsWithScore(q1, 3)
    const req = documentToReplaceRequest(doc([q1]), 1)
    const qNode = req.nodes.find((n) => n.node_type === 'question')
    expect(qNode!.props).toEqual({ score: 3 })
  })
})

describe('分数分布 orderedScorableQuestions / totalScore', () => {
  it('按文档顺序列出 root question 节点的题号与分值', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    q1.props = { number: '1', score: 5 }
    const q2 = createQuestionNode(fakeQuestion(2))
    q2.props = { number: '2' }
    const d = doc([q1, createHeadingNode(2), q2])
    expect(orderedScorableQuestions(d)).toEqual([
      { nodeId: q1.id, number: '1', score: 5 },
      { nodeId: q2.id, number: '2', score: null },
    ])
  })

  it('合计仅累加已填分值', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    q1.props = { score: 5 }
    const q2 = createQuestionNode(fakeQuestion(2))
    q2.props = { score: 2.5 }
    const q3 = createQuestionNode(fakeQuestion(3))
    expect(totalScore(doc([q1, q2, q3]))).toBe(7.5)
  })
})

describe('题目字段显隐（全局 + 题目级覆盖）', () => {
  const global = { answer: true, thinking: false, analysis: false, summary: false }

  it('无覆盖时跟随全局；override 优先', () => {
    const q = createQuestionNode(fakeQuestion(1))
    expect(effectiveQuestionField(q, global, 'answer')).toBe(true)
    expect(effectiveQuestionField(q, global, 'analysis')).toBe(false)
    expect(questionShowOverride(q, 'answer')).toBeNull()

    const hidden = { ...q, props: questionPropsWithShow(q, 'answer', false) }
    expect(questionShowOverride(hidden, 'answer')).toBe(false)
    expect(effectiveQuestionField(hidden, global, 'answer')).toBe(false)

    const shown = { ...q, props: questionPropsWithShow(q, 'analysis', true) }
    expect(effectiveQuestionField(shown, global, 'analysis')).toBe(true)
  })

  it('questionPropsWithShow 保留 number，继承时清除覆盖', () => {
    const q = createQuestionNode(fakeQuestion(1))
    q.props = { number: '3' }
    const withHide = questionPropsWithShow(q, 'answer', false)
    expect(withHide).toEqual({ number: '3', show: { answer: false } })
    const back = questionPropsWithShow({ ...q, props: withHide }, 'answer', null)
    expect(back).toEqual({ number: '3' })
  })

  it('show 覆盖序列化进 props.show（只包含显式布尔）', () => {
    const q = createQuestionNode(fakeQuestion(1))
    q.props = questionPropsWithShow(q, 'thinking', true)
    const req = documentToReplaceRequest(doc([q]), 1)
    const qNode = req.nodes.find((n) => n.node_type === 'question')
    expect(qNode!.props).toEqual({ show: { thinking: true } })
  })
})

describe('documentFromNodes 重建（含 module 子树）', () => {
  it('按 position 排序并挂接 module 子节点', () => {
    const server: CompositionNode[] = [
      { id: 'm1', composition_id: 9, parent_id: null, slot: null, position: 1, node_kind: 'module', node_type: 'question_details', content: null, props: { scope: 'all', fields: { answer: true, thinking: false, analysis: false, summary: false } }, schema_version: 1, question_id: null, question_revision: null, source_question_node_id: null, anchor_before_node_id: null } as CompositionNode,
      { id: 'q1', composition_id: 9, parent_id: null, slot: null, position: 0, node_kind: 'block', node_type: 'question', content: { content_schema_version: 2, q_type: 'single_choice', content: richDoc('题'), options: null, answer: null, thinking: null, analysis: null, summary: null, difficulty: 1, source: null }, props: null, schema_version: 1, question_id: 1, question_revision: 2, source_question_node_id: null, anchor_before_node_id: null } as CompositionNode,
      { id: 'ai1', composition_id: 9, parent_id: 'm1', slot: 'body', position: 0, node_kind: 'reference', node_type: 'answer_item', content: null, props: { included: true, overrides: { answer: null, thinking: null, analysis: null, summary: null } }, schema_version: 1, question_id: null, question_revision: null, source_question_node_id: 'q1', anchor_before_node_id: null } as CompositionNode,
    ]
    const d = documentFromNodes(server)
    expect(d.nodes.map((n) => n.id)).toEqual(['q1', 'm1'])
    expect(d.nodes[0]!.questionContent?.q_type).toBe('single_choice')
    expect(d.nodes[1]!.children.map((c) => c.id)).toEqual(['ai1'])
  })

  it('材料题材料与 question/answer_space children 无损往返', () => {
    const group = createQuestionGroupNode(12, [])
    group.stimulusRevision = 4
    group.content = richDoc('材料')
    const question = createQuestionNode(fakeQuestion(7, 2))
    question.props = { number: '2', score: 6, optionLayout: 2 }
    const space = createAnswerSpaceNode(5, 'lined')
    space.sourceQuestionNodeId = question.id
    group.children = [question, space]

    const request = documentToReplaceRequest({ nodes: [group] }, 9)
    expect(request.nodes[0]).toEqual({
      id: group.id, node_kind: 'module', node_type: 'question_group', stimulus_id: 12,
    })
    expect(request.nodes[1]).toMatchObject({ node_type: 'question', parent_id: group.id, slot: 'body', question_id: 7 })
    expect(request.nodes[2]).toMatchObject({
      node_type: 'answer_space', parent_id: group.id, slot: 'body', source_question_node_id: question.id,
      props: { lines: 5, style: 'lined' },
    })
  })

  it('新材料题按材料顺序携带所选小题', () => {
    const later = fakeQuestion(9, 1, { id: 23, position: 3 })
    const earlier = fakeQuestion(4, 1, { id: 23, position: 0 })
    const group = createQuestionGroupNode(23, [later, earlier])
    const nodes = documentToReplaceRequest({ nodes: [group] }, 1).nodes
    expect(nodes[0]).toEqual({ id: group.id, node_kind: 'module', node_type: 'question_group', stimulus_id: 23 })
    expect(nodes.slice(1).map(n => n.question_id)).toEqual([4, 9])
  })

  it('题组内说明文字按锚点重排到目标小题之前', () => {
    const group = createQuestionGroupNode(8, [])
    group.content = richDoc('材料')
    const q1 = createQuestionNode(fakeQuestion(7, 2))
    const q2 = createQuestionNode(fakeQuestion(9, 1))
    const space = createAnswerSpaceNode(5, 'lined')
    space.sourceQuestionNodeId = q1.id
    const lead = createRichTextNode()
    lead.content = richDoc('阅读下面的文字，完成 1～2 题。')
    const mid = createRichTextNode()
    mid.content = richDoc('请结合上述材料作答。')
    mid.anchorBeforeNodeId = q2.id
    // 故意把锚定块放在末尾：规范化应把它移到锚点小题之前。
    group.children = [lead, q1, space, q2, mid]

    const request = documentToReplaceRequest({ nodes: [group] }, 1)
    expect(request.nodes.slice(1).map(n => n.id)).toEqual([
      lead.id, q1.id, space.id, mid.id, q2.id,
    ])
    expect(request.nodes[1]).toMatchObject({
      node_type: 'rich_text', parent_id: group.id, slot: 'body',
    })
    expect(request.nodes[1]).not.toHaveProperty('anchor_before_node_id')
    expect(request.nodes[4]).toMatchObject({ anchor_before_node_id: q2.id })
  })

  it('从服务端读回题组 answer_space source 后再次保存不丢失', () => {
    const server = [
      {
        id: 'group', composition_id: 1, parent_id: null, slot: null, position: 0,
        node_kind: 'module', node_type: 'question_group', content: richDoc('材料'), props: null,
        schema_version: 1, question_id: null, question_revision: null,
        stimulus_id: 3, stimulus_revision: 4,
        source_question_node_id: null, anchor_before_node_id: null,
      },
      {
        id: 'space', composition_id: 1, parent_id: 'group', slot: 'body', position: 0,
        node_kind: 'block', node_type: 'answer_space', content: null, props: { lines: 4, style: 'lined' },
        schema_version: 1, question_id: null, question_revision: null,
        stimulus_id: null, stimulus_revision: null,
        source_question_node_id: 'child-q', anchor_before_node_id: null,
      },
    ] as CompositionNode[]
    const request = documentToReplaceRequest(documentFromNodes(server), 2)
    expect(request.nodes[0]).toMatchObject({ stimulus_id: 3 })
    expect(request.nodes[1]).toMatchObject({ source_question_node_id: 'child-q' })
  })
})

describe('材料题成组与并入', () => {
  it('同材料小题在首次出现处合成一个节点，独立题保持单题', () => {
    const rows = questionsToRootNodes([
      fakeQuestion(1),
      fakeQuestion(3, 1, { id: 7, position: 1 }),
      fakeQuestion(2),
      fakeQuestion(4, 1, { id: 7, position: 0 }),
    ])
    expect(rows.map(row => row.nodeType)).toEqual(['question', 'question_group', 'question'])
    expect(rows[1]!.stimulusId).toBe(7)
    expect(rows[1]!.children.map(child => child.questionId)).toEqual([4, 3])
  })

  it('并入已有节点时按实时位置插入、跳过已存在小题，且不重排已有小题', () => {
    const group = createQuestionGroupNode(7, [
      fakeQuestion(10, 1, { id: 7, position: 0 }),
      fakeQuestion(30, 1, { id: 7, position: 4 }),
    ])
    const positions = new Map([[10, 0], [20, 2], [30, 4]])
    const { node, added } = mergeQuestionsIntoGroupNode(group, [
      fakeQuestion(20, 1, { id: 7, position: 2 }),
      fakeQuestion(10, 1, { id: 7, position: 0 }),
    ], positions)
    expect(added).toBe(1)
    expect(node.children.map(child => child.questionId)).toEqual([10, 20, 30])
  })

  it('追加到文档时优先并入同材料节点，其余在末尾新建', () => {
    const existing = createQuestionGroupNode(7, [fakeQuestion(10, 1, { id: 7, position: 0 })])
    const { doc: next, added } = appendQuestionsToDocument(
      { nodes: [existing] },
      [fakeQuestion(11, 1, { id: 7, position: 1 }), fakeQuestion(50, 1, { id: 8, position: 0 }), fakeQuestion(99)],
      new Map([[10, 0]]),
    )
    expect(added).toBe(3)
    expect(next.nodes.map(node => node.nodeType)).toEqual(['question_group', 'question_group', 'question'])
    expect(next.nodes[0]!.children.map(child => child.questionId)).toEqual([10, 11])
    expect(next.nodes[1]!.stimulusId).toBe(8)
  })

  it('移除小题时连同其作答区一并移除', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    const q2 = createQuestionNode(fakeQuestion(2))
    const space = createAnswerSpaceNode(3, 'lined')
    space.sourceQuestionNodeId = q1.id
    const group = { ...createQuestionGroupNode(7, []), children: [q1, space, q2] }
    expect(removeQuestionFromGroupNode(group, q1.id).children.map(child => child.id)).toEqual([q2.id])
  })
})

describe('材料题递归题目行为', () => {
  it('统一参与编号、赋分；题目 stale 只收集根级题，材料题走自身状态', () => {
    const root = createQuestionNode(fakeQuestion(1, 1))
    const group = createQuestionGroupNode(5, [])
    const child = createQuestionNode(fakeQuestion(2, 1))
    child.props = { score: 2.5 }
    group.children = [child]
    const numbered = applyQuestionNumbers({ nodes: [root, group] }, 'global')
    expect(orderedScorableQuestions(numbered).map((item) => item.number)).toEqual(['1', '2'])
    expect(totalScore(numbered)).toBe(2.5)
    expect(collectStaleQuestionNodeIds(numbered, new Map([
      [1, { question_id: 1, current_revision: 2, available: true }],
      [2, { question_id: 2, current_revision: 2, available: true }],
    ]))).toEqual([root.id])
    expect(collectStaleQuestionGroupNodeIds([{
      node_id: group.id, stimulus_id: 5, stimulus_pinned_revision: 1, stimulus_current_revision: 1,
      stimulus_available: true, members: [], new_question_ids: [], structure_changed: true, stale: true,
    }])).toEqual([group.id])
  })

  it('question_details scope=all 为材料题小题生成 answer_item', () => {
    const group = createQuestionGroupNode(5, [])
    const child = createQuestionNode(fakeQuestion(2))
    group.children = [child]
    const details = createQuestionDetailsModule('all')
    const normalized = normalizeDocument({ nodes: [group, details] })
    expect(normalized.nodes[1]!.children.map((node) => node.sourceQuestionNodeId)).toEqual([child.id])
  })
})

describe('选项匹配按空位编号与赋分', () => {
  function matchingNode(): EditorNode {
    const question = {
      ...fakeQuestion(40),
      q_type: 'option_matching',
      content: {
        type: 'doc',
        content: [{ type: 'paragraph', content: [
          { type: 'blank', attrs: { blankId: 'b1' } },
          { type: 'blank', attrs: { blankId: 'b2' } },
        ] }],
      },
      answer: {
        kind: 'option_matching',
        slots: [{ id: 'b1', correct: 'opt_a' }, { id: 'b2', correct: 'opt_a' }],
        allow_reuse: true,
      },
    } as unknown as Question
    return createQuestionNode(question)
  }

  it('每个空位占一个题号，整题不带题号', () => {
    const before = createQuestionNode(fakeQuestion(1))
    const matching = matchingNode()
    const after = createQuestionNode(fakeQuestion(2))
    const numbered = applyQuestionNumbers(doc([before, matching, after]), 'global')
    expect(questionNumberOf(numbered.nodes[1]!)).toBe('')
    expect(questionSlotsOf(numbered.nodes[1]!)).toEqual({ b1: { number: '2' }, b2: { number: '3' } })
    expect(questionNumberOf(numbered.nodes[2]!)).toBe('4')
    expect(hasAnyQuestionNumber(doc([matching]))).toBe(false)
    expect(hasAnyQuestionNumber(applyQuestionNumbers(doc([matching]), 'global'))).toBe(true)
  })

  it('分数分布与合计按空位展开，写分值保留题号', () => {
    let node = matchingNode()
    node = { ...node, props: questionPropsWithSlot(node, 'b1', { number: '36' }) }
    node = { ...node, props: questionPropsWithSlot(node, 'b1', { score: 2 }) }
    node = { ...node, props: questionPropsWithSlot(node, 'b2', { score: 3 }) }
    const d = doc([node])
    expect(orderedScorableQuestions(d)).toEqual([
      { nodeId: node.id, slotId: 'b1', number: '36', score: 2 },
      { nodeId: node.id, slotId: 'b2', number: '', score: 3 },
    ])
    expect(totalScore(d)).toBe(5)
    node = { ...node, props: questionPropsWithSlot(node, 'b2', { score: null }) }
    expect(questionSlotsOf(node)).toEqual({ b1: { number: '36', score: 2 } })
  })

  it('序列化只发 slots，丢弃整题题号/分值与未知空位', () => {
    const node = matchingNode()
    node.props = { number: '9', score: 5, slots: { b1: { number: '1' }, zz: { number: '2' } } }
    const req = documentToReplaceRequest(doc([node]), 1)
    expect(req.nodes[0]!.props).toEqual({ slots: { b1: { number: '1' } } })
  })

  it('只读题干把已编号空位换成带下划线的题号', () => {
    const stem = stemWithSlotNumbers(matchingNode().questionContent!.content, { b1: '36' })
    const inline = stem!.content![0]!.content!
    expect(inline[0]).toEqual({ type: 'text', text: '\u00a0\u00a036\u00a0\u00a0', marks: [{ type: 'underline' }] })
    expect(inline[1]).toEqual({ type: 'blank', attrs: { blankId: 'b2' } })
  })
})

describe('脏检测与保存校验', () => {
  it('snapshotDocument 忽略 id / questionRevision / questionContent', () => {
    const q1 = createQuestionNode(fakeQuestion(1, 2))
    const s1 = snapshotDocument(doc([q1]))
    const q1b = createQuestionNode(fakeQuestion(1, 9))
    const s2 = snapshotDocument(doc([q1b]))
    expect(s1).toBe(s2)
  })

  it('内容变化改变快照', () => {
    const a = createRichTextNode(); a.content = richDoc('x')
    const b = createRichTextNode(); b.content = richDoc('y')
    expect(snapshotDocument(doc([a]))).not.toBe(snapshotDocument(doc([b])))
  })

  it('保存后快照稳定：由服务端响应重建应与保存前一致', () => {
    const q1 = createQuestionNode(fakeQuestion(1))
    const mod = createQuestionDetailsModule('all')
    const before = doc([q1, mod])
    const req = documentToReplaceRequest(before, 1)
    // 模拟服务端把请求 nodes 落库后回读（补齐 position/composition_id）。
    const server: CompositionNode[] = req.nodes.map((n, i) => ({
      id: n.id,
      composition_id: 9,
      parent_id: n.parent_id ?? null,
      slot: n.slot ?? null,
      position: i,
      node_kind: n.node_kind,
      node_type: n.node_type,
      content: n.node_type === 'question' ? { content_schema_version: 2, q_type: 'single_choice', content: richDoc('题干1'), options: null, answer: null, thinking: null, analysis: null, summary: null, difficulty: 1, source: null } : (n.content ?? null),
      props: n.props ?? null,
      schema_version: 1,
      question_id: n.question_id ?? null,
      question_revision: n.node_type === 'question' ? 1 : null,
      source_question_node_id: n.source_question_node_id ?? null,
      anchor_before_node_id: n.anchor_before_node_id ?? null,
    })) as CompositionNode[]
    const after = documentFromNodes(server)
    expect(snapshotDocument(after)).toBe(snapshotDocument(before))
  })

  it('collectDocumentIssues 标记空文本/空标题/缺题', () => {
    const empty = createRichTextNode(); empty.content = { type: 'doc', content: [{ type: 'paragraph' }] }
    const emptyHeading = createHeadingNode()
    const q = createQuestionNode(fakeQuestion(1)); q.questionId = null
    const issues = collectDocumentIssues(doc([empty, emptyHeading, q]))
    expect(issues).toHaveLength(3)
  })
})

describe('question 节点版本状态', () => {
  it('questionNodeStatus 计算 stale / deleted', () => {
    const q = createQuestionNode(fakeQuestion(1, 2))
    expect(questionNodeStatus(q, { question_id: 1, current_revision: 5, available: true })).toEqual({ stale: true, deleted: false })
    expect(questionNodeStatus(q, { question_id: 1, current_revision: 2, available: true })).toEqual({ stale: false, deleted: false })
    expect(questionNodeStatus(q, { question_id: 1, current_revision: null, available: false })).toEqual({ stale: false, deleted: true })
  })

  it('collectStaleQuestionNodeIds 返回过期 question 节点 UUID', () => {
    const q1 = createQuestionNode(fakeQuestion(1, 1))
    const q2 = createQuestionNode(fakeQuestion(2, 3))
    const d = doc([q1, q2])
    const map = new Map<number, QuestionRevisionStatus>([
      [1, { question_id: 1, current_revision: 5, available: true }],
      [2, { question_id: 2, current_revision: 3, available: true }],
    ])
    expect(collectStaleQuestionNodeIds(d, map)).toEqual([q1.id])
  })
})

describe('heading 富文本转换', () => {
  it('纯文本 → 单段落 RichDoc', () => {
    expect(headingTextToDoc('第一章')).toEqual(richDoc('第一章'))
    expect(headingTextToDoc('')).toEqual({ type: 'doc', content: [{ type: 'paragraph' }] })
  })
})

describe('选项排版', () => {
  const opts = (...texts: string[]) => texts.map((t, i) => ({ id: `opt_${i}`, label: String(i), content: richDoc(t) }))

  it('auto 按最长选项文本长度选列数', () => {
    expect(resolveOptionColumns(opts('12', '11', '8', '6'), 'auto')).toBe(4)
    expect(resolveOptionColumns(opts('十二个字的选项', 'B', 'C', 'D'), 'auto')).toBe(2)
    expect(resolveOptionColumns(opts('这是一个非常长的选项文本足够超过阈值了', 'B'), 'auto')).toBe(1)
  })

  it('auto 含图片/表格/块公式强制单列', () => {
    const withImage = [{ id: 'a', label: 'A', content: { type: 'doc' as const, content: [{ type: 'image', attrs: { src: 'x' } }] } }, { id: 'b', label: 'B', content: richDoc('B') }]
    expect(resolveOptionColumns(withImage, 'auto')).toBe(1)
  })

  it('固定列数按选项数收窄', () => {
    expect(resolveOptionColumns(opts('A', 'B', 'C', 'D'), 2)).toBe(2)
    expect(resolveOptionColumns(opts('A', 'B'), 4)).toBe(2)
    expect(resolveOptionColumns([], 4)).toBe(1)
  })

  it('questionOptionLayoutOf 读取与写入 props', () => {
    const node = createQuestionNode(fakeQuestion(1))
    expect(questionOptionLayoutOf(node)).toBe('auto')
    node.props = questionPropsWithOptionLayout(node, 4)
    expect(questionOptionLayoutOf(node)).toBe(4)
    node.props = questionPropsWithOptionLayout(node, 'auto')
    expect(questionOptionLayoutOf(node)).toBe('auto')
  })
})

describe('本稿修改过的题目（locallyModified）', () => {
  function localNode(revision = 1): EditorNode {
    const node = createQuestionNode(fakeQuestion(5, revision))
    node.questionContent = { ...node.questionContent!, content: richDoc('本稿改过') }
    node.locallyModified = true
    return node
  }

  it('从服务端节点读出标记，并只为本地修改节点送出 content', () => {
    const server = [
      { id: 'q1', composition_id: 1, parent_id: null, slot: null, position: 0, node_kind: 'block', node_type: 'question', content: { content_schema_version: 2, q_type: 'free_response', content: richDoc('本地'), options: null, answer: null, thinking: null, analysis: null, summary: null, difficulty: 1, source: null }, props: null, schema_version: 1, question_id: 1, question_revision: 1, content_locally_modified: true, source_question_node_id: null, anchor_before_node_id: null },
      { id: 'q2', composition_id: 1, parent_id: null, slot: null, position: 1, node_kind: 'block', node_type: 'question', content: { content_schema_version: 2, q_type: 'free_response', content: richDoc('题库'), options: null, answer: null, thinking: null, analysis: null, summary: null, difficulty: 1, source: null }, props: null, schema_version: 1, question_id: 2, question_revision: 1, source_question_node_id: null, anchor_before_node_id: null },
    ] as CompositionNode[]
    const d = documentFromNodes(server)
    expect(d.nodes.map((n) => n.locallyModified)).toEqual([true, false])

    const [local, plain] = documentToReplaceRequest(d, 1).nodes
    expect(local).toMatchObject({ content_locally_modified: true, content: { content: richDoc('本地') } })
    expect(plain).not.toHaveProperty('content')
    expect(plain).not.toHaveProperty('content_locally_modified')
  })

  it('本地修改标记参与脏检测', () => {
    const node = localNode()
    const before = snapshotDocument(doc([{ ...node, locallyModified: false }]))
    expect(snapshotDocument(doc([node]))).not.toBe(before)
  })

  it('“同步全部”跳过本稿修改过的过期题', () => {
    const local = localNode(1)
    const plain = createQuestionNode(fakeQuestion(6, 1))
    const statusMap = new Map<number, QuestionRevisionStatus>([
      [5, { question_id: 5, current_revision: 2, available: true }],
      [6, { question_id: 6, current_revision: 2, available: true }],
    ])
    expect(collectStaleQuestionNodeIds(doc([local, plain]), statusMap)).toEqual([plain.id])
  })
})
