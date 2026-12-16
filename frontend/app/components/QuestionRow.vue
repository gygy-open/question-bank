<script setup lang="ts">
import { toast } from 'vue-sonner'
import { CheckCircle, Eye, FilePlus, FileText, GitFork, MoreHorizontal, Pencil, ShoppingBasket, Trash2, Workflow } from '@lucide/vue'
import type { Component } from 'vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuSeparator, ContextMenuTrigger } from '@/components/ui/context-menu'
import { Spinner } from '@/components/ui/spinner'
import QuestionSummary from '@/components/QuestionSummary.vue'
import { Kbd } from '@/components/ui/kbd'
import CompositionQuickAdd from '@/components/CompositionQuickAdd.vue'
import { basketItemFromQuestion, useQuestionBasket } from '@/composables/useQuestionBasket'
import type { Question } from '@/types'

// 单题列表行：左侧为题目内容与完整元信息行（含难度与审核状态文字），右侧仅保留单行操作区。
// 常规操作收纳在悬停 / 聚焦 / 选中时出现的「⋯」菜单与内容一致的右键菜单中。
// The root is ContextMenu (no element of its own): page listeners and ARIA go on the row itself.
defineOptions({ inheritAttrs: false })

const props = withDefaults(defineProps<{
  question: Question
  selected?: boolean
  focused?: boolean
  canEdit?: boolean
}>(), { selected: false, focused: false, canEdit: true })

const emit = defineEmits<{
  /** `range`: the checkbox was ⇧-clicked, extend from the last toggled question. */
  select: [value: boolean, range: boolean]
  edit: []
  delete: []
  update: [question: Question]
  'view-structure': [question: Question]
  decompose: [question: Question]
  'quick-look': []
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
  basket.toggle(basketItemFromQuestion(q))
  toast.success(wasIn ? t('basket.removed') : t('basket.added'))
}

const sourcePreviewQuery = computed(() => {
  const task = props.question.import_task
  return task?.has_source ? { task: String(task.id), name: task.original_filename } : null
})
const hasRelations = computed(() => !!(props.question.incoming_relation_count || props.question.outgoing_relation_count))

let shiftClick = false
const rememberShift = (e: MouseEvent) => { shiftClick = e.shiftKey }
const checked = computed({ get: () => props.selected, set: (v) => emit('select', !!v, shiftClick) })

// Opened from a menu: show the popover once the menu has closed, instead of letting the menu hand
// focus back to its trigger (which the popover would treat as "focus outside" and close).
const composeOpen = ref(false)
let composePending = false
const openCompose = () => { composePending = true }
const onMenuCloseFocus = (e: Event) => {
  if (!composePending) return
  composePending = false
  e.preventDefault()
  composeOpen.value = true
}

// One action list feeds both the ⋯ menu and the right-click menu.
interface RowAction { key: string; label: string; icon: Component; kbd?: string; destructive?: boolean; separatorBefore?: boolean; run: () => void }
const actions = computed<RowAction[]>(() => {
  const list: RowAction[] = []
  if (props.canEdit) list.push({ key: 'edit', label: t('common.edit'), icon: Pencil, kbd: '↩', run: () => emit('edit') })
  list.push({ key: 'look', label: t('questions.quickLook.open'), icon: Eye, kbd: 'Space', run: () => emit('quick-look') })
  list.push({ key: 'basket', label: inBasket.value ? t('basket.remove') : t('basket.add'), icon: ShoppingBasket, kbd: 'B', separatorBefore: true, run: toggleBasket })
  list.push({ key: 'compose', label: t('compositions.quickAdd.trigger'), icon: FilePlus, run: openCompose })
  if (props.canEdit) list.push({ key: 'derive', label: t('questionItem.createDerived'), icon: GitFork, separatorBefore: true, run: () => emit('decompose', props.question) })
  if (hasRelations.value) list.push({ key: 'relations', label: t('questionItem.viewDerived'), icon: Workflow, separatorBefore: !props.canEdit, run: () => emit('view-structure', props.question) })
  if (props.canEdit) list.push({ key: 'delete', label: t('common.delete'), icon: Trash2, kbd: '⌫', destructive: true, separatorBefore: true, run: () => emit('delete') })
  return list
})
</script>

