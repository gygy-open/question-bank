<script setup lang="ts">
// 一道题的学生作答:常驻显示,确认成绩后也能回看。AI 识别错了可以更正,客观题保存后按标准答案重新判分。
import { computed, ref, watch } from 'vue'
import { PenLine } from '@lucide/vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Textarea } from '@/components/ui/textarea'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { answerInputKind, answerScoreMismatch, formatAnswer } from '@/lib/submissions'
import type { GradingItem } from '@/types/assessment'
import type { AnswerContent, StudentAnswer } from '@/types/submission'

const props = defineProps<{
  answer: StudentAnswer | null
  itemType: string
  /** 题目选项与标准答案;没有录分权限时取不到。 */
  reference?: GradingItem
  savedScore: string
  editable: boolean
  busy?: boolean
}>()
const emit = defineEmits<{ save: [answer: AnswerContent]; restore: [] }>()

const TRUE_MARK = '√'
const FALSE_MARK = '×'
const FALLBACK_LABELS = ['A', 'B', 'C', 'D']

const { t } = useI18n()
const open = ref(false)
const single = ref('')
const multiple = ref<string[]>([])
const parts = ref<string[]>([])
const text = ref('')

const kind = computed(() => answerInputKind(props.itemType))
const display = computed(() => (props.answer ? formatAnswer(props.answer) : null))
const original = computed(() => {
  const value = props.answer?.source === 'teacher' ? props.answer.original : null
  return value ? formatAnswer(value) ?? t('studentAnswer.blank') : null
})
const mismatch = computed(() => (props.answer ? answerScoreMismatch(props.answer, props.savedScore) : null))
const labels = computed(() => {
  const options = props.reference?.options ?? []
  return options.length ? options.map((o) => o.label) : FALLBACK_LABELS
})
const partCount = computed(() => {
  const spec = props.reference?.answer
  if (spec?.kind === 'fill_in_the_blank') return spec.blanks.length || 1
  if (spec?.kind === 'option_matching') return spec.slots.length || 1
  return Math.max(props.answer?.parts.length ?? 0, 1)
})
const canSave = computed(() => {
  if (kind.value === 'single' || kind.value === 'truth') return single.value !== ''
  if (kind.value === 'multiple') return multiple.value.length > 0
  if (kind.value === 'parts') return parts.value.some((p) => p.trim() !== '')
  return text.value.trim() !== ''
})

watch(open, (value) => {
  if (!value) return
  const current = props.answer?.state === 'answered' ? props.answer : null
  const first = current?.choices[0] ?? ''
  // AI 识别出的对错写法各异,只有 √ × 能直接对应到按钮,其余由老师重新点选。
  single.value = kind.value === 'truth' && ![TRUE_MARK, FALSE_MARK].includes(first) ? '' : first
  multiple.value = [...(current?.choices ?? [])]
  parts.value = Array.from({ length: partCount.value }, (_, i) => current?.parts[i] ?? '')
  text.value = current?.text ?? ''
})

function save() {
  const empty: AnswerContent = { state: 'answered', choices: [], parts: [], text: '' }
  if (kind.value === 'single' || kind.value === 'truth') emit('save', { ...empty, choices: [single.value] })
  else if (kind.value === 'multiple') emit('save', { ...empty, choices: labels.value.filter((l) => multiple.value.includes(l)) })
  else if (kind.value === 'parts') emit('save', { ...empty, parts: parts.value.map((p) => p.trim()) })
  else emit('save', { ...empty, text: text.value.trim() })
  open.value = false
}

function markBlank() {
  emit('save', { state: 'blank', choices: [], parts: [], text: '' })
  open.value = false
}

function restore() {
  emit('restore')
  open.value = false
}
</script>

