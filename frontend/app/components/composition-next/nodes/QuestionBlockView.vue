<script setup lang="ts">
// 题目块 NodeView：只读渲染冻结快照（题干/选项/答案字段），行内编辑题号/分值。
// 选项排版、字段显隐等属性在 Inspector（选中块时）；操作在 ⋯ / 右键菜单。
import { computed, inject, ref, nextTick } from 'vue'
import { NodeViewWrapper } from '@tiptap/vue-3'
import RichContent from '@/components/rich-editor/RichContent.vue'
import AnswerDisplay from '@/components/AnswerDisplay.vue'
import StatusGlyph from '@/components/StatusGlyph.vue'
import {
  Trash2, Maximize2, Minimize2, AlertTriangle, RefreshCw, Pencil, Undo2, ExternalLink, PenLine, SlidersHorizontal,
} from '@lucide/vue'
import {
  effectiveQuestionField, questionNodeStatus, questionNumberOf, questionOptionLayoutOf,
  questionPropsWithNumber, questionPropsWithScore,
  questionPropsWithSlot, questionScoreOf,
  resolveOptionColumns, slotNumbersOf, stemWithSlotNumbers,
} from '@/lib/compositionDocument'
import type { EditorNode } from '@/lib/compositionDocument'
import { ANSWER_FIELD_KEYS } from '@/types/composition'
import type { AnswerFieldKey, QuestionContentSnapshot, QuestionProps } from '@/types/composition'
import {
  BLOCK_SELECTION_KEY, DISPLAY_FIELDS_KEY, INSERT_PARAGRAPH_KEY, FALLBACK_BLOCK_SELECTION, FALLBACK_DISPLAY, FALLBACK_NUMBERING,
  FALLBACK_SCORING, FALLBACK_STATUS, FALLBACK_SYNC_DISABLED, NUMBERING_ENABLED_KEY, QUESTION_ACTION_KEY,
  QUESTION_STATUS_KEY, SCORING_ENABLED_KEY, SYNC_DISABLED_KEY, SYNC_QUESTIONS_KEY, claimBlockEvent, noopSync,
} from '../editorContext'
import BlockMenu, { type BlockAction } from './BlockMenu.vue'
import { insertParagraphActions } from './insertActions'

// 可选布尔 prop 缺省会被 Vue 转成 false；根块不传，需显式默认为 true。
const props = withDefaults(defineProps<{
  node: { attrs: Record<string, unknown> }
  updateAttributes: (attrs: Record<string, unknown>) => void
  deleteNode: () => void
  selected?: boolean
  deletable?: boolean
  syncable?: boolean
  /** 材料题内的小题：不是编辑器顶层块，不能在其上下插入段落。 */
  nested?: boolean
}>(), { deletable: true, syncable: true, nested: false })

const numberingEnabled = inject(NUMBERING_ENABLED_KEY, FALLBACK_NUMBERING)
const scoringEnabled = inject(SCORING_ENABLED_KEY, FALLBACK_SCORING)
const displayFields = inject(DISPLAY_FIELDS_KEY, FALLBACK_DISPLAY)
const questionStatusMap = inject(QUESTION_STATUS_KEY, FALLBACK_STATUS)
const syncQuestions = inject(SYNC_QUESTIONS_KEY, noopSync)
const syncDisabled = inject(SYNC_DISABLED_KEY, FALLBACK_SYNC_DISABLED)
const selection = inject(BLOCK_SELECTION_KEY, FALLBACK_BLOCK_SELECTION)
const insertParagraph = inject(INSERT_PARAGRAPH_KEY, null)

const uid = computed(() => props.node.attrs.uid as string)
const active = computed(() => Boolean(props.selected) || selection.id.value === uid.value)
function claimSelection(event: Event) {
  if (claimBlockEvent(event)) selection.select(uid.value)
}

const nodeStatus = computed(() => {
  const qid = props.node.attrs.questionId as number | null
  const st = qid != null ? questionStatusMap.value.get(qid) : null
  return questionNodeStatus(
    { nodeType: 'question', questionId: qid, questionRevision: props.node.attrs.questionRevision } as EditorNode,
    st,
  )
})
const isStale = computed(() => nodeStatus.value.stale)
const isDeleted = computed(() => nodeStatus.value.deleted)
const questionAction = inject(QUESTION_ACTION_KEY, null)
const locallyModified = computed(() => Boolean(props.node.attrs.locallyModified))
function syncThis() {
  if (syncDisabled.value) return
  // 本稿改过的题：同步会覆盖本地修改，交给页面打开对比框决定。
  if (locallyModified.value && questionAction) questionAction('resolve', uid.value)
  else syncQuestions([uid.value])
}
// 编辑前页面会先保存未落库修改，故不受 syncDisabled 限制。
function runAction(action: 'edit' | 'revert') {
  if (action === 'revert' && syncDisabled.value) return
  questionAction?.(action, uid.value)
}
const bankLink = computed(() => {
  const qid = props.node.attrs.questionId as number | null
  return qid != null ? { path: '/questions', query: { id: qid } } : null
})

