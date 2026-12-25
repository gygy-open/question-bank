<script setup lang="ts">
// 一排题目编号,点一下切换 对 / 错 / 半对。对错同时用符号和颜色区分,不只靠颜色。
import { questionLabel, toggleMark, type Mark, type Marks } from '@/lib/homework'

const props = defineProps<{
  items: Array<{ id: number; label?: string | null }>
  marks: Marks
  disabled?: boolean
}>()
const emit = defineEmits<{ change: [marks: Marks] }>()
const { t } = useI18n()

const STATE = { 1: 'right', 0.5: 'half', 0: 'wrong' } as const
const CLASSES = {
  none: 'border-border text-muted-foreground',
  right: 'border-transparent bg-muted',
  half: 'border-transparent bg-warning-soft font-medium text-warning-soft-foreground',
  wrong: 'border-transparent bg-destructive-soft font-medium text-destructive-soft-foreground',
} as const

function stateOf(mark: Mark | undefined): keyof typeof CLASSES {
  return mark == null ? 'none' : STATE[mark]
}
</script>

<template>
  <div class="flex flex-wrap gap-1.5">
    <button
      v-for="(item, index) in items"
      :key="item.id"
      type="button"
      class="flex h-8 min-w-9 items-center justify-center gap-0.5 rounded-lg border px-2 text-callout tabular-nums hover:brightness-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none"
      :class="CLASSES[stateOf(marks[item.id])]"
      :disabled="disabled"
      :aria-label="t(`homework.chip.${stateOf(marks[item.id])}`, { label: questionLabel(item, index) })"
      :title="t(`homework.chip.${stateOf(marks[item.id])}`, { label: questionLabel(item, index) })"
      @click="emit('change', toggleMark(props.marks, item.id))"
    >
      {{ questionLabel(item, index) }}<span v-if="stateOf(marks[item.id]) === 'wrong'" aria-hidden="true">✕</span><span v-else-if="stateOf(marks[item.id]) === 'half'" aria-hidden="true">½</span>
    </button>
  </div>
</template>