<template>
  <div class="flex items-start gap-2 text-footnote">
    <span class="shrink-0 pt-0.5 text-muted-foreground">{{ t('studentAnswer.label') }}</span>
    <div class="min-w-0 flex-1 space-y-0.5 pt-0.5">
      <p class="line-clamp-3 break-words" :title="display ?? undefined">
        <span v-if="!answer" class="text-muted-foreground">{{ t('studentAnswer.none') }}</span>
        <span v-else-if="display == null" class="text-muted-foreground">{{ t('studentAnswer.blank') }}</span>
        <span v-else class="font-medium">{{ display }}</span>
        <span v-if="answer" class="ml-1.5 text-caption text-muted-foreground">
          {{ t(answer.source === 'teacher' ? 'studentAnswer.corrected' : 'studentAnswer.recognized') }}
        </span>
      </p>
      <p v-if="original" class="text-caption text-muted-foreground">{{ t('studentAnswer.original', { answer: original }) }}</p>
      <p v-if="mismatch != null" class="flex items-start gap-1 text-warning-soft-foreground">
        <StatusGlyph kind="attention" :size="14" class="mt-0.5" />{{ t('studentAnswer.mismatch', { score: mismatch }) }}
      </p>
    </div>
    <Popover v-if="editable" v-model:open="open">
      <PopoverTrigger as-child>
        <Button variant="ghost" size="icon-sm" tabindex="-1" :disabled="busy" :aria-label="t('studentAnswer.edit')" :title="t('studentAnswer.edit')">
          <PenLine class="size-3.5" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" class="w-72 space-y-3">
        <p class="text-callout font-medium">{{ t('studentAnswer.edit') }}</p>
        <ToggleGroup
          v-if="kind === 'single'"
          v-model="single"
          type="single"
          variant="outline"
          size="sm"
          class="flex-wrap"
          :aria-label="t('studentAnswer.edit')"
        >
          <ToggleGroupItem v-for="label in labels" :key="label" :value="label" class="min-w-9">{{ label }}</ToggleGroupItem>
        </ToggleGroup>
        <ToggleGroup
          v-else-if="kind === 'multiple'"
          v-model="multiple"
          type="multiple"
          variant="outline"
          size="sm"
          class="flex-wrap"
          :aria-label="t('studentAnswer.edit')"
        >
          <ToggleGroupItem v-for="label in labels" :key="label" :value="label" class="min-w-9">{{ label }}</ToggleGroupItem>
        </ToggleGroup>
        <ToggleGroup v-else-if="kind === 'truth'" v-model="single" type="single" variant="outline" size="sm" :aria-label="t('studentAnswer.edit')">
          <ToggleGroupItem :value="TRUE_MARK" class="px-3">{{ t('studentAnswer.true') }}</ToggleGroupItem>
          <ToggleGroupItem :value="FALSE_MARK" class="px-3">{{ t('studentAnswer.false') }}</ToggleGroupItem>
        </ToggleGroup>
        <div v-else-if="kind === 'parts'" class="space-y-1.5">
          <Input
            v-for="(_, index) in parts"
            :key="index"
            v-model="parts[index]"
            class="h-8"
            :aria-label="t('studentAnswer.part', { index: index + 1 })"
            :placeholder="t('studentAnswer.part', { index: index + 1 })"
          />
        </div>
        <Textarea v-else v-model="text" rows="3" :aria-label="t('studentAnswer.edit')" :placeholder="t('studentAnswer.textPlaceholder')" />
        <p v-if="kind !== 'text'" class="text-footnote text-muted-foreground">{{ t('studentAnswer.rescoreHint') }}</p>
        <div class="flex flex-wrap items-center gap-2">
          <Button v-if="answer?.source === 'teacher'" variant="ghost" size="sm" @click="restore">
            {{ t(answer.original ? 'studentAnswer.restore' : 'studentAnswer.clear') }}
          </Button>
          <Button variant="ghost" size="sm" @click="markBlank">{{ t('studentAnswer.markBlank') }}</Button>
          <span class="flex-1" />
          <Button size="sm" :disabled="!canSave" @click="save">{{ t('studentAnswer.save') }}</Button>
        </div>
      </PopoverContent>
    </Popover>
  </div>
</template>
