<script setup lang="ts">
import { Spinner } from '@/components/ui/spinner'
import { ref, computed, watch } from 'vue'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription,
} from '@/components/ui/dialog'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Input } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Search, SlidersHorizontal, ListTree, ChevronsUpDown, ExternalLink, X } from '@lucide/vue'
import RichContent from '@/components/rich-editor/RichContent.vue'
import KnowledgePointTreeSelector from '@/components/KnowledgePointTreeSelector.vue'
import TagFilter from '@/components/TagFilter.vue'
import ClearableSelect from '@/components/ClearableSelect.vue'
import { questionTypeDisplayLabel } from '@/lib/answerFormat'
import type { Question, KnowledgePoint, Tag, TagCategory, TagPage } from '@/types'

const props = defineProps<{
  open: boolean
  /** 打开时默认检索的题库（稿件主题库或当前题库）；可在选择器内切换。 */
  subjectId: number | null
  /** 打开时预填的搜索词（如斜杠菜单里没匹配到命令的输入）。 */
  initialKeyword?: string
  /** 只选一道题时的文案(如把作业题与题库题目关联);不传则为组稿的多选插入。 */
  single?: { title: string; description: string; confirm: string }
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  select: [questions: Question[]]
}>()

const { t } = useI18n()
const { $api } = useNuxtApp()
const { subjects } = useSubjectContext()

// 组稿可跨题库：选择器自带题库切换，已选题目跨题库保留。
const bankId = ref<number | null>(props.subjectId)
const bankValue = computed({
  get: () => (bankId.value != null ? String(bankId.value) : ''),
  set: (v: string) => { bankId.value = v ? Number(v) : null },
})

const loading = ref(false)
const keyword = ref('')
const results = ref<Question[]>([])
const selected = ref<Map<number, Question>>(new Map())
let seq = 0

// --- Filters (knowledge point / tag / type / difficulty; kept lean vs. /questions) ---
const filtersExpanded = ref(false)
const kpPopoverOpen = ref(false)
const qType = ref<string | undefined>(undefined)
const difficulty = ref<string | undefined>(undefined)
const knowledgePointIds = ref<string[]>([])
const tagIds = ref<string[]>([])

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

const activeFilterCount = computed(() => {
  let count = 0
  if (qType.value && qType.value !== '0') count++
  if (difficulty.value && difficulty.value !== '0') count++
  if (knowledgePointIds.value.length > 0) count++
  if (tagIds.value.length > 0) count++
  return count
})

function resetFilters() {
  qType.value = undefined
  difficulty.value = undefined
  knowledgePointIds.value = []
  tagIds.value = []
}

function toggleKnowledgePoint(id: string) {
  const idx = knowledgePointIds.value.indexOf(id)
  if (idx >= 0) knowledgePointIds.value.splice(idx, 1)
  else knowledgePointIds.value.push(id)
}
function clearKnowledgePoints() {
  knowledgePointIds.value = []
}

// --- Filter option data, lazily fetched per subject on first open ---
const knowledgePoints = ref<KnowledgePoint[]>([])
const tags = ref<Tag[]>([])
const tagCategories = ref<TagCategory[]>([])
let loadedForSubjectId: number | null = null

const filteredKnowledgePoints = computed(() =>
  knowledgePoints.value.filter((kp) => kp.subject_id === bankId.value),
)
const knowledgePointFilterLabel = computed(() => {
  const names = knowledgePointIds.value
    .map((id) => knowledgePoints.value.find((kp) => String(kp.id) === id)?.name)
    .filter((name): name is string => Boolean(name))
  if (names.length === 0) return t('knowledgePoint.all')
  if (names.length === 1) return names[0]
  return t('questionPicker.kpSelectedCount', { count: names.length })
})

async function loadFilterOptions() {
  const subjectId = bankId.value
  if (!subjectId || loadedForSubjectId === subjectId) return
  loadedForSubjectId = subjectId
  try {
    const [kpRes, tagRes, catRes] = await Promise.all([
      $api<KnowledgePoint[]>('/knowledge-points', { query: { limit: -1 } }),
      // 标签筛选需要该学科全部标签,size=-1 走仓库既有的"不分页"约定。
      $api<TagPage>('/tags', { query: { subject_id: subjectId, size: -1 } }),
      $api<TagCategory[]>('/tag-categories', { query: { subject_id: subjectId } }),
    ])
    knowledgePoints.value = kpRes
    tags.value = tagRes.items
    tagCategories.value = catRes
  } catch {
    // 筛选选项加载失败不影响基础检索，静默忽略
  }
}