const snapshot = computed<QuestionContentSnapshot | null>(() => (props.node.attrs.snapshot as QuestionContentSnapshot | null) ?? null)
const qProps = computed<QuestionProps | null>(() => (props.node.attrs.props as QuestionProps | null) ?? null)
// helper 只读 node.props，用轻量 shim 复用 compositionDocument 的 props 访问/合并逻辑。
const shim = computed(() => ({ props: qProps.value }) as unknown as EditorNode)

const { t } = useI18n()

function setProps(next: QuestionProps) {
  props.updateAttributes({ props: Object.keys(next).length ? next : null })
}

const questionNumber = computed<string>({
  get: () => questionNumberOf(shim.value),
  set: (v) => setProps(questionPropsWithNumber(shim.value, v)),
})
const questionScore = computed<number | null>({
  get: () => questionScoreOf(shim.value),
  set: (v) => setProps(questionPropsWithScore(shim.value, v)),
})

// 选项匹配：每个空位单独编号/赋分，不显示整题题号与分值。
const isMatching = computed(() => snapshot.value?.q_type === 'option_matching')
const slotIds = computed(() => {
  const answer = snapshot.value?.answer
  return answer?.kind === 'option_matching' ? answer.slots.map((slot) => slot.id) : []
})
const slotProps = computed(() => qProps.value?.slots ?? {})
const slotNumbers = computed(() => (numberingEnabled.value ? slotNumbersOf(slotProps.value) : {}))
const stemContent = computed(() =>
  isMatching.value ? stemWithSlotNumbers(snapshot.value?.content, slotNumbers.value) : snapshot.value?.content ?? null,
)
function setSlotNumber(slotId: string, value: string) {
  setProps(questionPropsWithSlot(shim.value, slotId, { number: value.trim() || null }))
}
function setSlotScore(slotId: string, raw: string) {
  const score = raw.trim() === '' ? null : Number(raw)
  if (score != null && Number.isNaN(score)) return
  setProps(questionPropsWithSlot(shim.value, slotId, { score }))
}

const optionColumns = computed(() => resolveOptionColumns(snapshot.value?.options, questionOptionLayoutOf(shim.value)))

const FIELD_LABEL_KEYS: Record<AnswerFieldKey, string> = {
  answer: 'compositionPanels.fields.answer',
  thinking: 'compositionPanels.fields.thinking',
  analysis: 'compositionPanels.fields.analysis',
  summary: 'compositionPanels.fields.summary',
}
const previewAll = ref(false)

function fieldVisible(key: AnswerFieldKey): boolean {
  if (previewAll.value) return true
  return effectiveQuestionField(shim.value, displayFields.value, key)
}

const router = useRouter()
const actions = computed<BlockAction[]>(() => {
  const list: BlockAction[] = []
  if (questionAction && snapshot.value) {
    list.push({ key: 'edit', label: t('compositionNodes.question.edit'), icon: Pencil, run: () => runAction('edit') })
  }
  if (questionAction && locallyModified.value && !isDeleted.value) {
    list.push({ key: 'revert', label: t('compositionNodes.question.revertLocal'), icon: Undo2, disabled: syncDisabled.value, run: () => runAction('revert') })
  }
  if (isStale.value && props.deletable && props.syncable) {
    list.push({ key: 'sync', label: t('compositionNodes.question.syncThis'), icon: RefreshCw, disabled: syncDisabled.value, run: syncThis })
  }
  if (snapshot.value) {
    list.push({
      key: 'preview',
      label: previewAll.value ? t('compositionNodes.question.exitPreviewAll') : t('compositionNodes.question.previewAll'),
      icon: previewAll.value ? Minimize2 : Maximize2,
      separatorBefore: list.length > 0,
      run: () => { previewAll.value = !previewAll.value },
    })
  }
  if (bankLink.value && !isDeleted.value) {
    const href = router.resolve(bankLink.value).href
    list.push({ key: 'bank', label: t('compositionNodes.question.openInBank'), icon: ExternalLink, run: () => window.open(href, '_blank') })
  }
  list.push({ key: 'properties', label: t('compositionNodes.showProperties'), icon: SlidersHorizontal, run: () => selection.showProperties(uid.value) })
  list.push(...insertParagraphActions(t, insertParagraph && !props.nested ? (before) => insertParagraph(uid.value, before) : null))
  if (props.deletable) {
    list.push({ key: 'delete', label: t('common.delete'), icon: Trash2, destructive: true, separatorBefore: true, run: () => props.deleteNode() })
  }
  return list
})

