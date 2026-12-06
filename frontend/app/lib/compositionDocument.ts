// 组稿编辑态文档模型（CompositionNode AST 阶段）——纯函数，不依赖 Nuxt 运行时。
// 与后端 app/schemas/composition.py + app/services/composition_service.py 契约对齐：
// - 客户端生成节点 UUID（无 temp_id / id_map 往返）。
// - question_details module 的 answer_item 子节点由「规范化」按 scope 派生（镜像服务端
//   _normalize_module_children），重复 question_id 因 question 节点 UUID 不同而各自保留。
// - 序列化整棵 AST 为 PUT .../nodes 载荷；position 不由客户端传入。

import type {
  AnswerFieldKey,
  AnswerItemOverride,
  AnswerItemProps,
  AnswerSpaceProps,
  AnswerSpaceStyle,
  CompositionNode,
  CompositionNodeInput,
  CompositionNodeType,
  CompositionNodesReplaceRequest,
  DetailScope,
  HeadingLevel,
  HeadingProps,
  OptionLayout,
  QuestionContentSnapshot,
  QuestionDetailsProps,
  QuestionProps,
  QuestionSlotProps,
  QuestionGroupRevisionStatus,
  QuestionRevisionStatus,
} from '@/types/composition'
import { ANSWER_FIELD_KEYS, BODY_SLOT } from '@/types/composition'
import { resolveAnswerSpacePropsOrFallback } from '@/lib/answerSpaceRules'
import { translate } from '@/lib/locale'
import type { Question, RichDocNode, RichNode } from '@/types'
import { isEmptyRichDoc, richDocToPlainText } from '@/components/rich-editor/richDoc'

/** 编辑态节点：id 为客户端生成的稳定 UUID（同时用作渲染 key）。children 仅 module 使用。 */
export interface EditorNode {
  id: string
  nodeType: CompositionNodeType
  content: RichDocNode | null
  props: HeadingProps | QuestionDetailsProps | AnswerItemProps | QuestionProps | AnswerSpaceProps | null
  // question 节点：questionId 引用题库题目；questionRevision/questionContent 由服务端冻结。
  questionId: number | null
  questionRevision: number | null
  questionContent: QuestionContentSnapshot | null
  // question 节点：questionContent 是本稿内修改过的副本（与题库不同）。
  locallyModified?: boolean
  // question_group root 的冻结来源：content 为材料快照，children 为所选小题/作答区/说明块。
  // stimulusRevision 钉住材料 content_revision。
  stimulusId?: number | null
  stimulusRevision?: number | null
  // module 子节点专用软指针。
  sourceQuestionNodeId: string | null
  anchorBeforeNodeId: string | null
  // 节点内容格式版本；rich_text 为 2 表示「content 恰好一个顶层块」（单文档画布产出）。
  schemaVersion?: number
  // question_details module 的规范化子节点序列（answer_item + 自定义 heading/rich_text）。
  children: EditorNode[]
}

/** 编辑态文档：有序的 root 节点。 */
export interface EditorDocument {
  nodes: EditorNode[]
}

// --------------------------------------------------------------------------- //
// UUID / 工厂
// --------------------------------------------------------------------------- //

/** 生成合法 UUID（后端会校验 uuid 格式）；优先 crypto.randomUUID，回退手写 v4。 */
export function generateNodeId(): string {
  const g = globalThis as { crypto?: { randomUUID?: () => string } }
  if (g.crypto?.randomUUID) return g.crypto.randomUUID()
  // RFC 4122 v4 回退。
  const hex = '0123456789abcdef'
  let out = ''
  for (let i = 0; i < 36; i += 1) {
    if (i === 8 || i === 13 || i === 18 || i === 23) out += '-'
    else if (i === 14) out += '4'
    else if (i === 19) out += hex[(Math.floor(Math.random() * 4) + 8)]
    else out += hex[Math.floor(Math.random() * 16)]
  }
  return out
}

function emptyParagraphDoc(): RichDocNode {
  return { type: 'doc', content: [{ type: 'paragraph' }] }
}

function baseNode(nodeType: CompositionNodeType): EditorNode {
  return {
    id: generateNodeId(),
    nodeType,
    content: null,
    props: null,
    questionId: null,
    questionRevision: null,
    questionContent: null,
    stimulusId: null,
    stimulusRevision: null,
    sourceQuestionNodeId: null,
    anchorBeforeNodeId: null,
    children: [],
  }
}

export function createRichTextNode(): EditorNode {
  const node = baseNode('rich_text')
  node.content = emptyParagraphDoc()
  return node
}

export function createHeadingNode(level: HeadingLevel = 2): EditorNode {
  const node = baseNode('heading')
  node.content = emptyParagraphDoc()
  node.props = { level }
  return node
}

export function createPageBreakNode(): EditorNode {
  return baseNode('page_break')
}

/** 作答空间：缺省值与后端 resolver 的兜底规则一致。 */
export function createAnswerSpaceNode(
  lines?: number,
  style?: AnswerSpaceStyle,
): EditorNode {
  const fallback = resolveAnswerSpacePropsOrFallback(null, null)
  const node = baseNode('answer_space')
  node.props = { lines: lines ?? fallback.lines, style: style ?? fallback.style }
  return node
}

/** 把实时题目冻结为 question 节点的内容快照（不含 id/revision，与后端 QuestionContentSnapshot 对齐）。 */
export function questionContentSnapshotFromQuestion(q: Question): QuestionContentSnapshot {
  return {
    content_schema_version: q.content_schema_version,
    q_type: q.q_type,
    content: q.content ?? null,
    options: q.options ?? null,
    answer: q.answer ?? null,
    thinking: q.thinking ?? null,
    analysis: q.analysis ?? null,
    summary: q.summary ?? null,
    difficulty: q.difficulty,
    source: q.source ?? null,
  }
}

