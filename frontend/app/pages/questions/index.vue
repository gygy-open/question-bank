<script setup lang="ts">
import { undoToast } from '@/lib/undoToast'
import { Spinner } from '@/components/ui/spinner'
import { ref, reactive, computed, watch, nextTick, onActivated, onBeforeUnmount, onDeactivated } from 'vue'
import { useEventListener, watchDebounced } from '@vueuse/core'
import { isListKeyTarget, matchListKey } from '@/lib/shortcuts'
import { altModKey, isMacPlatform } from '@/lib/platform'
import type { Question, KnowledgePoint, TagCategory, Subject, QuestionPage, TagPage, User } from '~/types'
import { useAPI } from '~/composables/useAPI'
import KnowledgePointTreeSelector from '~/components/KnowledgePointTreeSelector.vue'
import QuestionRow from '~/components/QuestionRow.vue'
import QuestionQuickLook from '~/components/QuestionQuickLook.vue'
import QuestionStructureSheet from '~/components/QuestionStructureSheet.vue'
import PageHeader from '~/components/PageHeader.vue'
import CompositionTargetPicker from '~/components/CompositionTargetPicker.vue'
import QuestionBasketButton from '~/components/QuestionBasketButton.vue'
import QuestionBasketPanel from '~/components/QuestionBasketPanel.vue'
import TagFilter from '~/components/TagFilter.vue'
import { basketItemFromQuestion, useQuestionBasket } from '~/composables/useQuestionBasket'
import { Plus, Trash2, ShoppingBasket, FileText, Edit, SlidersHorizontal, ChevronLeft, ChevronRight, ChevronDown, Layers3, SearchX, SquareCheckBig, Upload, RefreshCw } from '@lucide/vue'
import { Skeleton } from '@/components/ui/skeleton'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import FilterBar from '~/components/FilterBar.vue'
import OnboardingHintBanner from '~/components/OnboardingHintBanner.vue'
import FilterPill from '~/components/FilterPill.vue'
import SearchField from '~/components/SearchField.vue'
import SelectionBar from '~/components/SelectionBar.vue'
import Inspector from '~/components/Inspector.vue'
import QuestionInspector from '~/components/QuestionInspector.vue'
import {
  DEFAULT_QUESTION_PAGE_SIZE, QUESTION_QUERY_KEYS, emptyQuestionFilters, hasQuestionQuery, popoverFilterCount, questionApiParams,
  questionFilterChips, queryToQuestionState, questionStateToQuery, removeQuestionFilter, type QuestionFilters,
} from '@/lib/questionFilters'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { ButtonGroup, ButtonGroupSeparator } from '@/components/ui/button-group'
import { Label } from '@/components/ui/label'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from '@/components/ui/popover'
import {
  Pagination,
  PaginationEllipsis,
  PaginationContent,
  PaginationItem,
  PaginationNext,
  PaginationPrevious,
} from '@/components/ui/pagination'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import ClearableInput from '@/components/ClearableInput.vue'
import ClearableSelect from '@/components/ClearableSelect.vue'
import { toast } from 'vue-sonner'


const { t } = useI18n()
const { $api } = useNuxtApp()
const route = useRoute()
const router = useRouter()

// --- State ---
const page = ref(1)
const pageSize = ref(DEFAULT_QUESTION_PAGE_SIZE)

// --- Selection & Batch Actions ---
const selectedIds = ref<Set<number>>(new Set())

// --- Add to composition (direct path, bypasses the basket) ---
const compositionPickerOpen = ref(false)
const compositionPickerQuestionIds = ref<number[]>([])

// --- Question basket (staging path) ---
const questionBasket = useQuestionBasket()
useAiScene().useSceneWhileMounted('question_library')
const basketPanelOpen = ref(false)

// --- Filters (synced to the URL so refresh/share/back restore the list) ---
const filters = reactive<QuestionFilters>(emptyQuestionFilters())
// Applying URL state sets filters and page together; don't let the filter watcher reset the page.
let applyingQuery = false
const applyQueryState = () => {
  applyingQuery = true
  const state = queryToQuestionState(route.query)
  Object.assign(filters, state.filters)
  page.value = state.page
  pageSize.value = state.size
  nextTick(() => { applyingQuery = false })
}
if (hasQuestionQuery(route.query)) applyQueryState()

