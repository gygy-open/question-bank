<script setup lang="ts">
import { confirmAction } from '@/composables/useConfirm'
import { Spinner } from '@/components/ui/spinner'
import { ref, computed, watch } from 'vue'
import type {
  Question,
  KnowledgePoint,
  TagCategory,
  TagPage,
  Subject,
  QuestionType,
} from '@/types'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Input } from '@/components/ui/input'
import { Save, Check, ChevronsUpDown, X, Layers3 } from '@lucide/vue'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from '@/components/ui/popover'
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from '@/components/ui/command'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import { toast } from 'vue-sonner'
import KnowledgePointSelector from './KnowledgePointSelector.vue'
import QuestionDraftEditor from './QuestionDraftEditor.vue'
import StimulusTargetPickerDialog from './stimuli/StimulusTargetPickerDialog.vue'
import DuplicateHint from './dedup/DuplicateHint.vue'
import DuplicateConfirmDialog from './dedup/DuplicateConfirmDialog.vue'
import PageHeader from './PageHeader.vue'
import { useDebounceFn } from '@vueuse/core'
import { ArrowLeft } from '@lucide/vue'
import { type DuplicateCandidate, duplicateCandidatesFromError } from '@/lib/questionDedup'
import AnswerDisplay from './AnswerDisplay.vue'
import RichContent from './rich-editor/RichContent.vue'
import {
  type QuestionDraft,
  type ImportDraft,
  buildQuestionPayload,
  cloneImportDraft,
  createEmptyDraft,
  dbQuestionToDraft,
  hasOptionPool,
  validateQuestionDraft,
} from '@/lib/questionModel'

// Single question editor. `create`/`edit` render as a full page (document template) with the
// unified toolbar; `import` is embedded in the import review pane and only hands the draft back.
interface Props {
  question?: ImportDraft | Question | Partial<Question> | null
  knowledgePoints?: KnowledgePoint[]
  subjects?: Subject[]
  mode?: 'import' | 'create' | 'edit'
  autoFillSubjectId?: number | null
  derivedFromQuestionId?: number | null
  /** 新建时的初始内容(如从作业原件识别出的题目);离开前会提醒保存。 */
  initialDraft?: QuestionDraft | null
  /** 从其他页面嵌入时替换标题与上级路径。 */
  heading?: string
  parents?: { label: string; to?: string }[]
}

const props = withDefaults(defineProps<Props>(), {
  mode: 'create',
  autoFillSubjectId: null,
  derivedFromQuestionId: null,
  initialDraft: null,
  heading: undefined,
  parents: undefined,
})

const emit = defineEmits<{
  (e: 'success', data: Question): void
  (e: 'save', question: ImportDraft): void
  (e: 'close'): void
}>()

const { t } = useI18n()
const { $api } = useNuxtApp()

const isImportMode = computed(() => props.mode === 'import')

// 所有模式统一走 v2 RichDoc 草稿；import 模式只是不落库，保存时把草稿回抛给评审列表。
const draft = ref<QuestionDraft | null>(null)
// import 模式下随草稿一起回抛的列表态（列表 key / 选中 / 警告 / AI 建议标签）。
const importMeta = ref<Pick<ImportDraft, 'uid' | 'selected' | 'warnings' | 'ai_suggested_tags'> | null>(null)

const isSubmitting = ref(false)
const openTagSelect = ref(false)

const activeSubjectId = computed<number | undefined>(
  () =>
    draft.value?.subject_id
    ?? props.autoFillSubjectId
    ?? undefined,
)

const { data: tagsPage, refresh: refreshTags } = useAPI<TagPage>('/tags', {
  query: computed(() => ({ subject_id: activeSubjectId.value || undefined, size: -1 })), // 标签选择器需要全部标签，不分页
  immediate: false,
  watch: false,
})
const tags = computed(() => tagsPage.value?.items)
const { data: tagCategories, refresh: refreshTagCategories } = useAPI<TagCategory[]>('/tag-categories', {
  query: computed(() => ({ subject_id: activeSubjectId.value || undefined })),
  immediate: false,
  watch: false,
})

watch(activeSubjectId, (newId) => {
  if (newId) {
    refreshTags()
    refreshTagCategories()
  }
}, { immediate: true })

const availableKnowledgePoints = computed(() => {
  if (!props.knowledgePoints) return []
  if (activeSubjectId.value) {
    return props.knowledgePoints.filter(kp => kp.subject_id == activeSubjectId.value)
  }
  return []
})