export function createQuestionNode(question: Question): EditorNode {
  const node = baseNode('question')
  node.questionId = question.id
  node.questionRevision = question.content_revision
  node.questionContent = questionContentSnapshotFromQuestion(question)
  return node
}

function byStimulusPosition(left: Question, right: Question): number {
  return (left.stimulus_position ?? 0) - (right.stimulus_position ?? 0) || left.id - right.id
}

/**
 * 新建材料题节点：所选小题按材料顺序排列；材料正文与 revision 由服务端在首次保存时冻结。
 * 调用方保证 questions 均属于 stimulusId。
 */
export function createQuestionGroupNode(stimulusId: number, questions: Question[]): EditorNode {
  const node = baseNode('question_group')
  node.stimulusId = stimulusId
  node.children = [...questions].sort(byStimulusPosition).map(createQuestionNode)
  return node
}

/**
 * 把同材料的小题并入已有材料题节点（已存在的 question_id 跳过）。
 * 已有小题顺序不动（服务端禁止重排），新小题按实时位置插到首个位置更靠后的已有小题之前。
 */
export function mergeQuestionsIntoGroupNode(
  groupNode: EditorNode,
  questions: Question[],
  livePositionById: ReadonlyMap<number, number>,
): { node: EditorNode; added: number } {
  const existingIds = new Set(
    groupNode.children.filter(child => child.nodeType === 'question').map(child => child.questionId),
  )
  const fresh = questions.filter(question => !existingIds.has(question.id)).sort(byStimulusPosition)
  const children = groupNode.children.slice()
  for (const question of fresh) {
    const position = question.stimulus_position ?? Number.MAX_SAFE_INTEGER
    const before = children.findIndex(child =>
      child.nodeType === 'question'
      && child.questionId != null
      && (livePositionById.get(child.questionId) ?? -1) > position,
    )
    const inserted = createQuestionNode(question)
    if (before < 0) {
      children.push(inserted)
    } else {
      // 锚定到该小题的说明块仍紧贴它，新题插在这些说明块之前。
      let at = before
      while (at > 0 && children[at - 1]!.anchorBeforeNodeId === children[before]!.id) at -= 1
      children.splice(at, 0, inserted)
    }
  }
  return { node: { ...groupNode, children }, added: fresh.length }
}

/** 从材料题节点移除一道小题及其作答区；锚定到它的说明块交给规范化顺延。 */
export function removeQuestionFromGroupNode(groupNode: EditorNode, questionNodeId: string): EditorNode {
  return {
    ...groupNode,
    children: groupNode.children.filter(child =>
      child.id !== questionNodeId
      && !(child.nodeType === 'answer_space' && child.sourceQuestionNodeId === questionNodeId),
    ),
  }
}

/**
 * 把一批题目转成待插入的 root 行：依赖同一材料的小题在其首次出现处合成一个材料题节点，
 * 独立题保持单题节点。依赖材料的小题不能以独立节点进入稿件（服务端会拒绝）。
 */
export function questionsToRootNodes(questions: Question[]): EditorNode[] {
  const byStimulus = new Map<number, Question[]>()
  for (const question of questions) {
    if (question.stimulus_id == null) continue
    const bucket = byStimulus.get(question.stimulus_id) ?? []
    bucket.push(question)
    byStimulus.set(question.stimulus_id, bucket)
  }
  const rows: EditorNode[] = []
  const emitted = new Set<number>()
  for (const question of questions) {
    if (question.stimulus_id == null) {
      rows.push(createQuestionNode(question))
    } else if (!emitted.has(question.stimulus_id)) {
      emitted.add(question.stimulus_id)
      rows.push(createQuestionGroupNode(question.stimulus_id, byStimulus.get(question.stimulus_id)!))
    }
  }
  return rows
}

/**
 * 追加题目到文档末尾：同材料小题优先并入已有的第一个同材料节点，否则新建材料题节点。
 * livePositionById 需覆盖被并入节点里已有小题的实时 stimulus_position，用于确定插入位置。
 */
export function appendQuestionsToDocument(
  doc: EditorDocument,
  questions: Question[],
  livePositionById: ReadonlyMap<number, number>,
): { doc: EditorDocument; added: number } {
  let nodes = doc.nodes.slice()
  let added = 0
  const pending: Question[] = []
  const byStimulus = new Map<number, Question[]>()
  for (const question of questions) {
    if (question.stimulus_id == null) {
      pending.push(question)
      continue
    }
    const bucket = byStimulus.get(question.stimulus_id) ?? []
    bucket.push(question)
    byStimulus.set(question.stimulus_id, bucket)
  }
  for (const [stimulusId, bucket] of byStimulus) {
    const index = nodes.findIndex(node => node.nodeType === 'question_group' && node.stimulusId === stimulusId)
    if (index < 0) {
      pending.push(...bucket)
      continue
    }
    const merged = mergeQuestionsIntoGroupNode(nodes[index]!, bucket, livePositionById)
    nodes = nodes.map((node, i) => (i === index ? merged.node : node))
    added += merged.added
  }
  const appended = questionsToRootNodes(questions.filter(question => pending.includes(question)))
  added += pending.length
  return { doc: insertRootNodesAfter({ nodes }, nodes.length - 1, appended), added }
}

function defaultDetailFields(): Record<AnswerFieldKey, boolean> {
  return { answer: true, thinking: false, analysis: false, summary: false }
}

/** 新建 question_details module（子节点由规范化派生）。 */
export function createQuestionDetailsModule(
  scope: DetailScope = 'all',
  fields: Record<AnswerFieldKey, boolean> = defaultDetailFields(),
): EditorNode {
  const node = baseNode('question_details')
  node.props = { scope, fields: { ...fields } }
  return node
}