// Pages are kept alive: a URL carrying list state (e.g. from an import) wins on re-entry,
// while a bare /questions keeps the user's current filters and writes them back to the URL.
const isPageActive = ref(true)
const syncQuery = () => {
  if (!isPageActive.value) return
  const rest = Object.fromEntries(
    Object.entries(router.currentRoute.value.query).filter(([k]) => !(QUESTION_QUERY_KEYS as readonly string[]).includes(k)),
  )
  router.replace({ query: { ...rest, ...questionStateToQuery(filters, page.value, pageSize.value) } })
}
onActivated(() => {
  isPageActive.value = true
  if (hasQuestionQuery(route.query)) applyQueryState()
})
// Write state back once navigation has finished (a replace issued mid-navigation is dropped).
const stopPageFinish = useNuxtApp().hook('page:finish', () => {
  const current = router.currentRoute.value
  if (isPageActive.value && current.path === '/questions' && !hasQuestionQuery(current.query)) syncQuery()
})
onBeforeUnmount(stopPageFinish)
onDeactivated(() => { isPageActive.value = false })
watch(() => questionStateToQuery(filters, page.value, pageSize.value), syncQuery, { deep: true })
watch(
  () => JSON.stringify(filters),
  () => { if (!applyingQuery) page.value = 1 },
)

// Search is debounced so typing doesn't fire a request per keystroke.
const keywordInput = ref(filters.keyword ?? '')
watchDebounced(keywordInput, (v) => { filters.keyword = v.trim() || undefined }, { debounce: 300 })
watch(() => filters.keyword, (v) => { if ((v ?? '') !== keywordInput.value.trim()) keywordInput.value = v ?? '' })

// --- Data Fetching ---
const { data: subjects, refresh: refreshSubjects } = await useAPI<Subject[]>('/subjects')

// Subject is now driven by the global subject context (sidebar selector).
const { currentSubjectId, setSubject } = useSubjectContext()
useBankDeepLink()
const { can } = usePermissions()
const canEditCurrentSubject = computed(() => can(Capability.EDIT_QUESTION, currentSubjectId.value))
const selectedSubjectId = computed<string>({
  get: () => (currentSubjectId.value != null ? String(currentSubjectId.value) : '0'),
  set: (val) => {
    if (val && val !== '0') setSubject(Number(val)).catch(() => {})
  },
})

// Switching subject keeps subject-independent filters; knowledge points and tags belong to a subject.
watch(selectedSubjectId, (_next, previous) => {
  if (previous === undefined) return
  page.value = 1
  if (filters.knowledge_point_ids.length || filters.tag_ids.length) {
    filters.knowledge_point_ids = []
    filters.tag_ids = []
    toast.info(t('questions.list.subjectFiltersCleared'))
  }
})

const queryParams = computed(() => questionApiParams(filters, currentSubjectId.value, page.value, pageSize.value))

const { data: questionPage, refresh: refreshQuestions, status: questionsStatus } = await useAPI<QuestionPage>('/questions', {
  query: queryParams
})

const questions = computed(() => questionPage.value?.items || [])
const total = computed(() => questionPage.value?.total || 0)

// The list can change from anywhere (editor, imports, AI, other users): re-run the same query on return.
const { revalidating: questionsRevalidating, revalidate: revalidateQuestions } = useRevalidate(refreshQuestions, questionsStatus)
// Show the skeleton only when the query changed, not while silently re-checking the rows on screen.
const questionsLoading = computed(() => questionsStatus.value === 'pending' && !questionsRevalidating.value)
// Rows removed elsewhere can leave the current page past the end: move to the last existing page.
watch(questionPage, (data) => {
  if (!data) return
  const lastPage = Math.max(1, Math.ceil(data.total / pageSize.value))
  if (page.value > lastPage) page.value = lastPage
}, { immediate: true })

// --- Selection Logic ---
const isAllPageSelected = computed(() => {
  if (questions.value.length === 0) return false
  return questions.value.every(q => selectedIds.value.has(q.id))
})

const toggleAllPage = (checked: boolean | 'indeterminate') => {
  if (checked) {
    questions.value.forEach(q => selectedIds.value.add(q.id))
  } else {
    questions.value.forEach(q => selectedIds.value.delete(q.id))
  }
}

const invertSelection = () => {
  questions.value.forEach(q => {
    if (selectedIds.value.has(q.id)) {
      selectedIds.value.delete(q.id)
    } else {
      selectedIds.value.add(q.id)
    }
  })
}

// Shift extends from the last plainly toggled question (the anchor), like Finder.
let selectionAnchor: number | null = null
const handleSelect = (id: number, selected: boolean, range = false) => {
  const list = questions.value
  const from = range && selectionAnchor != null ? list.findIndex(q => q.id === selectionAnchor) : -1
  const to = list.findIndex(q => q.id === id)
  if (from >= 0 && to >= 0) {
    for (const q of list.slice(Math.min(from, to), Math.max(from, to) + 1)) {
      if (selected) selectedIds.value.add(q.id)
      else selectedIds.value.delete(q.id)
    }
    return
  }
  if (selected) selectedIds.value.add(id)
  else selectedIds.value.delete(id)
  selectionAnchor = id
}

