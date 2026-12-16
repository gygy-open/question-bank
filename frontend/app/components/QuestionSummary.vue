<script setup lang="ts">
import { Archive, Lock } from '@lucide/vue'
import { useResizeObserver } from '@vueuse/core'
import StatusGlyph from '@/components/StatusGlyph.vue'
import RichContent from '@/components/rich-editor/RichContent.vue'
import { questionStatusKind } from '@/lib/status'
import { questionTypeLabelKey } from '@/lib/answerFormat'
import { hasOptionPool, type ImportDraft } from '@/lib/questionModel'
import { optionColumns } from '@/lib/optionLayout'
import type { KnowledgePoint, Question } from '@/types'

// Read-only question summary: the stem leads, options follow, everything else is one quiet meta line.
const props = withDefaults(defineProps<{
  item: Question | ImportDraft
  /** Clamp long stems to a few lines (list rows); the full text lives in the inspector / editor. */
  clamp?: boolean
  /** Resolves `knowledge_point_ids` for unsaved drafts. */
  allKnowledgePoints?: KnowledgePoint[]
  /** The caller shows difficulty, status and visibility itself (list rows' trailing column). */
  trailingStatus?: boolean
  /** 隐藏底部元信息行（如在检查器中，属性区已展示题型/难度/状态/知识点/标签，避免重复）。 */
  hideMeta?: boolean
}>(), { clamp: false, allKnowledgePoints: () => [], trailingStatus: false, hideMeta: false })

const { t } = useI18n()
const MAX_CHIPS = 3

const saved = computed(() => ('created_at' in props.item ? props.item as Question : null))
const typeLabel = computed(() => {
  const key = questionTypeLabelKey(props.item.q_type)
  return key ? t(key) : props.item.q_type
})
const statusKind = computed(() => questionStatusKind(saved.value?.status))
const statusLabel = computed(() => {
  const q = saved.value
  if (!q?.status) return ''
  const required = q.subject?.required_review_count ?? 0
  if (q.status === 'pending' && required > 1) {
    return t('questions.statuses.pendingProgress', { count: q.review_count || 0, required })
  }
  return t(`questions.statuses.${q.status}`)
})

const knowledgePointNames = computed<string[]>(() => {
  if (saved.value) return (saved.value.knowledge_points ?? []).map(kp => kp.name)
  const ids = (props.item as ImportDraft).knowledge_point_ids ?? []
  return ids.map(id => props.allKnowledgePoints.find(kp => kp.id === id)?.name ?? `#${id}`)
})
const tags = computed(() => saved.value?.tags ?? [])
// Some tags carry invalid colors (the old default was "#grey"); show those as neutral dots.
const tagColor = (color?: string | null) =>
  color && (typeof CSS === 'undefined' || CSS.supports('color', color)) ? color : 'var(--muted-foreground)'
const options = computed(() => (hasOptionPool(props.item.q_type) ? props.item.options ?? [] : []))
// Column count by option length; container queries keep narrow hosts (inspector) to fewer columns.
const optionGrid = computed(() => ({
  4: 'grid-cols-2 @md:grid-cols-4',
  2: 'grid-cols-1 @md:grid-cols-2',
  1: 'grid-cols-1',
})[optionColumns(options.value.map(o => o.content))])

// Fade the clamped stem only when it actually overflows.
const stemEl = ref<HTMLElement | null>(null)
const overflowing = ref(false)
useResizeObserver(stemEl, () => {
  const el = stemEl.value
  overflowing.value = !!el && props.clamp && el.scrollHeight > el.clientHeight + 1
})
</script>

<template>
  <div class="@container min-w-0 space-y-2.5">
    <div
      ref="stemEl"
      class="max-w-3xl text-body leading-relaxed [&_.prose]:max-w-none [&_.prose_p]:my-1 [&_.rich-content>div>:first-child]:mt-0 [&_.rich-content>div>:last-child]:mb-0"
      :class="[clamp && 'max-h-[4.75rem] overflow-hidden', overflowing && 'qb-fade-bottom']"
    >
      <RichContent :content="item.content" :empty-text="t('questionItem.emptyContent')" />
    </div>

    <div v-if="options.length" class="grid max-w-3xl gap-x-6 gap-y-1.5" :class="optionGrid">
      <div v-for="opt in options" :key="opt.id" class="flex min-w-0 items-baseline gap-1.5 text-callout">
        <span class="shrink-0 font-medium text-muted-foreground">{{ opt.label }}.</span>
        <div class="min-w-0 text-foreground/85 [&_.prose]:my-0 [&_.prose]:text-callout [&_.prose]:leading-normal [&_.prose_p]:my-0">
          <RichContent :content="opt.content" />
        </div>
      </div>
    </div>

    <div v-if="!hideMeta" class="flex flex-wrap items-center gap-x-2 gap-y-1 text-footnote text-muted-foreground">
      <span>{{ typeLabel }}</span>
      <template v-if="!trailingStatus">
        <span aria-hidden="true">·</span>
        <!-- 直接展示“难度 N”文字，不叠加信号条图标，减少视觉噪音 -->
        <span>{{ t('questionItem.difficultyValue', { level: item.difficulty }) }}</span>
      </template>
      <template v-if="saved?.status && !trailingStatus">
        <span aria-hidden="true">·</span>
        <span class="inline-flex items-center gap-1">
          <StatusGlyph v-if="statusKind" :kind="statusKind" :size="12" />
          <Archive v-else class="size-3" aria-hidden="true" />
          {{ statusLabel }}
        </span>
      </template>
      <span
        v-if="saved?.visibility === 'private' && !trailingStatus"
        class="inline-flex"
        role="img"
        :aria-label="t('questionItem.private')"
        :title="t('questionItem.private')"
      ><Lock class="size-3" aria-hidden="true" /></span>
      <template v-if="saved?.stimulus_id != null">
        <span aria-hidden="true">·</span>
        <NuxtLink
          :to="`/materials/${saved.stimulus_id}/edit?focus=${saved.id}`"
          class="text-tint hover:underline"
          @click.stop
        >{{ t('questionItem.materialLink', { id: saved.stimulus_id }) }}</NuxtLink>
      </template>
      <template v-if="knowledgePointNames.length">
        <span aria-hidden="true">·</span>
        <span class="min-w-0 truncate" :title="knowledgePointNames.join('、')">
          {{ knowledgePointNames.slice(0, MAX_CHIPS).join('、') }}<template v-if="knowledgePointNames.length > MAX_CHIPS"> +{{ knowledgePointNames.length - MAX_CHIPS }}</template>
        </span>
      </template>
      <template v-else-if="!saved">
        <span aria-hidden="true">·</span>
        <span class="text-warning">{{ t('questionItem.noKnowledgePoint') }}</span>
      </template>
      <template v-if="tags.length">
        <span aria-hidden="true">·</span>
        <span v-for="tag in tags.slice(0, MAX_CHIPS)" :key="tag.id" class="inline-flex items-center gap-1">
          <span class="size-2 shrink-0 rounded-full" :style="{ backgroundColor: tagColor(tag.color) }" aria-hidden="true" />{{ tag.name }}
        </span>
        <span v-if="tags.length > MAX_CHIPS" :title="tags.map(tag => tag.name).join('、')">+{{ tags.length - MAX_CHIPS }}</span>
      </template>
      <slot name="meta" />
    </div>
  </div>
</template>