/** 汇总模块预设：默认仅答案、标题「参考答案」；解析等其余字段由用户在模块内自行勾选。 */
export const DETAIL_PRESETS = {
  summary: (scope: DetailScope = 'all'): EditorNode => {
    const moduleNode = createQuestionDetailsModule(scope, {
      answer: true,
      thinking: false,
      analysis: false,
      summary: false,
    })
    const heading = createHeadingNode(2)
    heading.content = headingTextToDoc('参考答案')
    moduleNode.children = [heading]
    return moduleNode
  },
} as const

function defaultAnswerItemOverrides(): Record<AnswerFieldKey, AnswerItemOverride> {
  return { answer: null, thinking: null, analysis: null, summary: null }
}

export function defaultAnswerItemProps(): AnswerItemProps {
  return { included: true, overrides: defaultAnswerItemOverrides() }
}

// --------------------------------------------------------------------------- //
// 类型化 props 访问器
// --------------------------------------------------------------------------- //

export function headingLevelOf(node: EditorNode): HeadingLevel {
  return (node.props as HeadingProps | null)?.level ?? 2
}

/** 读作答空间属性（缺省 3 行空白）。 */
export function answerSpacePropsOf(node: EditorNode): AnswerSpaceProps {
  const p = node.props as AnswerSpaceProps | null
  const lines = typeof p?.lines === 'number' && p.lines >= 1 ? Math.round(p.lines) : 3
  const style: AnswerSpaceStyle = p?.style === 'lined' ? 'lined' : 'blank'
  return { lines, style }
}

export function questionNumberOf(node: EditorNode): string {
  const n = (node.props as QuestionProps | null)?.number
  return typeof n === 'string' ? n : ''
}

/** 选项匹配题：每个空位单独编号、赋分，不使用整题 number/score。 */
export function isOptionMatchingNode(node: EditorNode): boolean {
  return node.nodeType === 'question' && node.questionContent?.q_type === 'option_matching'
}

/** 冻结答案中的空位 id（按题干顺序）。 */
export function questionSlotIds(node: EditorNode): string[] {
  const answer = node.questionContent?.answer
  return answer?.kind === 'option_matching' ? answer.slots.map((slot) => slot.id) : []
}

export function questionSlotsOf(node: EditorNode): Record<string, QuestionSlotProps> {
  return (node.props as QuestionProps | null)?.slots ?? {}
}

/** 空位题号映射（blankId → 题号），未编号的空位不出现。 */
export function slotNumbersOf(slots: Record<string, QuestionSlotProps> | null | undefined): Record<string, string> {
  const out: Record<string, string> = {}
  for (const [slotId, entry] of Object.entries(slots ?? {})) {
    if (entry?.number) out[slotId] = entry.number
  }
  return out
}

/** 只读渲染用：把已编号的 blank 换成带下划线的题号文本（不改 schema，不回写）。 */
export function stemWithSlotNumbers(
  content: RichDocNode | null | undefined,
  numbers: Record<string, string>,
): RichDocNode | null {
  if (!content) return null
  if (!Object.keys(numbers).length) return content
  const visit = (node: RichNode): RichNode => {
    const blankId = node.type === 'blank' ? (node.attrs?.blankId as string | undefined) : undefined
    if (blankId && numbers[blankId]) {
      return { type: 'text', text: `\u00a0\u00a0${numbers[blankId]}\u00a0\u00a0`, marks: [{ type: 'underline' }] }
    }
    return node.content ? { ...node, content: node.content.map(visit) } : node
  }
  return { ...content, content: (content.content ?? []).map(visit) }
}

function carrySlots(cur: QuestionProps, next: QuestionProps): QuestionProps {
  if (cur.slots && Object.keys(cur.slots).length) next.slots = cur.slots
  return next
}

/** 合并出新的 question props（写入/清除某个空位的题号或分值，其他属性保留）。 */
export function questionPropsWithSlot(
  node: EditorNode,
  slotId: string,
  patch: { number?: string | null; score?: number | null },
): QuestionProps {
  const cur = (node.props as QuestionProps | null) ?? {}
  const entry: QuestionSlotProps = { ...(cur.slots?.[slotId] ?? {}) }
  if ('number' in patch) {
    if (patch.number) entry.number = patch.number
    else delete entry.number
  }
  if ('score' in patch) {
    if (patch.score != null) entry.score = patch.score
    else delete entry.score
  }
  const slots = { ...(cur.slots ?? {}) }
  if (Object.keys(entry).length) slots[slotId] = entry
  else delete slots[slotId]
  const next: QuestionProps = { ...cur }
  delete next.slots
  return Object.keys(slots).length ? { ...next, slots } : next
}

/** 合并出新的 question props（保留 show/optionLayout/score，写入/清除题号）。 */
export function questionPropsWithNumber(node: EditorNode, number: string): QuestionProps {
  const cur = (node.props as QuestionProps | null) ?? {}
  const next: QuestionProps = {}
  if (number) next.number = number
  if (cur.show && Object.keys(cur.show).length) next.show = cur.show
  if (cur.optionLayout && cur.optionLayout !== 'auto') next.optionLayout = cur.optionLayout
  if (cur.score != null) next.score = cur.score
  return carrySlots(cur, next)
}

/** 题目分值（null 表示未填）。 */
export function questionScoreOf(node: EditorNode): number | null {
  const s = (node.props as QuestionProps | null)?.score
  return typeof s === 'number' ? s : null
}

/** 合并出新的 question props（保留 number/show/optionLayout，写入/清除分值）。 */
export function questionPropsWithScore(node: EditorNode, score: number | null): QuestionProps {
  const cur = (node.props as QuestionProps | null) ?? {}
  const next: QuestionProps = {}
  if (cur.number) next.number = cur.number
  if (cur.show && Object.keys(cur.show).length) next.show = cur.show
  if (cur.optionLayout && cur.optionLayout !== 'auto') next.optionLayout = cur.optionLayout
  if (score != null) next.score = score
  return carrySlots(cur, next)
}

/** 题目级字段显隐覆盖：true/false=显式，null=继承全局。 */
export function questionShowOverride(node: EditorNode, key: AnswerFieldKey): boolean | null {
  const v = (node.props as QuestionProps | null)?.show?.[key]
  return typeof v === 'boolean' ? v : null
}

