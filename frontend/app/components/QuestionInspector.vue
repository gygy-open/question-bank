<script setup lang="ts">
import { toast } from 'vue-sonner'
import { useLocalStorage } from '@vueuse/core'
import { Archive, ChevronRight, FilePenLine } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Spinner } from '@/components/ui/spinner'
import KnowledgePointSelector from '~/components/KnowledgePointSelector.vue'
import TagFilter from '~/components/TagFilter.vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import QuestionSummary from '~/components/QuestionSummary.vue'
import QuestionDetails from '~/components/QuestionDetails.vue'
import { getApiErrorDetail } from '@/lib/apiErrors'
import { questionStatusKind } from '@/lib/status'
import type { KnowledgePoint, Question, Tag, TagCategory } from '~/types'

// 单题检查器：采用单栏纵向可折叠分区，同时呈现快捷属性编辑与答案解析，避免双 Tab 来回切换。
// 属性修改立即调用 API 保存。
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

// 持久化各分区的展开/折叠状态，方便用户按个人习惯保留常用视图。
// 默认展开「属性」与「答案与解析」，折叠「完整题干」（列表行已展示）与「记录」（低频审计信息）。
const sectionsOpen = useLocalStorage('qb-question-inspector-sections', {
  properties: true,
  details: true,
  stem: false,
  audit: false,
})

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
  <div class="flex flex-col">
    <!-- 吸顶头部：展示题号、题型、状态与「完整编辑」入口，滚动长解析时无需回到底部即可进入编辑 -->
    <div class="sticky top-0 z-10 flex items-center justify-between gap-2 border-b border-border/60 bg-background/95 px-4 py-3 backdrop-blur-xs">
      <div class="min-w-0 space-y-0.5">
        <div class="flex items-center gap-1.5 text-footnote text-muted-foreground">
          <button
            type="button"
            class="font-id rounded hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            :title="t('questionItem.copyIdTitle', { id: question.id })"
            @click="copyId"
          >#{{ question.id }}</button>
          <span aria-hidden="true">·</span>
          <span class="truncate">{{ typeLabel }}</span>
        </div>
        <div class="flex items-center gap-1.5 text-callout">
          <StatusGlyph v-if="statusGlyph" :kind="statusGlyph" :size="14" />
          <Archive v-else class="size-3.5" aria-hidden="true" />
          <span>{{ t(`questions.statuses.${question.status}`) }}</span>
          <Spinner v-if="saving" class="ml-1 size-3.5 text-muted-foreground" :aria-label="t('common.saving')" />
        </div>
      </div>
      <Button variant="outline" size="sm" class="shrink-0" as-child>
        <NuxtLink :to="`/questions/${question.id}`">
          <FilePenLine class="size-3.5" aria-hidden="true" />
          {{ t('questions.inspector.fullEdit') }}
        </NuxtLink>
      </Button>
    </div>

    <div class="divide-y divide-border-muted">
      <!-- 分区 1：属性（紧凑两列键值布局，放在上方保证键盘切题时控件位置固定不跳动） -->
      <Collapsible v-model:open="sectionsOpen.properties" class="px-4 py-3">
        <CollapsibleTrigger as-child>
          <button
            type="button"
            class="group flex min-h-7 w-full items-center gap-1.5 rounded text-left text-footnote font-medium text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <ChevronRight class="size-3.5 shrink-0 transition-transform group-data-[state=open]:rotate-90" aria-hidden="true" />
            <span>{{ t('questions.inspector.properties') }}</span>
          </button>
        </CollapsibleTrigger>
        <CollapsibleContent class="pt-2.5">
          <div class="space-y-2.5">
            <div class="flex items-center gap-2">
              <span class="w-12 shrink-0 text-footnote text-muted-foreground">{{ t('questions.filters.difficulty') }}</span>
              <ToggleGroup v-model="difficulty" type="single" variant="outline" size="sm" class="flex-1" :disabled="!canEdit">
                <ToggleGroupItem v-for="n in 5" :key="n" :value="String(n)" class="flex-1 px-0 tabular-nums">{{ n }}</ToggleGroupItem>
              </ToggleGroup>
            </div>

            <div class="flex items-center gap-2">
              <span class="w-12 shrink-0 text-footnote text-muted-foreground">{{ t('questions.filters.status') }}</span>
              <div class="min-w-0 flex-1">
                <Select v-model="status" :disabled="!canEdit">
                  <SelectTrigger size="sm" class="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem v-for="s in ['draft', 'pending', 'published', 'archived']" :key="s" :value="s">{{ t(`questions.statuses.${s}`) }}</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div class="flex items-start gap-2">
              <span class="w-12 shrink-0 pt-2 text-footnote text-muted-foreground">{{ t('questions.filters.knowledgePoint') }}</span>
              <div class="min-w-0 flex-1">
                <KnowledgePointSelector v-model="knowledgePointIds" :knowledge-points="knowledgePoints" :disabled="!canEdit" />
              </div>
            </div>

            <div class="flex items-center gap-2">
              <span class="w-12 shrink-0 text-footnote text-muted-foreground">{{ t('questions.filters.tags') }}</span>
              <div class="min-w-0 flex-1">
                <TagFilter v-model="tagIds" :tags="tags" :categories="tagCategories" />
              </div>
            </div>

            <div class="flex items-center gap-2">
              <label :for="`inspector-source-${question.id}`" class="w-12 shrink-0 text-footnote text-muted-foreground">{{ t('questions.filters.source') }}</label>
              <Input
                :id="`inspector-source-${question.id}`"
                v-model="sourceDraft"
                class="h-8 min-w-0 flex-1"
                :disabled="!canEdit"
                :placeholder="t('questionEditor.sourcePlaceholder')"
                @blur="commitSource"
                @keydown.enter="commitSource"
              />
            </div>

            <p v-if="!canEdit" class="text-footnote text-muted-foreground">{{ t('questions.inspector.readOnly') }}</p>
          </div>
        </CollapsibleContent>
      </Collapsible>

      <!-- 分区 2：答案与解析（列表行未展示的核心内容，默认展开与属性同屏可见） -->
      <Collapsible v-model:open="sectionsOpen.details" class="px-4 py-3">
        <CollapsibleTrigger as-child>
          <button
            type="button"
            class="group flex min-h-7 w-full items-center gap-1.5 rounded text-left text-footnote font-medium text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <ChevronRight class="size-3.5 shrink-0 transition-transform group-data-[state=open]:rotate-90" aria-hidden="true" />
            <span>{{ t('questions.inspector.answerAndAnalysis') }}</span>
          </button>
        </CollapsibleTrigger>
        <CollapsibleContent class="pt-2.5">
          <QuestionDetails :item="question" part="body" />
        </CollapsibleContent>
      </Collapsible>

      <!-- 分区 3：完整题干与选项（默认折叠，仅在列表截断时按需展开查看；隐藏重复元信息行） -->
      <Collapsible v-model:open="sectionsOpen.stem" class="px-4 py-3">
        <CollapsibleTrigger as-child>
          <button
            type="button"
            class="group flex min-h-7 w-full items-center gap-1.5 rounded text-left text-footnote font-medium text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <ChevronRight class="size-3.5 shrink-0 transition-transform group-data-[state=open]:rotate-90" aria-hidden="true" />
            <span>{{ t('questions.inspector.fullStem') }}</span>
          </button>
        </CollapsibleTrigger>
        <CollapsibleContent class="pt-2.5">
          <QuestionSummary :item="question" hide-meta />
        </CollapsibleContent>
      </Collapsible>

      <!-- 分区 4：创建与审核记录（低频审计信息默认折叠，隐藏与属性区重复的来源行） -->
      <Collapsible v-model:open="sectionsOpen.audit" class="px-4 py-3">
        <CollapsibleTrigger as-child>
          <button
            type="button"
            class="group flex min-h-7 w-full items-center gap-1.5 rounded text-left text-footnote font-medium text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <ChevronRight class="size-3.5 shrink-0 transition-transform group-data-[state=open]:rotate-90" aria-hidden="true" />
            <span>{{ t('questions.inspector.records') }}</span>
          </button>
        </CollapsibleTrigger>
        <CollapsibleContent class="pt-2.5">
          <QuestionDetails :item="question" part="audit" :show-source="false" />
        </CollapsibleContent>
      </Collapsible>
    </div>
  </div>
</template>