// --- shared field accessors (draft is the single edit state for all modes) ---
const qType = computed<QuestionType>(() => draft.value?.q_type ?? 'single_choice')

const knowledgePointIds = computed<number[]>({
  get: () => draft.value?.knowledge_point_ids ?? [],
  set: (v) => {
    if (draft.value) draft.value.knowledge_point_ids = v
  },
})

const initState = () => {
  openTagSelect.value = false
  if (isImportMode.value) {
    const fallbackSubject = props.autoFillSubjectId ?? undefined
    const src = props.question as ImportDraft | null
    const item = src ? cloneImportDraft(src) : { ...createEmptyDraft({ subjectId: fallbackSubject }), uid: 'temp-' + Date.now(), selected: true, warnings: [] } as ImportDraft
    if (!item.subject_id && fallbackSubject) item.subject_id = fallbackSubject
    importMeta.value = {
      uid: item.uid,
      selected: item.selected,
      warnings: item.warnings,
      ai_suggested_tags: item.ai_suggested_tags,
    }
    draft.value = item
  } else {
    importMeta.value = null
    const fallbackSubject =
      props.autoFillSubjectId
      ?? (props.subjects && props.subjects.length === 1 ? props.subjects[0]?.id : undefined)
      ?? undefined
    draft.value = props.initialDraft
      ? { ...(JSON.parse(JSON.stringify(props.initialDraft)) as QuestionDraft), subject_id: props.initialDraft.subject_id ?? fallbackSubject }
      : dbQuestionToDraft((props.question as Partial<Question>) ?? {}, { subjectId: fallbackSubject })
  }
}

const savedDraft = ref('')
const reset = () => {
  initState()
  // 带入的内容还没存过,按未保存处理
  savedDraft.value = props.initialDraft ? '' : JSON.stringify(draft.value)
}
watch(() => [props.question, props.mode], reset, { immediate: true })

const dirty = computed(() => !!draft.value && JSON.stringify(draft.value) !== savedDraft.value)
const confirmDiscard = async () => !dirty.value
  || await confirmAction({ title: t('questionEditor.discardConfirm'), confirmLabel: t('confirm.discard'), destructive: true })

// Guard navigation away (including switching import tasks); skipped once the user confirmed or saved.
let leaving = false
const guardLeave = async () => leaving || await confirmDiscard()
onBeforeRouteLeave(guardLeave)
onBeforeRouteUpdate(guardLeave)

const title = computed(() => {
  if (props.heading) return props.heading
  if (props.mode === 'edit') return t('questionEditor.editTitle')
  return props.derivedFromQuestionId ? t('questionEditor.derivedTitle') : t('questionEditor.createTitle')
})

const canConvertToStimulus = computed(() => {
  const question = props.question as Partial<Question> | null | undefined
  return props.mode === 'edit' && typeof question?.id === 'number' && question.stimulus_id == null
})
const stimulusPickerOpen = ref(false)
const joinStimulus = async (stimulusId: number | null) => {
  if (!await confirmDiscard()) return
  leaving = true
  const questionId = String((props.question as Partial<Question>).id)
  await navigateTo(stimulusId == null
    ? { path: '/materials/new', query: { from_question: questionId } }
    : { path: `/materials/${stimulusId}/edit`, query: { add_question: questionId } })
}

// --- save flows ---
// 导入评审保存不做硬校验：最终「确认导入」时再统一校验/降级，允许中途保存不完整草稿。
const handleSaveImport = () => {
  if (!draft.value || !importMeta.value) return
  emit('save', { ...(draft.value as ImportDraft), ...importMeta.value })
}

const handleBack = async () => {
  if (!await confirmDiscard()) return
  emit('close')
}

// --- 查重 ---
// 编辑时防抖预检,给出非阻塞提示;保存时后端仍会强制检查,命中返回 409 再让用户确认。
const liveDuplicates = ref<DuplicateCandidate[]>([])
const confirmDuplicates = ref<DuplicateCandidate[]>([])
const confirmDuplicatesOpen = ref(false)
let checkSeq = 0

const dedupInput = computed(() => {
  if (isImportMode.value || !draft.value) return null
  const d = draft.value
  if (!d.content || !d.content.content?.length) return null
  const question = props.question as Partial<Question> | null | undefined
  return JSON.stringify({
    q_type: d.q_type,
    content: d.content,
    options: hasOptionPool(d.q_type) ? d.options : null,
    subject_id: d.subject_id ?? undefined,
    stimulus_id: question?.stimulus_id ?? undefined,
    exclude_question_id: props.mode === 'edit' && d.id ? d.id : undefined,
  })
})