/** 有效可见：题目级覆盖 ?? 全局开关。 */
export function effectiveQuestionField(
  node: EditorNode,
  globalFields: Record<AnswerFieldKey, boolean>,
  key: AnswerFieldKey,
): boolean {
  const override = questionShowOverride(node, key)
  return override == null ? Boolean(globalFields[key]) : override
}

/** 合并出新的 question props（保留 number/optionLayout，写入/清除某字段的 show 覆盖）。 */
export function questionPropsWithShow(
  node: EditorNode,
  key: AnswerFieldKey,
  value: boolean | null,
): QuestionProps {
  const cur = (node.props as QuestionProps | null) ?? {}
  const show: Partial<Record<AnswerFieldKey, boolean | null>> = { ...(cur.show ?? {}) }
  if (value == null) delete show[key]
  else show[key] = value
  const next: QuestionProps = {}
  if (cur.number) next.number = cur.number
  if (Object.keys(show).length) next.show = show
  if (cur.optionLayout && cur.optionLayout !== 'auto') next.optionLayout = cur.optionLayout
  if (cur.score != null) next.score = cur.score
  return carrySlots(cur, next)
}

/** 读取选项排版覆盖；缺省/非法值视为 'auto'。 */
export function questionOptionLayoutOf(node: EditorNode): OptionLayout {
  const v = (node.props as QuestionProps | null)?.optionLayout
  return v === 1 || v === 2 || v === 4 ? v : 'auto'
}

/** 合并出新的 question props（保留 number/show，写入选项排版；'auto' 表示清除）。 */
export function questionPropsWithOptionLayout(node: EditorNode, layout: OptionLayout): QuestionProps {
  const cur = (node.props as QuestionProps | null) ?? {}
  const next: QuestionProps = {}
  if (cur.number) next.number = cur.number
  if (cur.show && Object.keys(cur.show).length) next.show = { ...cur.show }
  if (layout !== 'auto') next.optionLayout = layout
  if (cur.score != null) next.score = cur.score
  return carrySlots(cur, next)
}

// 选项含图片/表格/块公式时视为“宽内容”，auto 模式强制单列。
function optionHasWideContent(doc: RichDocNode | null | undefined): boolean {
  if (!doc) return false
  let found = false
  const walk = (n: RichNode): void => {
    if (found) return
    if (n.type === 'image' || n.type === 'table' || n.type === 'blockMath') {
      found = true
      return
    }
    for (const c of n.content ?? []) walk(c)
  }
  for (const n of doc.content ?? []) walk(n)
  return found
}

/** 计算选项渲染列数：手动固定 1/2/4（按选项数收窄），auto 按最长选项文本长度自适应。 */
export function resolveOptionColumns(
  options: ReadonlyArray<{ content: RichDocNode | null }> | null | undefined,
  layout: OptionLayout,
): number {
  const count = options?.length ?? 0
  if (count === 0) return 1
  if (layout === 1 || layout === 2 || layout === 4) return Math.min(layout, count)
  let maxLen = 0
  for (const opt of options ?? []) {
    if (optionHasWideContent(opt.content)) return 1
    maxLen = Math.max(maxLen, richDocToPlainText(opt.content).length)
  }
  const desired = maxLen <= 4 ? 4 : maxLen <= 12 ? 2 : 1
  return Math.min(desired, count)
}

export function detailPropsOf(node: EditorNode): QuestionDetailsProps {
  return (node.props as QuestionDetailsProps | null) ?? { scope: 'all', fields: defaultDetailFields() }
}

export function answerItemPropsOf(node: EditorNode): AnswerItemProps {
  return (node.props as AnswerItemProps | null) ?? defaultAnswerItemProps()
}

// --------------------------------------------------------------------------- //
// 服务端 nodes ⇄ 编辑态文档
// --------------------------------------------------------------------------- //

/** 由服务端返回的扁平 CompositionNode[] 构造编辑态文档（root 树 + module 子树）。 */
export function documentFromNodes(nodes: CompositionNode[]): EditorDocument {
  const byId = new Map<string, EditorNode>()
  const childrenByParent = new Map<string, CompositionNode[]>()
  const roots: CompositionNode[] = []

  for (const n of nodes) {
    if (n.parent_id == null) {
      roots.push(n)
    } else {
      const arr = childrenByParent.get(n.parent_id) ?? []
      arr.push(n)
      childrenByParent.set(n.parent_id, arr)
    }
  }

  const toEditor = (n: CompositionNode): EditorNode => {
    const node = baseNode(n.node_type)
    node.id = n.id
    node.props = (n.props as EditorNode['props']) ?? null
    node.schemaVersion = n.schema_version
    if (n.node_type === 'question') {
      node.questionId = n.question_id
      node.questionRevision = n.question_revision
      node.questionContent = (n.content as QuestionContentSnapshot | null) ?? null
      node.locallyModified = Boolean(n.content_locally_modified)
    } else if (n.node_type === 'question_group') {
      node.content = n.content
      node.stimulusId = n.stimulus_id
      node.stimulusRevision = n.stimulus_revision
    } else if (n.node_type === 'answer_item' || n.node_type === 'answer_space') {
      node.sourceQuestionNodeId = n.source_question_node_id
      if (n.node_type === 'answer_space') node.content = null
    } else {
      node.content = (n.content as RichDocNode | null) ?? null
      node.anchorBeforeNodeId = n.anchor_before_node_id ?? null
    }
    byId.set(node.id, node)
    return node
  }

  const orderByPosition = (list: CompositionNode[]) =>
    [...list].sort((a, b) => a.position - b.position || a.id.localeCompare(b.id))

  const buildTree = (n: CompositionNode): EditorNode => {
    const editor = toEditor(n)
    editor.children = orderByPosition(childrenByParent.get(n.id) ?? []).map(buildTree)
    return editor
  }
  const rootNodes = orderByPosition(roots).map(buildTree)

  return { nodes: rootNodes }
}

