<script setup lang="ts">
// Inspector「所选」：选中块的属性（题目的选项排版/字段显示，参考答案的范围/字段，材料题的概况）。
// 只发出新的 props，由页面交给画布写回对应节点。
import { computed } from 'vue'
import { Columns3, Eye, Files, ListChecks, SquareCheckBig } from '@lucide/vue'
import { Switch } from '@/components/ui/switch'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { questionTypeDisplayLabel } from '@/lib/answerFormat'
import {
  detailPropsOf, questionOptionLayoutOf, questionPropsWithOptionLayout, questionPropsWithShow, questionShowOverride,
} from '@/lib/compositionDocument'
import type { EditorNode } from '@/lib/compositionDocument'
import { ANSWER_FIELD_KEYS } from '@/types/composition'
import type { AnswerFieldKey, DetailScope, OptionLayout, QuestionProps } from '@/types/composition'

const props = defineProps<{
  node: EditorNode
  /** 文稿级字段显示，供“跟随文稿”显示当前实际效果。 */
  globalFields: Record<AnswerFieldKey, boolean>
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:props': [props: unknown]
}>()

const { t } = useI18n()

const FIELD_LABEL_KEYS: Record<AnswerFieldKey, string> = {
  answer: 'compositionPanels.fields.answer',
  thinking: 'compositionPanels.fields.thinking',
  analysis: 'compositionPanels.fields.analysis',
  summary: 'compositionPanels.fields.summary',
}

function emitQuestionProps(next: QuestionProps) {
  emit('update:props', Object.keys(next).length ? next : null)
}

// ---- 题目 ----
const snapshot = computed(() => props.node.questionContent)
const hasOptions = computed(() => Boolean(snapshot.value?.options?.length))
const optionLayout = computed<string>({
  get: () => String(questionOptionLayoutOf(props.node)),
  set: (value) => {
    const layout = (value === '1' || value === '2' || value === '4' ? Number(value) : 'auto') as OptionLayout
    emitQuestionProps(questionPropsWithOptionLayout(props.node, layout))
  },
})
const layoutItems = computed(() => [
  { value: 'auto', label: t('compositionNodes.question.layoutAuto') },
  ...[1, 2, 4].map(count => ({ value: String(count), label: t('compositionNodes.question.layoutPerRow', { count }) })),
])

function showModel(key: AnswerFieldKey): string {
  const value = questionShowOverride(props.node, key)
  return value == null ? 'inherit' : value ? 'show' : 'hide'
}
function setShow(key: AnswerFieldKey, value: unknown) {
  const next = value === 'inherit' ? null : value === 'show'
  emitQuestionProps(questionPropsWithShow(props.node, key, next))
}
function inheritLabel(key: AnswerFieldKey): string {
  return t('compositionPanels.selection.inherit', {
    state: props.globalFields[key] ? t('compositionNodes.question.show') : t('compositionNodes.question.hide'),
  })
}

// ---- 参考答案 ----
const detail = computed(() => detailPropsOf(props.node))
function setScope(value: unknown) {
  emit('update:props', { ...detail.value, scope: value as DetailScope, fields: { ...detail.value.fields } })
}
function setDetailField(key: AnswerFieldKey, value: boolean) {
  emit('update:props', { ...detail.value, fields: { ...detail.value.fields, [key]: value } })
}

// ---- 材料题 ----
const groupQuestionCount = computed(() => props.node.children.filter(child => child.nodeType === 'question').length)
</script>

<template>
  <div class="space-y-4">
    <template v-if="node.nodeType === 'question'">
      <div class="flex items-center gap-2">
        <SquareCheckBig class="size-4 text-muted-foreground" />
        <span class="text-callout font-medium">{{ snapshot ? questionTypeDisplayLabel(snapshot.q_type) : t('compositionNodes.question.fallbackType') }}</span>
        <span v-if="node.questionId != null" class="text-footnote text-muted-foreground">#{{ node.questionId }}</span>
      </div>

      <div v-if="hasOptions" class="space-y-2">
        <div class="flex items-center gap-2 text-callout font-medium">
          <Columns3 class="size-4 text-muted-foreground" />{{ t('compositionNodes.question.layoutLabel') }}
        </div>
        <Select v-model="optionLayout" :disabled="disabled">
          <SelectTrigger class="w-full" :aria-label="t('compositionNodes.question.layoutLabel')"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem v-for="item in layoutItems" :key="item.value" :value="item.value">{{ item.label }}</SelectItem>
          </SelectContent>
        </Select>
      </div>

      <div class="space-y-2">
        <div class="flex items-center gap-2 text-callout font-medium">
          <Eye class="size-4 text-muted-foreground" />{{ t('compositionNodes.question.fieldsTitle') }}
        </div>
        <div v-for="key in ANSWER_FIELD_KEYS" :key="key" class="flex items-center gap-2">
          <span class="w-20 shrink-0 text-callout">{{ t(FIELD_LABEL_KEYS[key]) }}</span>
          <Select :model-value="showModel(key)" :disabled="disabled" @update:model-value="setShow(key, $event)">
            <SelectTrigger class="h-8 min-w-0 flex-1" :aria-label="t(FIELD_LABEL_KEYS[key])"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="inherit">{{ inheritLabel(key) }}</SelectItem>
              <SelectItem value="show">{{ t('compositionNodes.question.show') }}</SelectItem>
              <SelectItem value="hide">{{ t('compositionNodes.question.hide') }}</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>
    </template>

    <template v-else-if="node.nodeType === 'question_details'">
      <div class="flex items-center gap-2">
        <ListChecks class="size-4 text-muted-foreground" />
        <span class="text-callout font-medium">{{ t('compositionNodes.module.title') }}</span>
      </div>
      <div class="space-y-2">
        <span class="text-callout font-medium">{{ t('compositionNodes.module.scope') }}</span>
        <Select :model-value="detail.scope" :disabled="disabled" @update:model-value="setScope">
          <SelectTrigger class="w-full" :aria-label="t('compositionNodes.module.scope')"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('compositionNodes.module.scopeAll') }}</SelectItem>
            <SelectItem value="before">{{ t('compositionNodes.module.scopeBefore') }}</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div class="space-y-2">
        <span class="text-callout font-medium">{{ t('compositionNodes.module.displayFields') }}</span>
        <label v-for="key in ANSWER_FIELD_KEYS" :key="key" class="flex items-center justify-between text-callout">
          {{ t(FIELD_LABEL_KEYS[key]) }}
          <Switch :model-value="detail.fields[key]" :disabled="disabled" @update:model-value="setDetailField(key, $event)" />
        </label>
      </div>
    </template>

    <template v-else-if="node.nodeType === 'question_group'">
      <div class="flex items-center gap-2">
        <Files class="size-4 text-muted-foreground" />
        <span class="text-callout font-medium">{{ t('compositionNodes.questionGroup', { id: node.stimulusId }) }}</span>
      </div>
      <p class="text-footnote text-muted-foreground">
        {{ t('compositionPanels.selection.groupSummary', { count: groupQuestionCount }) }}
      </p>
    </template>
  </div>
</template>