const runDuplicateCheck = useDebounceFn(async (body: string | null) => {
  const seq = ++checkSeq
  if (!body) {
    liveDuplicates.value = []
    return
  }
  try {
    const res = await $api<{ candidates: DuplicateCandidate[] }>('/questions/duplicate-check', {
      method: 'POST',
      body: JSON.parse(body),
    })
    if (seq === checkSeq) liveDuplicates.value = res.candidates
  } catch {
    // 预检只是提示,失败时静默
    if (seq === checkSeq) liveDuplicates.value = []
  }
}, 800)

watch(dedupInput, (body) => { runDuplicateCheck(body) }, { immediate: true })

const handlePublish = async (allowDuplicate = false) => {
  if (!draft.value) return
  const error = validateQuestionDraft(draft.value)
  if (error) {
    toast.error(error)
    return
  }
  isSubmitting.value = true
  try {
    const payload = { ...buildQuestionPayload(draft.value), ...(allowDuplicate ? { allow_duplicate: true } : {}) }
    let saved: Question
    if (props.mode === 'edit' && draft.value.id) {
      saved = await $api<Question>(`/questions/${draft.value.id}`, { method: 'PUT', body: payload })
    } else if (props.derivedFromQuestionId) {
      saved = await $api<Question>(`/questions/${props.derivedFromQuestionId}/derived-questions`, { method: 'POST', body: payload })
    } else {
      saved = await $api<Question>('/questions', { method: 'POST', body: payload })
    }
    savedDraft.value = JSON.stringify(draft.value)
    leaving = true
    emit('success', saved)
  } catch (err: unknown) {
    const candidates = duplicateCandidatesFromError(err)
    if (candidates) {
      confirmDuplicates.value = candidates
      confirmDuplicatesOpen.value = true
      return
    }
    console.error(err)
    toast.error(t('common.saveFailed'), { description: err instanceof Error ? err.message : undefined })
  } finally {
    isSubmitting.value = false
  }
}

// --- tags (db mode only) ---
const selectedTags = computed(() => {
  if (!tags.value || !draft.value) return []
  return tags.value.filter(tag => draft.value!.tag_ids.includes(tag.id))
})
const toggleTag = (tagId: number) => {
  if (!draft.value) return
  const idx = draft.value.tag_ids.indexOf(tagId)
  if (idx === -1) draft.value.tag_ids.push(tagId)
  else draft.value.tag_ids.splice(idx, 1)
}
</script>

