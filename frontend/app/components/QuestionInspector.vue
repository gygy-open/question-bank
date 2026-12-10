<script setup lang="ts">
import { toast } from 'vue-sonner'
import { Archive, FilePenLine } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Spinner } from '@/components/ui/spinner'
import KnowledgePointSelector from '~/components/KnowledgePointSelector.vue'
import TagFilter from '~/components/TagFilter.vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import QuestionSummary from '~/components/QuestionSummary.vue'
import QuestionDetails from '~/components/QuestionDetails.vue'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { getApiErrorDetail } from '@/lib/apiErrors'
import { questionStatusKind } from '@/lib/status'
import type { KnowledgePoint, Question, Tag, TagCategory } from '~/types'

// Quick property edits for the focused question; every change is saved right away.
const props = defineProps<{
  question: Question
  knowledgePoints: KnowledgePoint[]
  tags: Tag[]
  tagCategories: TagCategory[]
  canEdit: boolean
  typeLabel: string
}>()
const emit = defineEmits<{ updated: [question: Question] }>()

const { t } = useI18n()
const { $api } = useNuxtApp()
const saving = ref(false)
// Kept across focused questions so browsing with the arrow keys stays on the same tab.
const tab = ref<'properties' | 'content'>('properties')
const sourceDraft = ref(props.question.source ?? '')
watch(() => props.question.id, () => { sourceDraft.value = props.question.source ?? '' })

const save = async (patch: Record<string, unknown>) => {
  if (!props.canEdit) return
  saving.value = true
  try {
    const updated = await $api<Question>(`/questions/${props.question.id}`, { method: 'PUT', body: patch })
    emit('updated', updated)
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('common.saveFailed')))
  } finally {
    saving.value = false
  }
}

const difficulty = computed({
  get: () => String(props.question.difficulty),
  set: (v: string) => { if (v && Number(v) !== props.question.difficulty) save({ difficulty: Number(v) }) },
})
const status = computed({
  get: () => props.question.status,
  set: (v: string) => { if (v !== props.question.status) save({ status: v }) },
})
const knowledgePointIds = computed({
  get: () => (props.question.knowledge_points ?? []).map(kp => kp.id),
  set: (ids: number[]) => save({ knowledge_point_ids: ids }),
})
const tagIds = computed({
  get: () => (props.question.tags ?? []).map(tag => String(tag.id)),
  set: (ids: string[]) => save({ tag_ids: ids.map(Number) }),
})
const commitSource = () => {
  const next = sourceDraft.value.trim()
  if (next !== (props.question.source ?? '')) save({ source: next || null })
}

const statusGlyph = computed(() => questionStatusKind(props.question.status))

const copyId = async () => {
  try {
    await navigator.clipboard.writeText(String(props.question.id))
    toast.success(t('questionItem.idCopied', { id: props.question.id }))
  } catch {
    toast.error(t('questionItem.copyFailed'))
  }
}
</script>

<template>
  <div class="space-y-5 p-4">
    <div class="flex items-start justify-between gap-2">
      <div class="min-w-0 space-y-1">
        <div class="flex items-center gap-1.5 text-footnote text-muted-foreground">
          <button type="button" class="font-id rounded hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" :title="t('questionItem.copyIdTitle', { id: question.id })" @click="copyId">#{{ question.id }}</button>
          <span>·</span>
          <span>{{ typeLabel }}</span>
        </div>
        <div class="flex items-center gap-1.5 text-callout">
          <StatusGlyph v-if="statusGlyph" :kind="statusGlyph" :size="14" />
          <Archive v-else class="size-3.5" aria-hidden="true" />
          {{ t(`questions.statuses.${question.status}`) }}
        </div>
      </div>
      <Spinner v-if="saving" class="size-4 text-muted-foreground" :aria-label="t('common.saving')" />
    </div>

    <Tabs v-model="tab">
      <TabsList class="w-full">
        <TabsTrigger value="properties" class="flex-1">{{ t('questions.inspector.properties') }}</TabsTrigger>
        <TabsTrigger value="content" class="flex-1">{{ t('questions.inspector.content') }}</TabsTrigger>
      </TabsList>
    </Tabs>

    <template v-if="tab === 'content'">
      <QuestionSummary :item="question" />
      <QuestionDetails :item="question" class="border-t border-border-muted pt-4" />
    </template>
    <template v-else>
      <div class="space-y-1.5">
        <div class="text-footnote font-medium text-muted-foreground">{{ t('questions.filters.difficulty') }}</div>
        <ToggleGroup v-model="difficulty" type="single" variant="outline" size="sm" :disabled="!canEdit">
          <ToggleGroupItem v-for="n in 5" :key="n" :value="String(n)" class="w-9 tabular-nums">{{ n }}</ToggleGroupItem>
        </ToggleGroup>
      </div>

      <div class="space-y-1.5">
        <div class="text-footnote font-medium text-muted-foreground">{{ t('questions.filters.status') }}</div>
        <Select v-model="status" :disabled="!canEdit">
          <SelectTrigger size="sm" class="w-full"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem v-for="s in ['draft', 'pending', 'published', 'archived']" :key="s" :value="s">{{ t(`questions.statuses.${s}`) }}</SelectItem>
          </SelectContent>
        </Select>
      </div>

      <div class="space-y-1.5">
        <div class="text-footnote font-medium text-muted-foreground">{{ t('questions.filters.knowledgePoint') }}</div>
        <KnowledgePointSelector v-model="knowledgePointIds" :knowledge-points="knowledgePoints" :disabled="!canEdit" />
      </div>

      <div class="space-y-1.5">
        <div class="text-footnote font-medium text-muted-foreground">{{ t('questions.filters.tags') }}</div>
        <TagFilter v-model="tagIds" :tags="tags" :categories="tagCategories" />
      </div>

      <div class="space-y-1.5">
        <label :for="`inspector-source-${question.id}`" class="text-footnote font-medium text-muted-foreground">{{ t('questions.filters.source') }}</label>
        <Input
          :id="`inspector-source-${question.id}`"
          v-model="sourceDraft"
          :disabled="!canEdit"
          :placeholder="t('questionEditor.sourcePlaceholder')"
          @blur="commitSource"
          @keydown.enter="commitSource"
        />
      </div>

      <p v-if="!canEdit" class="text-footnote text-muted-foreground">{{ t('questions.inspector.readOnly') }}</p>
    </template>

    <Button shape="rect" variant="outline" class="w-full" as-child>
      <NuxtLink :to="`/questions/${question.id}`"><FilePenLine class="size-4" />{{ t('questions.inspector.fullEdit') }}</NuxtLink>
    </Button>
  </div>
</template>
