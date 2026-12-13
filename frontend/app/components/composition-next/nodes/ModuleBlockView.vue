<script setup lang="ts">
// question_details 模块 NodeView（A-slim）：只读「答案联动展示块」。
// props(scope/fields) 在 Inspector 编辑（选中块时）；答案按 scope + 自身文档位置从有序根节点实时派生，无可编辑内容。
import { computed, inject } from 'vue'
import { NodeViewWrapper } from '@tiptap/vue-3'
import RichContent from '@/components/rich-editor/RichContent.vue'
import AnswerDisplay from '@/components/AnswerDisplay.vue'
import { AlertTriangle, SlidersHorizontal, Trash2 } from '@lucide/vue'
import { detailPropsOf, questionNumberOf, questionSlotsOf, slotNumbersOf } from '@/lib/compositionDocument'
import type { EditorNode } from '@/lib/compositionDocument'
import { ANSWER_FIELD_KEYS } from '@/types/composition'
import type { AnswerFieldKey } from '@/types/composition'
import {
  BLOCK_SELECTION_KEY, FALLBACK_BLOCK_SELECTION, INSERT_PARAGRAPH_KEY, FALLBACK_NUMBERING, FALLBACK_ROOT_NODES, NUMBERING_ENABLED_KEY,
  ROOT_NODES_KEY, claimBlockEvent,
} from '../editorContext'
import BlockMenu, { type BlockAction } from './BlockMenu.vue'
import { insertParagraphActions } from './insertActions'

const props = defineProps<{
  node: { attrs: Record<string, unknown> }
  updateAttributes: (attrs: Record<string, unknown>) => void
  deleteNode: () => void
  selected?: boolean
}>()

const numberingEnabled = inject(NUMBERING_ENABLED_KEY, FALLBACK_NUMBERING)
const rootNodes = inject(ROOT_NODES_KEY, FALLBACK_ROOT_NODES)

const { t } = useI18n()

// 【答案】等标签是与导出一致的稿件内容，保留中文（不随界面语言变化）。
const FIELD_LABELS: Record<AnswerFieldKey, string> = { answer: '答案', thinking: '思路', analysis: '解析', summary: '小结' }

const detail = computed(() => detailPropsOf({ props: props.node.attrs.props } as EditorNode))

const selection = inject(BLOCK_SELECTION_KEY, FALLBACK_BLOCK_SELECTION)
const insertParagraph = inject(INSERT_PARAGRAPH_KEY, null)
const uid = computed(() => props.node.attrs.uid as string)
const active = computed(() => Boolean(props.selected) || selection.id.value === uid.value)
function claimSelection(event: Event) {
  if (claimBlockEvent(event)) selection.select(uid.value)
}
const actions = computed<BlockAction[]>(() => [
  { key: 'properties', label: t('compositionNodes.showProperties'), icon: SlidersHorizontal, run: () => selection.showProperties(uid.value) },
  ...insertParagraphActions(t, insertParagraph ? (before) => insertParagraph(uid.value, before) : null),
  { key: 'delete', label: t('compositionNodes.module.delete'), icon: Trash2, destructive: true, separatorBefore: true, run: () => props.deleteNode() },
])

// 作用域内题目（保序）：all=全篇；before=模块之前。
const scopedQuestions = computed<EditorNode[]>(() => {
  const nodes = rootNodes.value as unknown as EditorNode[]
  const uid = props.node.attrs.uid as string | undefined
  const idx = uid ? nodes.findIndex((n) => n.id === uid) : -1
  const before = detail.value.scope === 'before'
  return nodes.filter((n, i) => n.nodeType === 'question' && (!before || (idx >= 0 && i < idx)))
})
const anyFieldOn = computed(() => ANSWER_FIELD_KEYS.some((k) => detail.value.fields[k]))
// 可见字段与题目无关（全模块共享 detail.fields），预先算好便于判断首个字段行需拼上题号。
const visibleFieldKeys = computed(() => ANSWER_FIELD_KEYS.filter((k) => detail.value.fields[k]))
</script>

<template>
  <NodeViewWrapper
    data-composition-block
    :data-block-id="uid"
    class="composition-module group relative my-2 rounded-lg border transition-colors"
    :class="active ? 'border-tint/40 bg-tint/5' : 'border-transparent hover:border-tint/30 hover:bg-tint/5'"
    contenteditable="false"
    :aria-label="t('compositionNodes.module.title')"
    @pointerdown="claimSelection"
    @focusin="claimSelection"
  >
    <BlockMenu :actions="actions" :active="active" class="px-3 py-3">
    <div class="space-y-3 pr-12">
      <p v-if="!scopedQuestions.length" class="rounded-md border border-dashed py-6 text-center text-xs text-muted-foreground">
        {{ t('compositionNodes.module.emptyScope') }}
      </p>
      <p v-else-if="!anyFieldOn" class="text-center text-xs text-muted-foreground">{{ t('compositionNodes.module.noFields') }}</p>
      <!-- 与真实导出（docx/latex）一致的排版：题号列固定宽度（2 栏网格），各字段行的内容起点严格对齐；
      【标签】与内容同色，不用灰色区分 -->
      <div v-for="q in scopedQuestions" :key="q.id" class="space-y-0.5 text-sm">
        <div v-if="!q.questionContent" class="flex items-center gap-2 text-xs text-destructive">
          <AlertTriangle class="h-3.5 w-3.5" /> {{ t('compositionNodes.questionUnavailable', { id: q.questionId }) }}
        </div>
        <template v-else>
          <div
            v-for="(key, idx) in visibleFieldKeys" :key="key"
            class="grid grid-cols-[1.75rem_1fr] leading-relaxed"
          >
            <span class="font-medium">{{ idx === 0 && numberingEnabled && questionNumberOf(q) ? `${questionNumberOf(q)}.` : '' }}</span>
            <div>
              <span class="font-medium">【{{ FIELD_LABELS[key] }}】</span>
              <AnswerDisplay v-if="key === 'answer'" :answer="q.questionContent.answer" :options="q.questionContent.options" :slot-numbers="numberingEnabled ? slotNumbersOf(questionSlotsOf(q)) : undefined" class="inline" />
              <RichContent v-else :content="q.questionContent[key]" class="inline [&_p]:my-0 [&_p]:inline" :empty-text="t('compositionNodes.emptyField')" />
            </div>
          </div>
        </template>
      </div>
    </div>
    </BlockMenu>
  </NodeViewWrapper>
</template>