<template>
  <div class="flex w-full flex-1 flex-col bg-background" :class="isImportMode ? 'rounded-xl border' : ''">
    <PageHeader
      v-if="!isImportMode"
      :title="title"
      :description="derivedFromQuestionId ? t('questionEditor.derivedHint') : undefined"
      :breadcrumbs="parents ?? [{ label: t('nav.questions'), to: '/questions' }]"
    >
      <template #actions>
        <Button
          v-if="canConvertToStimulus"
          variant="outline"
          :title="t('questionEditor.joinStimulusHint')"
          @click="stimulusPickerOpen = true"
        >
          <Layers3 class="mr-2 size-4" />
          {{ t('stimuli.targetPicker.title') }}
        </Button>
        <slot name="actions" />
        <Button :disabled="isSubmitting" @click="handlePublish()">
          <Spinner v-if="isSubmitting" class="mr-2 size-4" />
          <Save v-else class="mr-2 size-4" />
          {{ mode === 'create' ? t('common.save') : t('questionEditor.update') }}
        </Button>
      </template>
    </PageHeader>
    <div
      v-else
      class="material sticky top-0 z-10 flex items-center justify-between gap-2 rounded-t-xl border-b border-border/60 px-3 py-2"
    >
      <div class="flex min-w-0 items-center gap-1">
        <Button variant="ghost" size="sm" @click="handleBack">
          <ArrowLeft class="mr-1 size-4" />{{ t('questionEditor.backToReview') }}
        </Button>
        <h2 class="truncate text-headline">{{ t('questionEditor.importTitle') }}</h2>
      </div>
      <Button size="sm" @click="handleSaveImport">
        <Save class="mr-2 size-4" />
        {{ t('common.save') }}
      </Button>
    </div>

        <!-- Content -->
        <div class="flex-1">
          <div
            class="grid gap-0 lg:grid-cols-[minmax(0,60%)_minmax(0,40%)]"
            :class="isImportMode ? '' : 'lg:h-[calc(100svh-3.25rem)]'"
          >
            <!-- Editor (Left) -->
            <section class="border-b border-border/50 px-6 py-6 lg:border-b-0 lg:border-r" :class="isImportMode ? '' : 'lg:h-full lg:overflow-y-auto'">
              <div class="mx-auto max-w-3xl space-y-6">

                <DuplicateHint v-if="!isImportMode" :candidates="liveDuplicates" />

                <QuestionDraftEditor v-if="draft" :model-value="draft">
                  <template v-if="!isImportMode" #meta>
                    <div class="space-y-2">
                      <Label>{{ t('questions.filters.status') }}</Label>
                      <Select v-model="draft.status">
                        <SelectTrigger><SelectValue /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="draft">{{ t('questions.statuses.draft') }}</SelectItem>
                          <SelectItem value="pending">{{ t('questions.statuses.pending') }}</SelectItem>
                          <SelectItem value="published">{{ t('questions.statuses.published') }}</SelectItem>
                          <SelectItem value="archived">{{ t('questions.statuses.archived') }}</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  </template>
                  <template #fields>
                <!-- Source (db only) -->
                <div v-if="!isImportMode" class="space-y-2">
                  <Label>{{ t('questions.filters.source') }}</Label>
                  <Input v-model="draft.source" :placeholder="t('questionEditor.sourcePlaceholder')" />
                </div>

                <!-- Visibility (db only) -->
                <div v-if="!isImportMode" class="space-y-2">
                  <Label>{{ t('materials.filters.visibility') }}</Label>
                  <Select v-model="draft.visibility">
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="public">{{ t('questionEditor.visibilityPublic') }}</SelectItem>
                      <SelectItem value="private">{{ t('questionEditor.visibilityPrivate') }}</SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                <!-- Knowledge Points -->
                <div class="space-y-2">
                  <Label>{{ t('questionEditor.knowledgePoints') }}</Label>
                  <div v-if="!activeSubjectId" class="text-xs text-muted-foreground mb-1">{{ t('questionEditor.selectSubjectForKnowledgePoints') }}</div>
                  <KnowledgePointSelector
                    v-model="knowledgePointIds"
                    :knowledge-points="availableKnowledgePoints"
                    :disabled="!activeSubjectId"
                  />
                </div>

                <!-- Tags (db only) -->
                <div v-if="!isImportMode" class="space-y-2">
                  <Label>{{ t('questions.filters.tags') }}</Label>
                  <div class="flex flex-wrap gap-2 mb-2" v-if="selectedTags.length > 0">
                    <Badge
                      v-for="tag in selectedTags"
                      :key="tag.id"
                      variant="secondary"
                      :style="{ backgroundColor: tag.color + '20', color: tag.color, borderColor: tag.color }"
                      class="border pl-2 pr-1 py-1 flex items-center gap-1"
                    >
                      {{ tag.name }}
                      <button class="hover:bg-background/50 rounded-full p-0.5 transition-colors" @click.stop="toggleTag(tag.id)">
                        <X class="h-3 w-3" />
                      </button>
                    </Badge>
                  </div>
                  <Popover v-model:open="openTagSelect">
                    <PopoverTrigger as-child>
                      <Button shape="rect" variant="outline" role="combobox" :aria-expanded="openTagSelect" class="w-full justify-between">
                        {{ t('tagFilter.placeholder') }}
                        <ChevronsUpDown class="ml-2 h-4 w-4 shrink-0 opacity-50" />
                      </Button>
                    </PopoverTrigger>
                    <PopoverContent class="w-[400px] p-0" align="start">
                      <Command>
                        <CommandInput :placeholder="t('tagFilter.searchPlaceholder')" />
                        <CommandEmpty>{{ t('tagFilter.empty') }}</CommandEmpty>
                        <CommandList>
                          <CommandGroup v-for="cat in tagCategories" :key="cat.id" :heading="cat.name">
                            <CommandItem
                              v-for="tag in tags?.filter(item => item.category_id === cat.id)"
                              :key="tag.id"
                              :value="tag.name"
                              @select="toggleTag(tag.id)"
                            >
                              <Check :class="cn('mr-2 h-4 w-4', draft.tag_ids.includes(tag.id) ? 'opacity-100' : 'opacity-0')" />
                              <div class="flex items-center gap-2">
                                <div class="w-3 h-3 rounded-full" :style="{ backgroundColor: tag.color }"></div>
                                {{ tag.name }}
                              </div>
                            </CommandItem>
                          </CommandGroup>
                          <CommandGroup :heading="t('questionEditor.otherTags')">
                            <CommandItem
                              v-for="tag in tags?.filter(item => item.category_id == null || !tagCategories?.find(c => c.id === item.category_id))"
                              :key="tag.id"
                              :value="tag.name"
                              @select="toggleTag(tag.id)"
                            >
                              <Check :class="cn('mr-2 h-4 w-4', draft.tag_ids.includes(tag.id) ? 'opacity-100' : 'opacity-0')" />
                              <div class="flex items-center gap-2">
                                <div class="w-3 h-3 rounded-full" :style="{ backgroundColor: tag.color }"></div>
                                {{ tag.name }}
                              </div>
                            </CommandItem>
                          </CommandGroup>
                        </CommandList>
                      </Command>
                    </PopoverContent>
                  </Popover>
                </div>
                  </template>
                </QuestionDraftEditor>
              </div>
            </section>

            <!-- Preview (Right) -->
            <aside class="border-t border-border/50 bg-muted/20 px-6 py-6 lg:border-t-0 lg:border-l" :class="isImportMode ? 'rounded-br-xl' : 'lg:h-full lg:overflow-y-auto'">
              <div class="mx-auto max-w-3xl space-y-6">
                <slot name="reference" />

                <!-- v2 preview: RichContent (all modes) -->
                <template v-if="draft">
                  <div class="space-y-2">
                    <h3 class="font-semibold text-sm text-muted-foreground">{{ t('questionEditor.preview.content') }}</h3>
                    <div class="bg-background p-4 rounded border border-border">
                      <RichContent :content="draft.content" :empty-text="t('questionItem.emptyContent')" />
                    </div>
                  </div>
                  <div v-if="hasOptionPool(qType) && draft.options.length > 0" class="space-y-2">
                    <h3 class="font-semibold text-sm text-muted-foreground">{{ t('questionEditor.preview.options') }}</h3>
                    <div class="space-y-2 bg-background p-4 rounded border border-border">
                      <div v-for="opt in draft.options" :key="opt.id" class="flex gap-2">
                        <span class="font-bold text-muted-foreground shrink-0">{{ opt.label }}.</span>
                        <div class="flex-1 [&_.prose]:my-0 [&_.prose>p]:my-0">
                          <RichContent :content="opt.content" :empty-text="t('questionEditor.preview.emptyOption')" />
                        </div>
                      </div>
                    </div>
                  </div>
                  <div class="space-y-2">
                    <h3 class="font-semibold text-sm text-muted-foreground">{{ t('questionItem.answer') }}</h3>
                    <div class="bg-background p-4 rounded border border-border">
                      <AnswerDisplay :answer="draft.answer" :options="draft.options" :empty-text="t('questionEditor.preview.notFilled')" />
                    </div>
                  </div>
                  <div v-if="draft.thinking" class="space-y-2">
                    <h3 class="font-semibold text-sm text-muted-foreground">{{ t('questionItem.thinking') }}</h3>
                    <div class="bg-background p-4 rounded border border-border">
                      <RichContent :content="draft.thinking" />
                    </div>
                  </div>
                  <div v-if="draft.analysis" class="space-y-2">
                    <h3 class="font-semibold text-sm text-muted-foreground">{{ t('questionItem.analysis') }}</h3>
                    <div class="bg-background p-4 rounded border border-border">
                      <RichContent :content="draft.analysis" />
                    </div>
                  </div>
                  <div v-if="draft.summary" class="space-y-2">
                    <h3 class="font-semibold text-sm text-muted-foreground">{{ t('questionItem.summary') }}</h3>
                    <div class="bg-background p-4 rounded border border-border">
                      <RichContent :content="draft.summary" />
                    </div>
                  </div>
                </template>
              </div>
            </aside>
          </div>
        </div>
      </div>
  <StimulusTargetPickerDialog
    v-if="canConvertToStimulus"
    v-model:open="stimulusPickerOpen"
    :subject-id="(question as Partial<Question>).subject_id"
    :question-visibility="(question as Partial<Question>).visibility ?? 'public'"
    @select="joinStimulus"
  />
  <DuplicateConfirmDialog
    v-model:open="confirmDuplicatesOpen"
    :candidates="confirmDuplicates"
    @confirm="handlePublish(true)"
  />
</template>