// --------------------------------------------------------------------------- //
// 规范化：镜像服务端 _normalize_module_children
// --------------------------------------------------------------------------- //

/** 文档前序中的所有可计分题：root question + question_group 成员 question。 */
export function documentQuestionNodes(doc: EditorDocument): EditorNode[] {
  const result: EditorNode[] = []
  const visit = (node: EditorNode): void => {
    if (node.nodeType === 'question') result.push(node)
    for (const child of node.children) visit(child)
  }
  for (const node of doc.nodes) visit(node)
  return result
}

/**
 * 按 module scope 规范化单个 module 的子节点序列（不修改入参）。
 * - scope=all → 整稿全部 root question 节点；before → module 之前的 root question 节点。
 * - 每个范围内 question 节点产出一条 answer_item（按 question 节点 UUID 归属，重复 question_id 各自保留）。
 * - 尽量复用现有 answer_item（按 sourceQuestionNodeId 顺序消费）以保留 id / included / overrides。
 * - 自定义 heading/rich_text 按 anchorBeforeNodeId 混排；未锚定者按其相对首个 answer_item 的位置
 *   落到置顶（leading）或置尾（trailing），悬空锚点同此规则（保序）。
 */
function normalizeSingleModule(
  moduleNode: EditorNode,
  scopedQuestions: EditorNode[],
): EditorNode[] {
  const clientBySource = new Map<string, EditorNode[]>()
  for (const child of moduleNode.children) {
    if (child.nodeType === 'answer_item' && child.sourceQuestionNodeId) {
      const arr = clientBySource.get(child.sourceQuestionNodeId) ?? []
      arr.push(child)
      clientBySource.set(child.sourceQuestionNodeId, arr)
    }
  }

  const answerItems: EditorNode[] = scopedQuestions.map((q) => {
    const pool = clientBySource.get(q.id)
    const reused = pool && pool.length ? pool.shift() : undefined
    if (reused) {
      return {
        ...reused,
        sourceQuestionNodeId: q.id,
        props: reused.props ?? defaultAnswerItemProps(),
        anchorBeforeNodeId: null,
        children: [],
      }
    }
    const fresh = baseNode('answer_item')
    fresh.sourceQuestionNodeId = q.id
    fresh.props = defaultAnswerItemProps()
    return fresh
  })

  const finalIds = new Set(answerItems.map((ai) => ai.id))
  const anchored = new Map<string, EditorNode[]>()
  const leading: EditorNode[] = []
  const trailing: EditorNode[] = []
  // 未锚定的自定义节点：位于首个 answer_item 之前 → 置顶（leading），之后 → 置尾。
  let seenAnswerItem = false
  for (const child of moduleNode.children) {
    if (child.nodeType === 'answer_item') {
      seenAnswerItem = true
      continue
    }
    if (child.nodeType !== 'heading' && child.nodeType !== 'rich_text') continue
    if (child.anchorBeforeNodeId && finalIds.has(child.anchorBeforeNodeId)) {
      const arr = anchored.get(child.anchorBeforeNodeId) ?? []
      arr.push(child)
      anchored.set(child.anchorBeforeNodeId, arr)
    } else if (!seenAnswerItem) {
      leading.push({ ...child, anchorBeforeNodeId: null })
    } else {
      trailing.push({ ...child, anchorBeforeNodeId: null })
    }
  }

  const ordered: EditorNode[] = [...leading]
  for (const ai of answerItems) {
    for (const custom of anchored.get(ai.id) ?? []) ordered.push(custom)
    ordered.push(ai)
  }
  ordered.push(...trailing)
  return ordered
}

/**
 * 规范化单个材料题节点的子节点序列（镜像服务端 _normalize_question_group_children）。
 * - 小题顺序不变；作答区按 sourceQuestionNodeId 紧跟其小题。
 * - 自定义 heading/rich_text 按 anchorBeforeNodeId 排在目标小题之前；未锚定者按其相对
 *   首道小题的位置置顶（材料之后、首题之前）或置尾，悬空锚点同此规则。
 */
function normalizeQuestionGroup(groupNode: EditorNode): EditorNode[] {
  const questions = groupNode.children.filter(child => child.nodeType === 'question')
  const questionIds = new Set(questions.map(q => q.id))
  const answerSpaceBySource = new Map<string, EditorNode>()
  for (const child of groupNode.children) {
    if (child.nodeType === 'answer_space' && child.sourceQuestionNodeId) {
      answerSpaceBySource.set(child.sourceQuestionNodeId, child)
    }
  }

  const anchored = new Map<string, EditorNode[]>()
  const leading: EditorNode[] = []
  const trailing: EditorNode[] = []
  let seenQuestion = false
  for (const child of groupNode.children) {
    if (child.nodeType === 'question') {
      seenQuestion = true
      continue
    }
    if (child.nodeType !== 'heading' && child.nodeType !== 'rich_text') continue
    if (child.anchorBeforeNodeId && questionIds.has(child.anchorBeforeNodeId)) {
      const arr = anchored.get(child.anchorBeforeNodeId) ?? []
      arr.push(child)
      anchored.set(child.anchorBeforeNodeId, arr)
    } else if (!seenQuestion) {
      leading.push({ ...child, anchorBeforeNodeId: null })
    } else {
      trailing.push({ ...child, anchorBeforeNodeId: null })
    }
  }

  const ordered: EditorNode[] = [...leading]
  const consumed = new Set<string>()
  for (const q of questions) {
    for (const custom of anchored.get(q.id) ?? []) ordered.push(custom)
    ordered.push(q)
    const space = answerSpaceBySource.get(q.id)
    if (space) {
      ordered.push(space)
      consumed.add(space.id)
    }
  }
  // 源小题已不在children中的作答区仍保留，交由服务端裁决，避免本地静默丢弃。
  for (const child of groupNode.children) {
    if (child.nodeType === 'answer_space' && !consumed.has(child.id)) ordered.push(child)
  }
  ordered.push(...trailing)
  return ordered
}