const batchAddToBasket = () => {
  const ids = Array.from(selectedIds.value)
  if (ids.length === 0) return
  const selectedQuestions = questions.value.filter(q => selectedIds.value.has(q.id))
  questionBasket.addMany(selectedQuestions.map(basketItemFromQuestion))
  toast.success(t('basket.addedMany', { count: ids.length }))
  selectedIds.value.clear()
}

const batchAddDirectlyToComposition = () => {
  const ids = Array.from(selectedIds.value)
  if (ids.length === 0) return
  compositionPickerQuestionIds.value = ids
  compositionPickerOpen.value = true
}

const onCompositionPickerAdded = () => {
  selectedIds.value.clear()
}

// Deleting is soft and reversible, so act immediately and offer Undo instead of confirming first.
const deleteQuestions = async (ids: number[]) => {
  if (ids.length === 0) return
  try {
    const res = await $api<{ deleted_count: number }>('/questions/batch-delete', { method: 'POST', body: { ids } })
    ids.forEach(id => selectedIds.value.delete(id))
    await refreshQuestions()
    undoToast(
      t('questions.list.batchDeleted', { count: res.deleted_count }),
      () => $api<unknown>('/questions/batch-restore', { method: 'POST', body: { ids } }),
      refreshQuestions,
    )
  } catch (error) {
    console.error(error)
    toast.error(t('questions.list.batchDeleteFailed'))
  }
}
const batchDelete = () => deleteQuestions(Array.from(selectedIds.value))

// --- Batch Update Source ---
const isSourceDialogOpen = ref(false)
const newSourceValue = ref('')

const openBatchUpdateSourceDialog = () => {
  if (selectedIds.value.size === 0) return
  newSourceValue.value = ''
  isSourceDialogOpen.value = true
}

const batchUpdateSource = async () => {
  const ids = Array.from(selectedIds.value)
  if (ids.length === 0) return
  
  try {
    const res = await $api<{ updated_count: number }>('/questions/batch-update', {
      method: 'POST',
      body: { 
        ids,
        source: newSourceValue.value
      }
    })
    
    toast.success(t('questions.list.sourceUpdated', { count: res.updated_count }))
    isSourceDialogOpen.value = false
    selectedIds.value.clear()
    refreshQuestions()
  } catch (error) {
    console.error(error)
    toast.error(t('questions.list.sourceUpdateFailed'))
  }
}

// Clear selection when page changes
watch([page, pageSize], () => {
  selectedIds.value.clear()
})

// Auto-select subject tab if viewing a task and no subject selected
const { data: knowledgePoints, refresh: refreshKnowledgePoints } = await useAPI<KnowledgePoint[]>('/knowledge-points', {
  query: { limit: -1 }
})
const { data: tagsPage, refresh: refreshTags } = await useAPI<TagPage>('/tags', {
  query: computed(() => ({
    subject_id: selectedSubjectId.value && selectedSubjectId.value !== '0' ? selectedSubjectId.value : undefined,
    size: -1, // 标签选择下拉需要该学科下的全部标签，不分页
  })),
  immediate: false,
  watch: false,
})
const tags = computed(() => tagsPage.value?.items)
const { data: tagCategories, refresh: refreshTagCategories } = await useAPI<TagCategory[]>('/tag-categories', {
  query: computed(() => ({
    subject_id: selectedSubjectId.value && selectedSubjectId.value !== '0' ? selectedSubjectId.value : undefined
  })),
  immediate: false,
  watch: false,
})

// Only fetch tags/categories once a real subject is selected (never send an empty subject_id).
watch(selectedSubjectId, (newId) => {
  if (newId && newId !== '0') {
    refreshTags()
    refreshTagCategories()
  }
}, { immediate: true })

// Manual fallback: re-checks the list and its filter options, keeping filters and page.
const refreshAll = () => {
  const jobs: Promise<unknown>[] = [revalidateQuestions(), refreshKnowledgePoints()]
  if (selectedSubjectId.value && selectedSubjectId.value !== '0') jobs.push(refreshTags(), refreshTagCategories())
  return Promise.allSettled(jobs)
}

const { data: users } = await useAPI<User[]>('/users', {
  query: computed(() => ({
    subject_id: selectedSubjectId.value && selectedSubjectId.value !== '0' ? selectedSubjectId.value : undefined
  }))
})

// Options for Selects
const statusOptions = computed(() => [
  { label: t('questions.filters.allStatuses'), value: '0' },
  { label: t('questions.statuses.draft'), value: 'draft' },
  { label: t('questions.statuses.pending'), value: 'pending' },
  { label: t('questions.statuses.published'), value: 'published' },
  { label: t('questions.statuses.archived'), value: 'archived' },
])

const qTypeOptions = computed(() => [
  { label: t('questions.filters.allTypes'), value: '0' },
  { label: t('questions.types.singleChoice'), value: 'single_choice' },
  { label: t('questions.types.multipleChoice'), value: 'multiple_choice' },
  { label: t('questions.types.trueFalse'), value: 'true_false' },
  { label: t('questions.types.fillInTheBlank'), value: 'fill_in_the_blank' },
  { label: t('questions.types.freeResponse'), value: 'free_response' },
  { label: t('questions.types.optionMatching'), value: 'option_matching' },
])

