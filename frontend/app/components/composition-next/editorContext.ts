// 单文档画布 → 题目 NodeView 的全局显示上下文（题号/赋分开关、全局字段显隐）。
// canvas 从页面 props 派生并 provide；NodeView inject（带缺省，脱离 canvas 时降级只读）。
import type { InjectionKey, Ref } from 'vue'
import { ref } from 'vue'
import type { AnswerFieldKey, QuestionRevisionStatus } from '@/types/composition'
import type { Question } from '@/types'
import { DEFAULT_ANSWER_SPACE_RULES } from '@/lib/answerSpaceRules'
import type { AnswerSpaceRules } from '@/lib/answerSpaceRules'

export const NUMBERING_ENABLED_KEY: InjectionKey<Ref<boolean>> = Symbol('composition-numbering')
export const SCORING_ENABLED_KEY: InjectionKey<Ref<boolean>> = Symbol('composition-scoring')
export const DISPLAY_FIELDS_KEY: InjectionKey<Ref<Record<AnswerFieldKey, boolean>>> =
  Symbol('composition-display-fields')

// 题目版本状态（question_id → 实时 revision/可用性），用于 stale/deleted 标记与「同步此题」。
export const QUESTION_STATUS_KEY: InjectionKey<Ref<Map<number, QuestionRevisionStatus>>> =
  Symbol('composition-question-status')
// 请求同步指定 question 节点 UUID（NodeView → canvas → 页面）。
export const SYNC_QUESTIONS_KEY: InjectionKey<(nodeIds: string[]) => void> =
  Symbol('composition-sync-questions')
// 题目节点操作（编辑题目 / 撤销本稿修改 / 处理与题库更新的冲突），NodeView → canvas → 页面。
// 缺省为 null：脱离可编辑画布时不显示这些菜单项。
export type QuestionNodeAction = 'edit' | 'revert' | 'resolve'
export const QUESTION_ACTION_KEY: InjectionKey<((action: QuestionNodeAction, nodeId: string) => void) | null> =
  Symbol('composition-question-action')
// 同步禁用（正在同步或执行题目操作）。
export const SYNC_DISABLED_KEY: InjectionKey<Ref<boolean>> = Symbol('composition-sync-disabled')

// 当前选中的块（题目/材料题内小题/参考答案/材料题，按节点 id），页面据此在 Inspector 显示其属性。
// showProperties：块菜单「显示属性」，选中并请页面展开 Inspector。
export interface BlockSelection {
  id: Readonly<Ref<string | null>>
  select: (id: string | null) => void
  showProperties: (id: string) => void
}
// 在顶层块的上方 / 下方插入空段落并落笔（块菜单项，对应选中块时的 ⇧↩ / ↩）。
export const INSERT_PARAGRAPH_KEY: InjectionKey<(blockId: string, before: boolean) => void> =
  Symbol('composition-insert-paragraph')
export const BLOCK_SELECTION_KEY: InjectionKey<BlockSelection> = Symbol('composition-block-selection')

// 有序根节点（含题目快照），供模块按 scope + 自身位置实时派生答案列表。
export const ROOT_NODES_KEY: InjectionKey<Ref<EditorNodeLike[]>> =
  Symbol('composition-root-nodes')

// 学科级作答区推导规则（自后端加载），供插入作答区时按题型/分值取默认值。
export const ANSWER_SPACE_RULES_KEY: InjectionKey<Ref<AnswerSpaceRules>> =
  Symbol('composition-answer-space-rules')

// 加载某题目材料下当前的活动小题（含 stimulus_position），供材料题节点补回/追加小题。
export const STIMULUS_QUESTIONS_KEY: InjectionKey<(stimulusId: number) => Promise<Question[]>> =
  Symbol('composition-stimulus-questions')

// 避免与 lib/compositionDocument 形成导入环：此处仅需最小结构。
export interface EditorNodeLike {
  id: string
  nodeType: string
  questionId: number | null
  questionRevision: number | null
  questionContent: unknown
  props: unknown
}

export function defaultDisplayFields(): Record<AnswerFieldKey, boolean> {
  return { answer: false, thinking: false, analysis: false, summary: false }
}

export const FALLBACK_NUMBERING = ref(false)
export const FALLBACK_SCORING = ref(false)
export const FALLBACK_DISPLAY = ref(defaultDisplayFields())
export const FALLBACK_STATUS = ref(new Map<number, QuestionRevisionStatus>())
export const FALLBACK_SYNC_DISABLED = ref(true)
export const noopSync = (_ids: string[]) => {}
export const FALLBACK_ROOT_NODES = ref([] as EditorNodeLike[])
export const FALLBACK_ANSWER_SPACE_RULES = ref(DEFAULT_ANSWER_SPACE_RULES)
export const FALLBACK_BLOCK_SELECTION: BlockSelection = {
  id: ref(null),
  select: () => {},
  showProperties: () => {},
}
// 同一次指针事件里，最内层块（材料题内小题）先认领选中，外层材料题不再覆盖。
const claimedEvents = new WeakSet<Event>()
export function claimBlockEvent(event: Event): boolean {
  if (claimedEvents.has(event)) return false
  claimedEvents.add(event)
  return true
}
export const noStimulusQuestions = async (_stimulusId: number): Promise<Question[]> => []