/** 规范化整篇文档的所有 module 子节点，返回新文档（不改入参）。 */
export function normalizeDocument(doc: EditorDocument): EditorDocument {
  const questions = documentQuestionNodes(doc)

  const nodes = doc.nodes.map((node, rootIndex) => {
    if (node.nodeType === 'question_group') {
      return { ...node, children: normalizeQuestionGroup(node) }
    }
    if (node.nodeType !== 'question_details') return node
    const props = detailPropsOf(node)
    const scoped =
      props.scope === 'all'
        ? questions
        : documentQuestionNodes({ nodes: doc.nodes.slice(0, rootIndex) })
    return { ...node, children: normalizeSingleModule(node, scoped) }
  })

  return { nodes }
}

// --------------------------------------------------------------------------- //
// 题号：一次性填充所有 root question 节点（覆盖已有）
// --------------------------------------------------------------------------- //

export type NumberingMode = 'global' | 'heading'

/** 是否已有任意 question 节点（或选项匹配空位）带题号。 */
export function hasAnyQuestionNumber(doc: EditorDocument): boolean {
  return documentQuestionNodes(doc).some(
    (n) => questionNumberOf(n) !== '' || Object.values(questionSlotsOf(n)).some((slot) => slot.number),
  )
}

/**
 * 填充所有 question 节点的题号（覆盖已有）；选项匹配题每个空位占一个题号。
 * - global：按顺序 1,2,3…
 * - heading：以 H2 标题为分组边界（H1 不分组），组内 g.n；首个 H2 前的题目归第 1 组，空组跳过。
 */
export function applyQuestionNumbers(doc: EditorDocument, mode: NumberingMode): EditorDocument {
  let global = 0
  let group = 0
  let inGroup = 0
  let pendingNewGroup = false
  const nextNumber = (): string => {
    if (mode === 'global') {
      global += 1
      return String(global)
    }
    if (group === 0) {
      group = 1
      inGroup = 0
    } else if (pendingNewGroup) {
      group += 1
      inGroup = 0
      pendingNewGroup = false
    }
    inGroup += 1
    return `${group}.${inGroup}`
  }
  const numberNode = (node: EditorNode): EditorNode => {
    if (node.nodeType === 'heading' && headingLevelOf(node) === 2) {
      if (group > 0) pendingNewGroup = true
      return { ...node, children: node.children.map(numberNode) }
    }
    if (node.nodeType !== 'question') return { ...node, children: node.children.map(numberNode) }
    if (isOptionMatchingNode(node)) {
      let numbered: EditorNode = node
      for (const slotId of questionSlotIds(node)) {
        numbered = { ...numbered, props: questionPropsWithSlot(numbered, slotId, { number: nextNumber() }) }
      }
      return numbered
    }
    return { ...node, props: questionPropsWithNumber(node, nextNumber()) }
  }
  const nodes = doc.nodes.map(numberNode)
  return { nodes }
}

export interface ScorableItem {
  nodeId: string
  /** 选项匹配题的空位 id；普通题为 undefined。 */
  slotId?: string
  number: string
  score: number | null
}

/** 按文档顺序列出计分点（题号 + 分值），选项匹配题按空位展开，供分数分布卡片渲染。 */
export function orderedScorableQuestions(doc: EditorDocument): ScorableItem[] {
  return documentQuestionNodes(doc).flatMap((n): ScorableItem[] => {
    if (!isOptionMatchingNode(n)) {
      return [{ nodeId: n.id, number: questionNumberOf(n), score: questionScoreOf(n) }]
    }
    const slots = questionSlotsOf(n)
    return questionSlotIds(n).map((slotId) => ({
      nodeId: n.id,
      slotId,
      number: slots[slotId]?.number ?? '',
      score: slots[slotId]?.score ?? null,
    }))
  })
}

/** 已填分值之和（未填不计入）。 */
export function totalScore(doc: EditorDocument): number {
  return orderedScorableQuestions(doc).reduce((sum, item) => sum + (item.score ?? 0), 0)
}

// --------------------------------------------------------------------------- //
// 序列化为 PUT .../nodes 载荷
// --------------------------------------------------------------------------- //

/** 组装 question 节点上送的 props；选项匹配题只送有效空位的 slots，其他题型不送 slots。 */
function questionInputProps(node: EditorNode): Record<string, unknown> | undefined {
  const props = node.props as QuestionProps | null
  const matching = isOptionMatchingNode(node)
  const out: Record<string, unknown> = {}
  const number = questionNumberOf(node)
  if (number && !matching) out.number = number
  if (props?.show) {
    const show: Record<string, boolean> = {}
    for (const key of ANSWER_FIELD_KEYS) {
      const v = props.show[key]
      if (typeof v === 'boolean') show[key] = v
    }
    if (Object.keys(show).length) out.show = show
  }
  const layout = questionOptionLayoutOf(node)
  if (layout !== 'auto') out.optionLayout = layout
  const score = questionScoreOf(node)
  if (score != null && !matching) out.score = score
  if (matching) {
    const current = questionSlotsOf(node)
    const slots: Record<string, QuestionSlotProps> = {}
    for (const slotId of questionSlotIds(node)) {
      const entry = current[slotId]
      if (entry && (entry.number || entry.score != null)) slots[slotId] = { ...entry }
    }
    if (Object.keys(slots).length) out.slots = slots
  }
  return Object.keys(out).length ? out : undefined
}