const difficultyOptions = computed(() => [
  { label: t('questions.filters.allDifficulties'), value: '0' },
  { label: '1', value: '1' },
  { label: '2', value: '2' },
  { label: '3', value: '3' },
  { label: '4', value: '4' },
  { label: '5', value: '5' },
])

const userOptions = computed(() => {
  const opts = [{ label: t('common.all'), value: '0' }]
  if (users.value) {
    opts.push(...users.value.map(u => ({
      label: u.full_name || u.username,
      value: String(u.id)
    })))
  }
  return opts
})

// --- Actions ---
const deleteQuestion = (id: number) => deleteQuestions([id])

const createQuestion = () => navigateTo('/questions/new')
const decomposeQuestion = (parent: Question) => navigateTo({ path: '/questions/new', query: { derived_from: String(parent.id) } })

const editQuestion = (question: Question) => navigateTo(`/questions/${question.id}`)

// Focused question drives the inspector; clicks on controls inside a card don't change focus.
const pane = useRightPane()
const focusedId = ref<number | null>(null)
const focusedQuestion = computed(() => questions.value.find(q => q.id === focusedId.value) ?? null)

const rowElement = (id: number) => document.querySelector<HTMLElement>(`[data-list-row][data-question-id="${id}"]`)
const isRowControl = (event: MouseEvent) =>
  !!(event.target as HTMLElement).closest('button, a, input, textarea, select, label, [role="checkbox"], [role="menuitem"]')
const focusQuestion = (event: MouseEvent, id: number) => {
  if (isRowControl(event)) return
  if (window.getSelection()?.toString()) return
  // ⇧-click selects a range, ⌘/Ctrl-click toggles one question; a plain click only focuses.
  if (event.shiftKey) handleSelect(id, true, true)
  else if (isMac ? event.metaKey : event.ctrlKey) handleSelect(id, !selectedIds.value.has(id))
  focusedId.value = id
  rowElement(id)?.focus({ preventScroll: true })
  pane.revealInspector()
}
// Moves the focus (and the inspector) to the next / previous question on this page.
const stepFocus = (delta: 1 | -1) => {
  const list = questions.value
  if (!list.length) return
  const index = list.findIndex(q => q.id === focusedId.value)
  const next = index < 0 ? list[delta > 0 ? 0 : list.length - 1] : list[Math.min(list.length - 1, Math.max(0, index + delta))]
  if (!next) return
  focusedId.value = next.id
  nextTick(() => {
    const el = rowElement(next.id)
    if (!quickLookOpen.value) el?.focus({ preventScroll: true })
    el?.scrollIntoView({ block: 'nearest' })
  })
}

// Quick Look (Space): read-only preview of the focused question.
const quickLookOpen = ref(false)
const openQuickLook = (id?: number) => {
  if (id != null) focusedId.value = id
  if (focusedQuestion.value) quickLookOpen.value = true
}
watch(quickLookOpen, (open) => {
  // Return keyboard focus to the row so Space / arrows keep working.
  if (!open && focusedId.value != null) nextTick(() => rowElement(focusedId.value!)?.focus({ preventScroll: true }))
})
const editFocused = (event: MouseEvent, question: Question) => {
  if (isRowControl(event) || !can(Capability.EDIT_QUESTION, question.subject_id)) return
  editQuestion(question)
}

// List keyboard: only while this page is active and focus is on the page or a row (never in fields/editors).
const isMac = isMacPlatform()
useEventListener('keydown', (e: KeyboardEvent) => {
  if (!isPageActive.value || e.defaultPrevented || !isListKeyTarget(e.target)) return
  const action = matchListKey(e, isMac)
  if (!action) return
  if (e.repeat && !['next', 'prev', 'extendNext', 'extendPrev'].includes(action)) return
  const q = focusedQuestion.value
  const editable = (question: Question) => can(Capability.EDIT_QUESTION, question.subject_id)
  switch (action) {
    case 'next':
    case 'prev':
      stepFocus(action === 'next' ? 1 : -1)
      break
    case 'extendNext':
    case 'extendPrev':
      if (q) handleSelect(q.id, true, selectionAnchor != null)
      stepFocus(action === 'extendNext' ? 1 : -1)
      nextTick(() => { if (focusedId.value != null) handleSelect(focusedId.value, true, true) })
      break
    case 'open':
      if (!q || !editable(q)) return
      editQuestion(q)
      break
    case 'preview':
      if (!q) return
      openQuickLook()
      break
    case 'delete': {
      const ids = selectedIds.value.size
        ? questions.value.filter(item => selectedIds.value.has(item.id) && editable(item)).map(item => item.id)
        : q && editable(q) ? [q.id] : []
      if (!ids.length) return
      deleteQuestions(ids)
      break
    }
    case 'basket':
      if (selectedIds.value.size) batchAddToBasket()
      else if (q) {
        const wasIn = questionBasket.has(q.id)
        questionBasket.toggle(basketItemFromQuestion(q))
        toast.success(wasIn ? t('basket.removed') : t('basket.added'))
      } else return
      break
    case 'selectAll':
      if (!questions.value.length) return
      toggleAllPage(true)
      break
    case 'clearSelection':
      if (!selectedIds.value.size) return
      selectedIds.value.clear()
      break
  }
  e.preventDefault()
})