async function search() {
  if (!bankId.value) {
    results.value = []
    return
  }
  const mine = ++seq
  loading.value = true
  try {
    const query: Record<string, unknown> = {
      subject_id: bankId.value,
      keyword: keyword.value || undefined,
      size: 20,
      page: 1,
    }
    if (qType.value && qType.value !== '0') query.q_type = qType.value
    if (difficulty.value && difficulty.value !== '0') query.difficulty = difficulty.value
    if (knowledgePointIds.value.length > 0) query.knowledge_point_ids = knowledgePointIds.value
    if (tagIds.value.length > 0) query.tag_ids = tagIds.value
    const page = await $api<{ items: Question[] }>('/questions', { query })
    if (mine === seq) results.value = page.items
  } catch {
    if (mine === seq) results.value = []
  } finally {
    if (mine === seq) loading.value = false
  }
}

let debounce: ReturnType<typeof setTimeout> | null = null
watch(keyword, () => {
  if (debounce) clearTimeout(debounce)
  debounce = setTimeout(search, 250)
})
watch([qType, difficulty, knowledgePointIds, tagIds], () => search(), { deep: true })
// 换题库时题库内筛选（知识点/标签）失效，清掉后重新检索。
watch(bankId, () => {
  if (!props.open) return
  knowledgePointIds.value = []
  tagIds.value = []
  loadFilterOptions()
  search()
})

watch(
  () => props.open,
  (v) => {
    if (v) {
      bankId.value = props.subjectId ?? subjects.value[0]?.id ?? null
      keyword.value = props.initialKeyword ?? ''
      results.value = []
      selected.value = new Map()
      resetFilters()
      filtersExpanded.value = false
      loadFilterOptions()
      search()
    }
  },
)

function isChoiceType(qType: string) {
  return qType === 'single_choice' || qType === 'multiple_choice' || qType === 'option_matching'
}

function toggleSelect(q: Question) {
  if (props.single && !selected.value.has(q.id)) selected.value.clear()
  if (selected.value.has(q.id)) selected.value.delete(q.id)
  else selected.value.set(q.id, q)
}

function confirmInsert() {
  emit('select', Array.from(selected.value.values()))
  emit('update:open', false)
}
</script>