function nodeToInput(node: EditorNode, parentId: string | null): CompositionNodeInput {
  const slot = parentId == null ? undefined : BODY_SLOT
  switch (node.nodeType) {
    case 'rich_text':
      return { id: node.id, parent_id: parentId, slot, node_kind: 'block', node_type: 'rich_text', content: node.content, ...(node.schemaVersion ? { schema_version: node.schemaVersion } : {}), ...(node.anchorBeforeNodeId ? { anchor_before_node_id: node.anchorBeforeNodeId } : {}) }
    case 'heading':
      return { id: node.id, parent_id: parentId, slot, node_kind: 'block', node_type: 'heading', content: node.content, props: { level: headingLevelOf(node) }, ...(node.schemaVersion ? { schema_version: node.schemaVersion } : {}), ...(node.anchorBeforeNodeId ? { anchor_before_node_id: node.anchorBeforeNodeId } : {}) }
    case 'question':
      return {
        id: node.id,
        ...(parentId ? { parent_id: parentId, slot } : {}),
        node_kind: 'block',
        node_type: 'question',
        question_id: node.questionId,
        ...(questionInputProps(node) ? { props: questionInputProps(node) } : {}),
        // 本地副本随节点一起送出：克隆/复制块生成新 id 时服务端据此保留本稿修改。
        ...(node.locallyModified && node.questionContent
          ? { content_locally_modified: true, content: node.questionContent }
          : {}),
      }
    case 'question_group':
      return {
        id: node.id,
        node_kind: 'module',
        node_type: 'question_group',
        stimulus_id: node.stimulusId,
      }
    case 'page_break':
      return { id: node.id, node_kind: 'block', node_type: 'page_break' }
    case 'answer_space': {
      const props = answerSpacePropsOf(node)
      return {
        id: node.id,
        parent_id: parentId,
        slot,
        node_kind: 'block',
        node_type: 'answer_space',
        props: { lines: props.lines, style: props.style },
        ...(parentId ? { source_question_node_id: node.sourceQuestionNodeId } : {}),
      }
    }
    case 'question_details': {
      const props = detailPropsOf(node)
      return { id: node.id, node_kind: 'module', node_type: 'question_details', props: { scope: props.scope, fields: { ...props.fields } } }
    }
    case 'answer_item': {
      const props = answerItemPropsOf(node)
      return { id: node.id, parent_id: parentId, slot, node_kind: 'reference', node_type: 'answer_item', source_question_node_id: node.sourceQuestionNodeId, props: { included: props.included, overrides: { ...props.overrides } } }
    }
  }
}

/** 序列化整棵 AST：先规范化，再 root 先、module 子后展平为 nodes 数组。 */
export function documentToReplaceRequest(
  doc: EditorDocument,
  expectedRevision: number,
  batchId?: string,
): CompositionNodesReplaceRequest {
  const normalized = normalizeDocument(doc)
  const nodes: CompositionNodeInput[] = []
  for (const root of normalized.nodes) {
    nodes.push(nodeToInput(root, null))
    if (root.nodeType === 'question_details' || root.nodeType === 'question_group') {
      for (const child of root.children) nodes.push(nodeToInput(child, root.id))
    }
  }
  const payload: CompositionNodesReplaceRequest = { expected_revision: expectedRevision, nodes }
  if (batchId) payload.batch_id = batchId
  return payload
}

// --------------------------------------------------------------------------- //
// root 层 / module 子层编辑操作（均返回新文档，不改入参）
// --------------------------------------------------------------------------- //

/** 在第 index 个 root 节点之后一次性插入多个节点（末尾统一 normalize 一次）。 */
export function insertRootNodesAfter(
  doc: EditorDocument,
  index: number,
  nodes: EditorNode[],
): EditorDocument {
  const next = doc.nodes.slice()
  const at = index < 0 ? 0 : Math.min(index + 1, next.length)
  next.splice(at, 0, ...nodes)
  return normalizeDocument({ nodes: next })
}

// --------------------------------------------------------------------------- //
// 克隆插入：从另一份稿件搬入一组 root 节点
// --------------------------------------------------------------------------- //

/**
 * 深拷贝一组 root 节点（含 module 子节点），重新生成全部节点 UUID，并重写节点内部的软指针
 * （sourceQuestionNodeId / anchorBeforeNodeId）以指向新 id，使合并进目标文档后 normalizeDocument
 * 仍可按 sourceQuestionNodeId 命中这些 answer_item，保留其 included/overrides 自定义。
 * 引用不在本次克隆集合内的软指针（理论上不应出现）会被置 null，避免悬空引用。
 */
export function cloneNodesForInsert(nodes: EditorNode[]): EditorNode[] {
  const idMap = new Map<string, string>()
  const collectIds = (list: EditorNode[]) => {
    for (const n of list) {
      idMap.set(n.id, generateNodeId())
      if (n.children.length) collectIds(n.children)
    }
  }
  collectIds(nodes)

  const remap = (id: string | null): string | null => (id == null ? null : idMap.get(id) ?? null)

  const cloneOne = (n: EditorNode): EditorNode => ({
    ...n,
    id: idMap.get(n.id)!,
    sourceQuestionNodeId: remap(n.sourceQuestionNodeId),
    anchorBeforeNodeId: remap(n.anchorBeforeNodeId),
    children: n.children.map(cloneOne),
  })

  return nodes.map(cloneOne)
}

/** 用 patch 更新某个（root 或 module 子）节点。 */
export function patchNode(
  doc: EditorDocument,
  id: string,
  patch: Partial<Pick<EditorNode, 'content' | 'props'>>,
): EditorDocument {
  const apply = (n: EditorNode): EditorNode => {
    if (n.id !== id) return n
    return {
      ...n,
      ...('content' in patch ? { content: patch.content ?? null } : {}),
      ...('props' in patch ? { props: patch.props ?? null } : {}),
    }
  }
  const visit = (node: EditorNode): EditorNode => {
    const updated = apply(node)
    return { ...updated, children: updated.children.map(visit) }
  }
  const nodes = doc.nodes.map(visit)
  return { nodes }
}

// --------------------------------------------------------------------------- //
// 脏检测 / 保存前校验 / 版本状态
// --------------------------------------------------------------------------- //