// Filter helpers
const filteredKnowledgePoints = computed(() => {
  if (currentSubjectId.value == null) return knowledgePoints.value
  return knowledgePoints.value?.filter(c => c.subject_id === currentSubjectId.value)
})

// Knowledge point filter lives in the Filter popover.
const toggleKnowledgePoint = (id: string) => {
  const index = filters.knowledge_point_ids.indexOf(id)
  if (index >= 0) {
    filters.knowledge_point_ids.splice(index, 1)
  } else {
    filters.knowledge_point_ids.push(id)
  }
}
const clearKnowledgePoints = () => {
  filters.knowledge_point_ids = []
}

const resetFilters = () => {
  Object.assign(filters, emptyQuestionFilters())
  page.value = 1
}

// Active filters as chips; labels are translated here (never cached, pages are kept alive).
const filterChips = computed(() =>
  questionFilterChips(filters, {
    knowledgePointName: (id) => knowledgePoints.value?.find(kp => String(kp.id) === id)?.name,
    tagName: (id) => tags.value?.find(tag => String(tag.id) === id)?.name,
    userName: (id) => {
      const u = users.value?.find(u => String(u.id) === id)
      return u ? (u.full_name || u.username) : undefined
    },
    typeLabel: (v) => qTypeOptions.value.find(o => o.value === v)?.label ?? v,
    statusLabel: (v) => statusOptions.value.find(o => o.value === v)?.label ?? v,
  }).map(chip => ({ key: chip.key, label: t(chip.labelKey, chip.params) })),
)
const popoverCount = computed(() => popoverFilterCount(filters))

const handleQuestionUpdate = (newQuestion: Question) => {
  if (questionPage.value && questionPage.value.items) {
    const index = questionPage.value.items.findIndex(q => q.id === newQuestion.id)
    const existing = questionPage.value.items[index]
    if (existing) {
      // Create a new array reference to ensure reactivity
      const newItems = [...questionPage.value.items]
      // Keep list-only fields (relation counts) when the updated question omits them.
      newItems[index] = { ...existing, ...newQuestion }
      
      // Update the page object with the new items array to trigger reactivity
      questionPage.value = {
        ...questionPage.value,
        items: newItems
      }
    }
  }
}

// --- Structure Sheet ---
const structureSheetOpen = ref(false)
const structureQuestionId = ref<number | null>(null)

const viewStructure = (question: Question) => {
  structureQuestionId.value = question.id
  structureSheetOpen.value = true
}

useNewShortcut(() => { if (canEditCurrentSubject.value) createQuestion() })
</script>

