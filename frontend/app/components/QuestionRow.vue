<script setup lang="ts">
import { toast } from 'vue-sonner'
import { CheckCircle, ChevronDown, FileText, GitFork, MoreHorizontal, Pencil, ShoppingBasket, Trash2, Workflow } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Spinner } from '@/components/ui/spinner'
import QuestionSummary from '@/components/QuestionSummary.vue'
import QuestionDetails from '@/components/QuestionDetails.vue'
import CompositionQuickAdd from '@/components/CompositionQuickAdd.vue'
import { useQuestionBasket } from '@/composables/useQuestionBasket'
import { richDocToPlainText } from '@/components/rich-editor/richDoc'
import type { Question } from '@/types'

// One row of the question library. Row actions appear on hover / focus / selection; the only
// always-visible marks are "in basket" and the pending-review approve button.
const props = withDefaults(defineProps<{
  question: Question
  selected?: boolean
  focused?: boolean
  canEdit?: boolean
}>(), { selected: false, focused: false, canEdit: true })

const emit = defineEmits<{
  select: [value: boolean]
  edit: []
  delete: []
  update: [question: Question]
  'view-structure': [question: Question]
  decompose: [question: Question]
}>()

const { t } = useI18n()
const { $api } = useNuxtApp()

const reviewing = ref(false)
const approve = async () => {
  reviewing.value = true
  try {
    // Only the intent is sent; the backend decides whether enough reviews were collected to publish.
    const data = await $api<Question>(`/questions/${props.question.id}/review`, {
      method: 'POST',
      body: { action: 'approve', comment: 'Approved via quick review' },
    })
    emit('update', data)
  } catch (e) {
    console.error('Review exception:', e)
  } finally {
    reviewing.value = false
  }
}

const basket = useQuestionBasket()
const inBasket = computed(() => basket.has(props.question.id))
const toggleBasket = () => {
  const q = props.question
  const wasIn = inBasket.value
  basket.toggle({
    id: q.id,
    subject_id: q.subject_id ?? 0,
    content_preview: richDocToPlainText(q.content).slice(0, 40),
    q_type: q.q_type,
    difficulty: q.difficulty,
  })
  toast.success(wasIn ? t('basket.removed') : t('basket.added'))
}

const sourcePreviewQuery = computed(() => {
  const task = props.question.import_task
  return task?.has_source ? { task: String(task.id), name: task.original_filename } : null
})
const hasRelations = computed(() => !!(props.question.incoming_relation_count || props.question.outgoing_relation_count))

const expanded = ref(false)
const checked = computed({ get: () => props.selected, set: (v) => emit('select', !!v) })
</script>

<template>
  <div
    class="group relative flex gap-3 px-3 py-3 transition-colors"
    :class="[
      selected ? 'bg-selection' : 'hover:bg-muted/50',
      focused && 'shadow-[inset_3px_0_0_var(--tint)]',
    ]"
    :data-question-id="question.id"
  >
    <Checkbox v-model="checked" class="mt-1" :aria-label="t('questions.list.selectQuestion', { id: question.id })" />

    <div class="min-w-0 flex-1">
      <QuestionSummary :item="question" clamp />
      <QuestionDetails v-if="expanded" :item="question" class="mt-3 border-t border-border-muted pt-3" />
    </div>

    <div class="flex shrink-0 items-start gap-0.5">
      <div
        class="flex items-start gap-0.5 transition-opacity has-[[data-state=open]]:opacity-100 group-focus-within:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100"
        :class="selected || focused ? 'opacity-100' : 'opacity-0'"
      >
        <Button v-if="canEdit" variant="ghost" size="icon-sm" :title="t('common.edit')" :aria-label="t('common.edit')" @click="emit('edit')">
          <Pencil />
        </Button>
        <Button
          v-if="!inBasket"
          variant="ghost"
          size="icon-sm"
          class="text-muted-foreground"
          :title="t('basket.add')"
          :aria-label="t('basket.add')"
          @click="toggleBasket"
        >
          <ShoppingBasket />
        </Button>
        <CompositionQuickAdd :question-id="question.id" :subject-id="question.subject_id ?? null" />
        <Button
          variant="ghost"
          size="icon-sm"
          class="text-muted-foreground"
          :title="expanded ? t('questionItem.collapse') : t('questionItem.expand')"
          :aria-label="expanded ? t('questionItem.collapse') : t('questionItem.expand')"
          :aria-expanded="expanded"
          @click="expanded = !expanded"
        >
          <ChevronDown class="transition-transform" :class="expanded && 'rotate-180'" />
        </Button>
        <DropdownMenu>
          <DropdownMenuTrigger as-child>
            <Button variant="ghost" size="icon-sm" :title="t('common.moreActions')" :aria-label="t('common.moreActions')">
              <MoreHorizontal />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem v-if="sourcePreviewQuery" as-child>
              <NuxtLink :to="{ path: '/preview', query: sourcePreviewQuery }" target="_blank">
                <FileText class="size-4" />{{ t('questionItem.viewSource') }}
              </NuxtLink>
            </DropdownMenuItem>
            <DropdownMenuItem v-if="canEdit" @click="emit('decompose', question)">
              <GitFork class="size-4" />{{ t('questionItem.createDerived') }}
            </DropdownMenuItem>
            <DropdownMenuItem v-if="hasRelations" @click="emit('view-structure', question)">
              <Workflow class="size-4" />{{ t('questionItem.viewDerived') }}
            </DropdownMenuItem>
            <template v-if="canEdit">
              <DropdownMenuSeparator />
              <DropdownMenuItem variant="destructive" @click="emit('delete')">
                <Trash2 class="size-4" />{{ t('common.delete') }}
              </DropdownMenuItem>
            </template>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <!-- Always visible: state the user needs to see without hovering. -->
      <Button
        v-if="inBasket"
        variant="ghost"
        size="icon-sm"
        class="text-tint"
        :title="t('basket.remove')"
        :aria-label="t('basket.remove')"
        @click="toggleBasket"
      >
        <ShoppingBasket />
      </Button>
      <Button
        v-if="canEdit && question.status === 'pending'"
        variant="ghost"
        size="icon-sm"
        class="text-success hover:bg-success-soft hover:text-success-soft-foreground"
        :disabled="reviewing"
        :title="t('questionItem.approve')"
        :aria-label="t('questionItem.approve')"
        @click="approve"
      >
        <Spinner v-if="reviewing" />
        <CheckCircle v-else />
      </Button>
    </div>
  </div>
</template>