function snapNode(node: EditorNode): Record<string, unknown> {
  const base: Record<string, unknown> = { t: node.nodeType }
  switch (node.nodeType) {
    case 'rich_text':
      base.c = node.content
      break
    case 'heading':
      base.c = node.content
      base.p = { level: headingLevelOf(node) }
      break
    case 'question':
      // 忽略 questionRevision / questionContent（服务端钉住，同步/编辑时才变）；props 参与脏检测。
      base.q = node.questionId
      base.p = questionInputProps(node) ?? null
      if (node.locallyModified) base.lm = true
      break
    case 'question_group':
      base.st = node.stimulusId
      base.children = node.children.map(snapNode)
      break
    case 'question_details': {
      const props = detailPropsOf(node)
      base.p = { scope: props.scope, fields: props.fields }
      base.children = node.children.map(snapNode)
      break
    }
    case 'answer_item': {
      const props = answerItemPropsOf(node)
      base.src = node.sourceQuestionNodeId
      base.p = { included: props.included, overrides: props.overrides }
      break
    }
    case 'page_break':
      break
    case 'answer_space': {
      const props = answerSpacePropsOf(node)
      base.p = { lines: props.lines, style: props.style }
      break
    }
  }
  return base
}

/** 脏检测快照：先规范化，忽略节点 id / questionRevision / questionContent。 */
export function snapshotDocument(doc: EditorDocument): string {
  const normalized = normalizeDocument(doc)
  return JSON.stringify(normalized.nodes.map(snapNode))
}

/** 保存前的阻断性问题：空文本/空标题、缺题引用。返回人类可读描述列表。 */
export function collectDocumentIssues(doc: EditorDocument): string[] {
  const issues: string[] = []
  doc.nodes.forEach((node, i) => {
    const index = i + 1
    // 单文档模型（schema_version>=2）的空段落/空标题是合法的连续编辑形态，不阻断保存。
    const singleDoc = (node.schemaVersion ?? 1) >= 2
    if (node.nodeType === 'rich_text' && !singleDoc && isEmptyRichDoc(node.content)) {
      issues.push(translate('compositionEditor.issues.emptyText', { index }))
    } else if (node.nodeType === 'heading' && !singleDoc && isEmptyRichDoc(node.content)) {
      issues.push(translate('compositionEditor.issues.emptyHeading', { index }))
    } else if (node.nodeType === 'question' && node.questionId == null) {
      issues.push(translate('compositionEditor.issues.missingQuestion', { index }))
    } else if (node.nodeType === 'question_details') {
      node.children.forEach((child) => {
        if (child.nodeType === 'rich_text' && isEmptyRichDoc(child.content)) {
          issues.push(translate('compositionEditor.issues.emptyModuleText', { index }))
        } else if (child.nodeType === 'heading' && isEmptyRichDoc(child.content)) {
          issues.push(translate('compositionEditor.issues.emptyModuleHeading', { index }))
        }
      })
    }
  })
  return issues
}

/** 单个 question 节点相对实时题库的状态：stale（题库有更新）/ deleted（题库已删除）。 */
export function questionNodeStatus(
  node: EditorNode,
  status: QuestionRevisionStatus | null | undefined,
): { stale: boolean; deleted: boolean } {
  if (node.nodeType !== 'question' || node.questionId == null || !status) {
    return { stale: false, deleted: false }
  }
  if (!status.available) return { stale: false, deleted: true }
  const stale =
    node.questionRevision != null &&
    status.current_revision != null &&
    status.current_revision > node.questionRevision
  return { stale, deleted: false }
}

/**
 * 收集全部过期（stale）的根级 question 节点 UUID（“同步全部”用）；材料题内小题只能随材料题整体同步。
 * 本稿修改过的题不在其中：同步会覆盖本地修改，须逐题在对比框里决定。
 */
export function collectStaleQuestionNodeIds(
  doc: EditorDocument,
  statusMap: Map<number, QuestionRevisionStatus>,
): string[] {
  const ids: string[] = []
  for (const node of doc.nodes) {
    if (node.nodeType !== 'question' || node.questionId == null || node.locallyModified) continue
    if (questionNodeStatus(node, statusMap.get(node.questionId)).stale) ids.push(node.id)
  }
  return ids
}

/** 收集后端已判定 stale 的材料题 root UUID；材料正文、小题内容/归属/顺序变化均由状态契约区分。 */
export function collectStaleQuestionGroupNodeIds(
  statuses: ReadonlyArray<QuestionGroupRevisionStatus>,
): string[] {
  return statuses.filter((status) => status.stale).map((status) => status.node_id)
}

// --------------------------------------------------------------------------- //
// heading 富文本辅助（受限单行编辑 + 渲染字号）
// --------------------------------------------------------------------------- //

export type HeadingAlign = 'left' | 'center' | 'right' | 'justify'

export function headingTextToDoc(text: string, align: HeadingAlign = 'left'): RichDocNode {
  const paragraph: RichNode = { type: 'paragraph' }
  if (align !== 'left') paragraph.attrs = { textAlign: align }
  if (text) paragraph.content = [{ type: 'text', text }]
  return { type: 'doc', content: [paragraph] }
}

// 渲染态标题按层级的排版字号（H1–H4），供画布/快照只读渲染共用。
// 字号作用到内部 .prose 元素，特异性高于 prose-sm 的基准字号，否则会被压平。
const HEADING_CLASS: Record<number, string> = {
  1: '[&_.prose]:text-2xl [&_.prose]:font-bold',
  2: '[&_.prose]:text-xl [&_.prose]:font-semibold',
  3: '[&_.prose]:text-lg [&_.prose]:font-semibold',
  4: '[&_.prose]:text-base [&_.prose]:font-medium',
}

export function headingClassFor(level: number): string {
  return HEADING_CLASS[level] ?? HEADING_CLASS[2]!
}