<template>
  <!-- Header -->
  <PageHeader :title="t('nav.questions')" :description="t('questions.list.description')">
    <template #actions>
      <Button
        v-if="currentSubjectId != null"
        variant="ghost"
        size="icon"
        :disabled="questionsStatus === 'pending'"
        :title="t('common.refresh')"
        :aria-label="t('common.refresh')"
        @click="refreshAll"
      >
        <RefreshCw class="size-4" :class="questionsRevalidating ? 'animate-spin' : ''" />
      </Button>
      <QuestionBasketButton @click="basketPanelOpen = true" />
      <!-- Split button: the main part creates a single question directly; the chevron offers other kinds. -->
      <ButtonGroup v-if="canEditCurrentSubject">
        <Button size="sm" class="pr-2.5" @click="createQuestion">
          <Plus class="mr-1.5 h-4 w-4" />
          {{ t('questions.list.create') }}
        </Button>
        <ButtonGroupSeparator class="bg-primary-foreground/30" />
        <DropdownMenu>
          <DropdownMenuTrigger as-child>
            <Button size="sm" class="w-8 px-0 pr-0.5" :aria-label="t('questions.list.createMore')" :title="t('questions.list.createMore')">
              <ChevronDown class="h-4 w-4" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" class="w-64">
            <DropdownMenuItem class="items-start" @click="createQuestion">
              <FileText class="mt-0.5 mr-2 h-4 w-4" />
              <div>
                <div class="font-medium">{{ t('questions.list.createSingle') }}</div>
                <div class="text-xs text-muted-foreground">{{ t('questions.list.createSingleDesc') }}</div>
              </div>
            </DropdownMenuItem>
            <DropdownMenuItem class="items-start" @click="router.push('/materials/new')">
              <Layers3 class="mt-0.5 mr-2 h-4 w-4" />
              <div>
                <div class="font-medium">{{ t('questions.list.createMaterial') }}</div>
                <div class="text-xs text-muted-foreground">{{ t('questions.list.createMaterialDesc') }}</div>
              </div>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </ButtonGroup>
    </template>
  </PageHeader>
  <div class="flex flex-1 flex-col">
    <div class="@container/main flex flex-1 flex-col px-4 py-4">
      <div v-if="currentSubjectId != null" :key="selectedSubjectId" class="space-y-4">
          <div class="space-y-4">
              <!-- High-frequency filters stay visible; the rest live in the Filter popover. -->
              <div class="flex flex-wrap items-center gap-2">
                <SearchField v-model="keywordInput" :placeholder="t('questions.filters.keywordPlaceholder')" :label="t('questions.filters.keyword')" />
                <FilterPill v-model="filters.q_type" :label="t('questions.filters.type')" :options="qTypeOptions" />
                <FilterPill v-model="filters.difficulty" :label="t('questions.filters.difficulty')" :options="difficultyOptions" />
                <FilterPill v-model="filters.status" :label="t('questions.filters.status')" :options="statusOptions" />

                <Popover>
                  <PopoverTrigger as-child>
                    <Button variant="ghost" size="sm" class="h-8 bg-muted hover:bg-accent" :class="popoverCount ? 'bg-tint-soft text-tint-soft-foreground hover:bg-tint-soft' : ''">
                      <SlidersHorizontal class="size-4" />
                      {{ t('questions.filters.filter') }}
                      <span v-if="popoverCount" class="rounded-full bg-primary px-1.5 text-caption text-primary-foreground tabular-nums">{{ popoverCount }}</span>
                    </Button>
                  </PopoverTrigger>
                  <PopoverContent class="w-[min(26rem,calc(100vw-2rem))] p-0" align="start">
                    <div class="max-h-[70vh] space-y-4 overflow-y-auto p-4">
                      <div class="space-y-2">
                        <Label class="text-footnote text-muted-foreground">{{ t('questions.filters.knowledgePoint') }}</Label>
                        <div class="max-h-56 overflow-y-auto rounded-md border p-1">
                          <KnowledgePointTreeSelector
                            :knowledge-points="filteredKnowledgePoints || []"
                            :selected-ids="filters.knowledge_point_ids"
                            @toggle="toggleKnowledgePoint"
                            @clear="clearKnowledgePoints"
                          />
                        </div>
                      </div>
                      <div class="space-y-2">
                        <Label class="text-footnote text-muted-foreground">{{ t('questions.filters.tags') }}</Label>
                        <TagFilter v-model="filters.tag_ids" :tags="tags || []" :categories="tagCategories || []" />
                      </div>
                      <div class="space-y-2">
                        <Label class="text-footnote text-muted-foreground">{{ t('questions.filters.membership') }}</Label>
                        <ToggleGroup
                          :model-value="filters.membership"
                          type="single"
                          variant="outline"
                          size="sm"
                          @update:model-value="filters.membership = ($event || 'all') as typeof filters.membership"
                        >
                          <ToggleGroupItem value="all">{{ t('common.all') }}</ToggleGroupItem>
                          <ToggleGroupItem value="independent">{{ t('questions.filters.membershipIndependent') }}</ToggleGroupItem>
                          <ToggleGroupItem value="grouped">{{ t('questions.filters.membershipGrouped') }}</ToggleGroupItem>
                        </ToggleGroup>
                      </div>
                      <div class="grid grid-cols-2 gap-3">
                        <div class="space-y-2">
                          <Label class="text-footnote text-muted-foreground">{{ t('questions.filters.id') }}</Label>
                          <ClearableInput v-model="filters.id" type="number" :placeholder="t('questions.filters.idPlaceholder')" />
                        </div>
                        <div class="space-y-2">
                          <Label class="text-footnote text-muted-foreground">{{ t('questions.filters.source') }}</Label>
                          <ClearableInput v-model="filters.source" :placeholder="t('questions.filters.sourcePlaceholder')" />
                        </div>
                        <div class="space-y-2">
                          <Label class="text-footnote text-muted-foreground">{{ t('questions.filters.importTask') }}</Label>
                          <ClearableInput v-model="filters.import_task_name" :placeholder="t('questions.filters.importTaskPlaceholder')" />
                        </div>
                        <div class="space-y-2">
                          <Label class="text-footnote text-muted-foreground">{{ t('questions.filters.reviewCount') }}</Label>
                          <ClearableInput v-model="filters.review_count" type="number" :placeholder="t('questions.filters.reviewCountPlaceholder')" />
                        </div>
                        <div class="space-y-2">
                          <Label class="text-footnote text-muted-foreground">{{ t('questions.filters.creator') }}</Label>
                          <ClearableSelect v-model="filters.creator_id" :options="userOptions" :placeholder="t('questions.filters.allCreators')" />
                        </div>
                        <div class="space-y-2">
                          <Label class="text-footnote text-muted-foreground">{{ t('questions.filters.reviewer') }}</Label>
                          <ClearableSelect v-model="filters.reviewer_id" :options="userOptions" :placeholder="t('questions.filters.allReviewers')" />
                        </div>
                      </div>
                    </div>
                  </PopoverContent>
                </Popover>

                <div class="ml-auto flex items-center gap-3 text-callout text-muted-foreground">
                  <span class="tabular-nums">{{ t('questions.list.total', { total }) }}</span>
                  <Select :model-value="String(pageSize)" @update:model-value="(v) => pageSize = Number(v)">
                    <SelectTrigger size="sm" class="h-8 w-auto gap-1" :aria-label="t('questions.list.perPage')">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem v-for="n in [10, 20, 50, 100]" :key="n" :value="String(n)">{{ t('questions.list.perPageOption', { count: n }) }}</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>

              <FilterBar :chips="filterChips" @remove="(key) => removeQuestionFilter(filters, key)" @clear="resetFilters" />
              <OnboardingHintBanner
                hint-key="hint-questions-workspace"
                :message="t('onboardingGuide.hint.questions', { inspectorKey: altModKey('I') })"
              />

              <!-- Question List -->
              <div class="space-y-4">
                <div v-if="!questionsLoading && questions.length" class="flex items-center gap-2 border-b border-border-muted px-1 pb-2">
                  <Checkbox id="select-all" :model-value="isAllPageSelected" @update:model-value="toggleAllPage" />
                  <Label for="select-all" class="text-callout">{{ t('questions.list.selectAllPage') }}</Label>
                  <Button variant="link" size="sm" class="h-auto p-0 text-muted-foreground" @click="invertSelection">{{ t('questions.list.invertSelection') }}</Button>
                </div>
                <!-- Divider list (no cards): selection is a fill, focus is a tint bar on the leading edge. -->
                <div v-if="questionsLoading" class="divide-y divide-border-muted overflow-hidden rounded-xl border border-border-muted" :aria-label="t('common.loading')" aria-busy="true">
                  <div v-for="n in 5" :key="n" class="flex gap-3 px-3 py-3">
                    <Skeleton class="mt-1 size-4 rounded" />
                    <div class="flex-1 space-y-2">
                      <Skeleton class="h-4 w-4/5" />
                      <Skeleton class="h-4 w-3/5" />
                      <Skeleton class="h-3 w-2/5" />
                    </div>
                  </div>
                </div>
                <Empty v-else-if="questions.length === 0" class="border border-dashed border-border-muted">
                  <EmptyHeader>
                    <EmptyMedia variant="icon"><component :is="filterChips.length ? SearchX : SquareCheckBig" /></EmptyMedia>
                    <EmptyTitle>{{ filterChips.length ? t('questions.empty.noMatchTitle') : t('questions.empty.title') }}</EmptyTitle>
                    <EmptyDescription>{{ filterChips.length ? t('questions.empty.noMatchDescription') : (canEditCurrentSubject ? t('questions.empty.description') : t('questions.empty.readOnlyDescription')) }}</EmptyDescription>
                  </EmptyHeader>
                  <EmptyContent>
                    <Button v-if="filterChips.length" variant="outline" @click="resetFilters">{{ t('questions.empty.clearFilters') }}</Button>
                    <div v-else-if="canEditCurrentSubject" class="flex flex-wrap justify-center gap-2">
                      <Button as-child><NuxtLink to="/imports?new=1"><Upload class="size-4" />{{ t('questions.empty.import') }}</NuxtLink></Button>
                      <Button variant="outline" @click="createQuestion"><Plus class="size-4" />{{ t('questions.empty.create') }}</Button>
                    </div>
                  </EmptyContent>
                </Empty>
                <div v-else class="divide-y divide-border-muted overflow-hidden rounded-xl border border-border-muted" role="list">
                  <QuestionRow
                    v-for="question in questions"
                    :key="question.id"
                    role="listitem"
                    :question="question"
                    :selected="selectedIds.has(question.id)"
                    :focused="focusedId === question.id"
                    :aria-current="focusedId === question.id || undefined"
                    :can-edit="can(Capability.EDIT_QUESTION, question.subject_id)"
                    @select="(v, range) => handleSelect(question.id, v, range)"
                    @edit="editQuestion(question)"
                    @delete="deleteQuestion(question.id)"
                    @update="handleQuestionUpdate"
                    @view-structure="viewStructure"
                    @decompose="decomposeQuestion"
                    @quick-look="openQuickLook(question.id)"
                    @click="focusQuestion($event, question.id)"
                    @dblclick="editFocused($event, question)"
                  />
                </div>

                <!-- Pagination: icon-only prev/next + subdued active page, kept light to match the card list -->
                <div v-if="total > 0" class="flex justify-center mt-10 pb-8">
                  <Pagination v-model:page="page" :total="total" :sibling-count="1" show-edges :default-page="1"
                    :items-per-page="pageSize">
                    <PaginationContent v-slot="{ items }" class="flex items-center gap-1">
                      <PaginationPrevious class="h-8 w-8 p-0" :aria-label="t('common.prevPage')">
                        <ChevronLeft class="h-4 w-4" />
                      </PaginationPrevious>
                      <template v-for="(item, index) in items">
                        <PaginationItem v-if="item.type === 'page'" :key="index" :value="item.value" as-child>
                          <Button
                            :variant="item.value === page ? 'outline' : 'ghost'"
                            :class="[
                              'w-8 h-8 p-0 text-sm',
                              item.value === page ? 'border-tint text-tint font-medium' : 'text-muted-foreground'
                            ]"
                          >
                            {{ item.value }}
                          </Button>
                        </PaginationItem>
                        <PaginationEllipsis v-else :key="item.type" :index="index" class="size-8" />
                      </template>
                      <PaginationNext class="h-8 w-8 p-0" :aria-label="t('common.nextPage')">
                        <ChevronRight class="h-4 w-4" />
                      </PaginationNext>
                    </PaginationContent>
                  </Pagination>
                </div>

                <SelectionBar :count="selectedIds.size" @clear="selectedIds.clear()">
                  <Button variant="ghost" size="sm" @click="batchAddToBasket"><ShoppingBasket class="size-4" />{{ t('basket.add') }}</Button>
                  <Button variant="ghost" size="sm" @click="batchAddDirectlyToComposition"><FileText class="size-4" />{{ t('questions.list.addToComposition') }}</Button>
                  <Button variant="ghost" size="sm" @click="openBatchUpdateSourceDialog"><Edit class="size-4" />{{ t('questions.list.editSource') }}</Button>
                  <Button variant="ghost" size="sm" class="text-destructive hover:text-destructive" @click="batchDelete"><Trash2 class="size-4" />{{ t('common.delete') }}</Button>
                </SelectionBar>
              </div>
          </div>
      </div>
    </div>
  </div>

  <Inspector v-if="currentSubjectId != null" :title="t('questions.inspector.title')">
    <template v-if="focusedQuestion">
      <QuestionInspector
        :question="focusedQuestion"
        :knowledge-points="knowledgePoints?.filter(kp => kp.subject_id === focusedQuestion?.subject_id) ?? []"
        :tags="tags ?? []"
        :tag-categories="tagCategories ?? []"
        :can-edit="can(Capability.EDIT_QUESTION, focusedQuestion.subject_id)"
        :type-label="qTypeOptions.find(o => o.value === focusedQuestion?.q_type)?.label ?? focusedQuestion.q_type"
        @updated="handleQuestionUpdate"
      />
    </template>
    <p v-else class="px-6 py-16 text-center text-callout text-muted-foreground">{{ t('questions.inspector.empty') }}</p>
  </Inspector>

  
  <QuestionQuickLook v-model:open="quickLookOpen" :question="focusedQuestion" @step="stepFocus" />

  <QuestionStructureSheet
    v-model:open="structureSheetOpen"
    :question-id="structureQuestionId"
  />
  
  <Dialog :open="isSourceDialogOpen" @update:open="(v) => isSourceDialogOpen = v">
    <DialogContent class="sm:max-w-[425px]">
      <DialogHeader>
        <DialogTitle>{{ t('questions.batchSource.title') }}</DialogTitle>
        <DialogDescription>
          {{ t('questions.batchSource.description', { count: selectedIds.size }) }}
        </DialogDescription>
      </DialogHeader>
      <div class="grid gap-4 py-4">
        <div class="grid grid-cols-4 items-center gap-4">
          <Label for="source" class="text-right">
            {{ t('questions.batchSource.label') }}
          </Label>
          <Input
            id="source"
            v-model="newSourceValue"
            class="col-span-3"
            :placeholder="t('questions.batchSource.placeholder')"
          />
        </div>
      </div>
      <DialogFooter>
        <Button type="submit" @click="batchUpdateSource">{{ t('questions.batchSource.submit') }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>

  <CompositionTargetPicker
    v-model:open="compositionPickerOpen"
    :subject-id="currentSubjectId"
    :question-ids="compositionPickerQuestionIds"
    @added="onCompositionPickerAdded"
  />

  <QuestionBasketPanel v-model:open="basketPanelOpen" :subjects="subjects" />
</template>