// 题号静息态显示为文本，点击才换成原生 input 并对焦（避开 shadcn Input 组件无法对外暴露 focus）。
const editingNumber = ref(false)
const numberInputRef = ref<HTMLInputElement | null>(null)
function startEditNumber() {
  editingNumber.value = true
  nextTick(() => numberInputRef.value?.focus())
}
function stopEditNumber() {
  editingNumber.value = false
}
const numberDisplay = computed(() => (questionNumber.value ? `${questionNumber.value}.` : '#'))

// 分值同样静息态显示为文本（始终用（）包裹），点击才切换为可编辑输入框。
const editingScore = ref(false)
const scoreInputRef = ref<HTMLInputElement | null>(null)
function startEditScore() {
  editingScore.value = true
  nextTick(() => scoreInputRef.value?.focus())
}
function stopEditScore() {
  editingScore.value = false
}
const scoreDisplay = computed(() => `（${questionScore.value != null ? `${questionScore.value}分` : t('compositionNodes.question.score')}）`)
</script>

<template>
  <NodeViewWrapper
    data-composition-block
    :data-block-id="uid"
    class="group relative -mx-3 my-2 rounded-lg border transition-colors"
    :class="active ? 'border-tint/40 bg-card' : 'border-transparent hover:border-border hover:bg-card/50'"
    contenteditable="false"
    @pointerdown="claimSelection"
    @focusin="claimSelection"
  >
    <BlockMenu :actions="actions" :active="active" class="px-3 py-3">
      <template #marks>
        <span v-if="isDeleted" class="mx-1 inline-flex" :title="t('compositionNodes.question.deleted')">
          <StatusGlyph kind="failed" :size="14" :label="t('compositionNodes.question.deleted')" />
        </span>
        <span v-else-if="isStale" class="mx-1 inline-flex" :title="t('compositionNodes.question.staleHint')">
          <StatusGlyph kind="attention" :size="14" :label="t('compositionNodes.question.stale')" />
        </span>
        <span
          v-if="locallyModified"
          class="mx-1 inline-flex text-info"
          role="img"
          :aria-label="t('compositionNodes.question.locallyModified')"
          :title="t('compositionNodes.question.locallyModifiedHint')"
        >
          <PenLine class="size-3.5" />
        </span>
      </template>
      <div class="pr-12">
        <div v-if="!snapshot" class="flex items-center gap-2 py-2 text-sm text-destructive">
          <AlertTriangle class="h-4 w-4" /> {{ t('compositionNodes.questionUnavailable', { id: node.attrs.questionId }) }}
        </div>
        <div v-else class="space-y-3">
          <div class="flex items-baseline gap-2 text-sm">
            <template v-if="numberingEnabled && !isMatching">
              <!-- 静息态显示纯文本；点击才切换为可编辑输入框，无需先选中整块即可编辑 -->
              <span class="inline-flex shrink-0 items-baseline">
                <input
                  v-if="editingNumber"
                  ref="numberInputRef"
                  :value="questionNumber"
                  placeholder="#"
                  class="h-6 w-10 rounded border border-input bg-background px-1 text-sm font-medium shadow-xs outline-none focus-visible:border-ring focus-visible:ring-ring focus-visible:ring-3"
                  @input="questionNumber = ($event.target as HTMLInputElement).value"
                  @blur="stopEditNumber"
                  @keydown.enter.prevent="stopEditNumber"
                  @keydown.escape.prevent="stopEditNumber"
                >
                <button
                  v-else
                  type="button"
                  class="appearance-none rounded bg-transparent px-1 align-baseline font-medium leading-5 hover:bg-accent"
                  :class="questionNumber ? '' : 'text-muted-foreground'"
                  @click="startEditNumber"
                >{{ numberDisplay }}</button>
              </span>
            </template>
            <div class="min-w-0 flex-1 space-y-2">
              <div class="flow-root">
                <template v-if="scoringEnabled && !isMatching">
                  <!-- 浮动的归并词需与题干段落同行高，否则两者的盒顶不在同一行高内会看起来错位 -->
                  <span class="float-left inline-flex items-baseline font-medium leading-5 text-muted-foreground">
                    <template v-if="editingScore">（<input
                      ref="scoreInputRef"
                      type="number" min="0" max="1000" step="0.5"
                      :value="questionScore ?? ''"
                      :placeholder="t('compositionNodes.question.score')"
                      class="no-spinner h-6 w-14 rounded border border-input bg-background text-center text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-ring focus-visible:ring-3"
                      @input="questionScore = ($event.target as HTMLInputElement).value === '' ? null : Number(($event.target as HTMLInputElement).value)"
                      @blur="stopEditScore"
                      @keydown.enter.prevent="stopEditScore"
                      @keydown.escape.prevent="stopEditScore"
                    >分）</template>
                    <button
                      v-else
                      type="button"
                      class="appearance-none rounded bg-transparent align-baseline leading-5 hover:bg-accent"
                      @click="startEditScore"
                    >{{ scoreDisplay }}</button>
                  </span>
                </template>
                <RichContent :content="stemContent" :empty-text="t('compositionNodes.emptyStem')" class="[&_p]:my-0 [&_p]:!leading-5" />
              </div>
              <ul
                v-if="snapshot.options?.length"
                class="grid gap-x-6 gap-y-1"
                :style="{ gridTemplateColumns: `repeat(${optionColumns}, minmax(0, 1fr))` }"
              >
                <li v-for="opt in snapshot.options" :key="opt.id" class="flex items-baseline gap-2 text-sm">
                  <span class="font-medium text-muted-foreground">{{ opt.label }}.</span>
                  <RichContent :content="opt.content" class="min-w-0 [&_p]:my-0" />
                </li>
              </ul>
              <div
                v-if="isMatching && slotIds.length && (numberingEnabled || scoringEnabled)"
                class="flex flex-wrap gap-x-4 gap-y-1.5 rounded-md border border-dashed px-2 py-1.5 text-xs text-muted-foreground"
              >
                <span v-for="(slotId, i) in slotIds" :key="slotId" class="inline-flex items-center gap-1">
                  {{ t('compositionNodes.question.slot', { index: i + 1 }) }}
                  <input
                    v-if="numberingEnabled"
                    :value="slotProps[slotId]?.number ?? ''"
                    :placeholder="t('compositionNodes.question.number')"
                    class="h-6 w-12 rounded border border-input bg-background px-1 text-center text-xs text-foreground outline-none focus-visible:border-ring"
                    @change="setSlotNumber(slotId, ($event.target as HTMLInputElement).value)"
                  >
                  <template v-if="scoringEnabled">
                    <input
                      type="number" min="0" max="1000" step="0.5"
                      :value="slotProps[slotId]?.score ?? ''"
                      :placeholder="t('compositionNodes.question.score')"
                      class="no-spinner h-6 w-12 rounded border border-input bg-background px-1 text-center text-xs text-foreground outline-none focus-visible:border-ring"
                      @change="setSlotScore(slotId, ($event.target as HTMLInputElement).value)"
                    >{{ t('compositionNodes.question.scoreUnit') }}
                  </template>
                </span>
              </div>
            </div>
          </div>
          <template v-for="key in ANSWER_FIELD_KEYS" :key="key">
            <div v-if="fieldVisible(key)" class="rounded-md bg-muted/50 px-3 py-2">
              <p class="mb-1 text-xs font-medium text-muted-foreground">{{ t(FIELD_LABEL_KEYS[key]) }}</p>
              <AnswerDisplay v-if="key === 'answer'" :answer="snapshot.answer" :options="snapshot.options" :slot-numbers="slotNumbers" />
              <RichContent v-else :content="snapshot[key]" class="[&_.prose]:my-0" :empty-text="t('compositionNodes.emptyField')" />
            </div>
          </template>
        </div>
      </div>
    </BlockMenu>
  </NodeViewWrapper>
</template>

<style scoped>
/* 去掉分值输入框右侧的数字进步器（上下箭头） */
.no-spinner::-webkit-outer-spin-button,
.no-spinner::-webkit-inner-spin-button {
  -webkit-appearance: none;
  margin: 0;
}
.no-spinner {
  appearance: textfield;
  -moz-appearance: textfield;
}
</style>

