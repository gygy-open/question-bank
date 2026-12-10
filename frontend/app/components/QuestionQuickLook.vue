<script setup lang="ts">
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { Kbd } from '@/components/ui/kbd'
import QuestionSummary from '@/components/QuestionSummary.vue'
import QuestionDetails from '@/components/QuestionDetails.vue'
import type { Question } from '@/types'

// Quick Look: a read-only preview of the focused question. Space toggles it, like Finder.
const props = defineProps<{ question: Question | null }>()
const open = defineModel<boolean>('open', { default: false })
// The page returns focus to the question being viewed (which may differ from the one that opened it).
const emit = defineEmits<{ step: [delta: 1 | -1] }>()

const { t } = useI18n()

const onKeydown = (e: KeyboardEvent) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return
  const onControl = (e.target as HTMLElement | null)?.closest?.('button, a, input, textarea, select, [role="checkbox"]')
  if (e.code === 'Space' && !onControl) {
    e.preventDefault()
    open.value = false
  } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    emit('step', e.key === 'ArrowDown' ? 1 : -1)
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent v-if="props.question" class="max-h-[85vh] gap-4 overflow-y-auto sm:max-w-2xl" @keydown="onKeydown" @close-auto-focus.prevent>
      <div class="flex items-center gap-2 pr-8 text-footnote text-muted-foreground">
        <DialogTitle class="font-id text-footnote font-normal">#{{ props.question.id }}</DialogTitle>
        <DialogDescription class="ml-auto flex items-center gap-1 text-footnote">
          <Kbd>Space</Kbd>{{ t('questions.quickLook.closeHint') }}
          <Kbd class="ml-2">↑</Kbd><Kbd>↓</Kbd>{{ t('questions.quickLook.stepHint') }}
        </DialogDescription>
      </div>
      <QuestionSummary :item="props.question" />
      <QuestionDetails :item="props.question" class="border-t border-border-muted pt-4" />
    </DialogContent>
  </Dialog>
</template>