<template>
  <ContextMenu>
    <ContextMenuTrigger as-child>
      <div
        class="group relative flex gap-3 px-4 py-4 outline-none transition-colors"
        :class="[
          selected ? 'bg-selection' : focused ? 'bg-muted' : 'hover:bg-muted/50',
        ]"
        :data-question-id="question.id"
        data-list-row
        tabindex="-1"
        v-bind="$attrs"
      >
        <!-- Focus bar as an inset pill, so the list's rounded corners never clip it. -->
        <span v-if="focused" class="pointer-events-none absolute inset-y-3 left-1 w-[3px] rounded-full bg-tint" aria-hidden="true" />
        <Checkbox v-model="checked" class="mt-1" :aria-label="t('questions.list.selectQuestion', { id: question.id })" @click.capture="rememberShift" />

        <QuestionSummary :item="question" clamp class="flex-1" />

        <!-- 行尾仅保留单行操作与强提醒状态（试题篮 / 待审核快捷通过 / 更多菜单），难度与审核状态已归入底部元信息行 -->
        <div class="flex shrink-0 items-center self-start gap-1">
          <ShoppingBasket v-if="inBasket" class="mx-1.5 size-4 text-tint" role="img" :aria-label="t('basket.inBasket')" />
          <Button
            v-if="canEdit && question.status === 'pending'"
            variant="ghost"
            size="sm"
            class="h-7 gap-1 rounded-full px-2.5 text-success hover:bg-success-soft hover:text-success-soft-foreground"
            :disabled="reviewing"
            @click="approve"
          >
            <Spinner v-if="reviewing" class="size-3.5" />
            <CheckCircle v-else class="size-3.5" />{{ t('questionItem.approveShort') }}
          </Button>
          <CompositionQuickAdd v-model:open="composeOpen" :question-id="question.id" :subject-id="question.subject_id ?? null">
            <DropdownMenu>
              <DropdownMenuTrigger as-child>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  class="text-muted-foreground transition-opacity data-[state=open]:opacity-100 group-focus-within:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100"
                  :class="selected || focused || composeOpen ? 'opacity-100' : 'opacity-0'"
                  :title="t('common.moreActions')"
                  :aria-label="t('common.moreActions')"
                >
                  <MoreHorizontal />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" class="w-56" @close-auto-focus="onMenuCloseFocus">
                <template v-for="action in actions" :key="action.key">
                  <DropdownMenuSeparator v-if="action.separatorBefore" />
                  <DropdownMenuItem :variant="action.destructive ? 'destructive' : 'default'" @click="action.run">
                    <component :is="action.icon" class="size-4" />{{ action.label }}
                    <Kbd v-if="action.kbd" class="ml-auto">{{ action.kbd }}</Kbd>
                  </DropdownMenuItem>
                </template>
                <template v-if="sourcePreviewQuery">
                  <DropdownMenuSeparator />
                  <DropdownMenuItem as-child>
                    <NuxtLink :to="{ path: '/preview', query: sourcePreviewQuery }" target="_blank">
                      <FileText class="size-4" />{{ t('questionItem.viewSource') }}
                    </NuxtLink>
                  </DropdownMenuItem>
                </template>
              </DropdownMenuContent>
            </DropdownMenu>
          </CompositionQuickAdd>
        </div>
      </div>
    </ContextMenuTrigger>
    <ContextMenuContent class="w-56" @close-auto-focus="onMenuCloseFocus">
      <template v-for="action in actions" :key="action.key">
        <ContextMenuSeparator v-if="action.separatorBefore" />
        <ContextMenuItem :variant="action.destructive ? 'destructive' : 'default'" @select="action.run">
          <component :is="action.icon" class="size-4" />{{ action.label }}
          <Kbd v-if="action.kbd" class="ml-auto">{{ action.kbd }}</Kbd>
        </ContextMenuItem>
      </template>
      <template v-if="sourcePreviewQuery">
        <ContextMenuSeparator />
        <ContextMenuItem as-child>
          <NuxtLink :to="{ path: '/preview', query: sourcePreviewQuery }" target="_blank">
            <FileText class="size-4" />{{ t('questionItem.viewSource') }}
          </NuxtLink>
        </ContextMenuItem>
      </template>
    </ContextMenuContent>
  </ContextMenu>
</template>