<template>
  <Dialog :open="open" @update:open="emit('update:open', $event)">
    <DialogContent class="max-w-3xl">
      <DialogHeader>
        <DialogTitle class="flex items-center justify-between gap-2 pr-6">
          <span>{{ single?.title ?? t('questionPicker.title') }}</span>
          <NuxtLink
            :to="bankId ? `/questions?bank=${bankId}` : '/questions'"
            target="_blank"
            class="inline-flex items-center gap-1 text-xs font-normal text-muted-foreground hover:text-tint"
          >
            {{ t('questionPicker.openInBank') }}
            <ExternalLink class="h-3 w-3" />
          </NuxtLink>
        </DialogTitle>
        <DialogDescription>{{ single?.description ?? t('questionPicker.description') }}</DialogDescription>
      </DialogHeader>

      <div class="flex items-center gap-2">
        <Select v-if="subjects.length > 1" v-model="bankValue">
          <SelectTrigger class="h-9 w-40 shrink-0" :aria-label="t('questionPicker.bank')">
            <SelectValue :placeholder="t('questionPicker.bank')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="s in subjects" :key="s.id" :value="String(s.id)">{{ s.name }}</SelectItem>
          </SelectContent>
        </Select>
        <div class="relative flex-1">
          <Search class="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input v-model="keyword" :placeholder="t('questionPicker.searchPlaceholder')" class="pl-9" />
        </div>
        <Button variant="outline" size="sm" @click="filtersExpanded = !filtersExpanded">
          <SlidersHorizontal class="mr-2 h-4 w-4" />
          {{ t('questionPicker.filter') }}
          <Badge v-if="activeFilterCount > 0" variant="secondary" class="ml-1.5 px-1.5">
            {{ activeFilterCount }}
          </Badge>
        </Button>
      </div>

      <div v-if="filtersExpanded" class="flex flex-wrap items-end gap-3 rounded-lg border bg-muted/30 p-3">
        <div class="w-32 space-y-1">
          <span class="text-xs font-medium text-muted-foreground">{{ t('questions.filters.type') }}</span>
          <ClearableSelect v-model="qType" :options="qTypeOptions" :placeholder="t('questions.filters.allTypes')" />
        </div>
        <div class="w-28 space-y-1">
          <span class="text-xs font-medium text-muted-foreground">{{ t('questions.filters.difficulty') }}</span>
          <ClearableSelect v-model="difficulty" :options="difficultyOptions" :placeholder="t('questions.filters.allDifficulties')" />
        </div>
        <div class="min-w-[180px] flex-1 space-y-1">
          <span class="text-xs font-medium text-muted-foreground">{{ t('questions.filters.knowledgePoint') }}</span>
          <Popover v-model:open="kpPopoverOpen">
            <PopoverTrigger as-child>
              <Button shape="rect" variant="outline" role="combobox" class="h-9 w-full justify-between font-normal">
                <span class="flex items-center truncate">
                  <ListTree class="mr-2 h-4 w-4 shrink-0 opacity-50" />
                  <span class="truncate">{{ knowledgePointFilterLabel }}</span>
                </span>
                <ChevronsUpDown class="h-4 w-4 shrink-0 opacity-50" />
              </Button>
            </PopoverTrigger>
            <PopoverContent class="w-80 p-2" align="start">
              <div class="max-h-72 overflow-y-auto">
                <KnowledgePointTreeSelector
                  :knowledge-points="filteredKnowledgePoints"
                  :selected-ids="knowledgePointIds"
                  @toggle="toggleKnowledgePoint"
                  @clear="clearKnowledgePoints"
                />
              </div>
            </PopoverContent>
          </Popover>
        </div>
        <div class="min-w-[200px] flex-1 space-y-1">
          <span class="text-xs font-medium text-muted-foreground">{{ t('questions.filters.tags') }}</span>
          <TagFilter v-model="tagIds" :tags="tags" :categories="tagCategories" />
        </div>
        <Button v-if="activeFilterCount > 0" variant="ghost" size="sm" @click="resetFilters">
          <X class="mr-1 h-3.5 w-3.5" />
          {{ t('common.reset') }}
        </Button>
      </div>

      <div v-if="loading" class="flex h-[420px] items-center justify-center">
        <Spinner class="h-6 w-6 text-muted-foreground" />
      </div>

      <div
        v-else-if="results.length === 0"
        class="flex h-[420px] items-center justify-center text-sm text-muted-foreground"
      >
        {{ t('questionPicker.noResults') }}
      </div>

      <ScrollArea v-else class="h-[420px] pr-3">
        <div class="space-y-2">
          <button
            v-for="q in results"
            :key="q.id"
            type="button"
            class="flex w-full items-start gap-3 rounded-lg border p-3 text-left transition-colors hover:border-primary hover:bg-muted/50"
            :class="selected.has(q.id) ? 'border-primary bg-primary/5' : ''"
            @click="toggleSelect(q)"
          >
            <Checkbox :checked="selected.has(q.id)" class="mt-1 shrink-0" @click.stop="toggleSelect(q)" />
            <div class="min-w-0 flex-1">
              <div class="mb-1 flex flex-wrap items-center gap-1.5">
                <Badge variant="outline" class="text-xs text-muted-foreground">#{{ q.id }}</Badge>
                <Badge variant="secondary" class="text-xs">{{ questionTypeDisplayLabel(q.q_type) }}</Badge>
                <Badge variant="outline" class="text-xs">{{ t('questionItem.difficultyValue', { level: q.difficulty }) }}</Badge>
                <Badge v-for="kp in q.knowledge_points" :key="`kp-${kp.id}`" variant="outline" class="text-xs">
                  {{ kp.name }}
                </Badge>
                <Badge v-for="tag in q.tags" :key="`tag-${tag.id}`" variant="outline" class="text-xs">
                  {{ tag.name }}
                </Badge>
              </div>
              <RichContent
                :content="q.content"
                :empty-text="t('basket.noContent')"
                class="text-sm [&_.prose]:my-0"
              />
              <div
                v-if="isChoiceType(q.q_type) && (q.options?.length ?? 0) > 0"
                class="mt-1.5 space-y-1 pl-4"
              >
                <div v-for="opt in q.options" :key="opt.id" class="flex gap-1.5 text-sm">
                  <span class="shrink-0 text-muted-foreground">{{ opt.label }}.</span>
                  <RichContent :content="opt.content" class="min-w-0 flex-1 [&_.prose]:my-0" />
                </div>
              </div>
            </div>
          </button>
        </div>
      </ScrollArea>

      <div class="flex items-center justify-between border-t pt-3">
        <span class="text-sm text-muted-foreground">{{ t('questionPicker.selectedCount', { count: selected.size }) }}</span>
        <div class="flex gap-2">
          <Button v-if="selected.size > 0" variant="ghost" size="sm" @click="selected.clear()">{{ t('questionPicker.clear') }}</Button>
          <Button size="sm" :disabled="selected.size === 0" @click="confirmInsert">{{ single?.confirm ?? t('questionPicker.insert') }}</Button>
        </div>
      </div>
    </DialogContent>
  </Dialog>
</template>
