<script setup lang="ts">
import { ArrowRight, FileText, Inbox, RefreshCw, ShieldAlert } from '@lucide/vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import { formatNumber } from '@/lib/locale'
import { formatRelativeTime } from '@/lib/utils'
import type { StatusKind } from '@/lib/status'
import type { HomeAttention, HomeCompositionItem, HomeImportItem } from '~/types/dashboard'

// 首页第一屏：跨题库“继续工作”区块（待处理导入、最近编辑组稿及同步/受限提醒）。
const props = defineProps<{
  imports: HomeImportItem[]
  importTotal: number
  compositions: HomeCompositionItem[]
  attention: HomeAttention
  hasCollaboration: boolean
}>()

const { t } = useI18n()

const importGlyphKind = (status: string): StatusKind => {
  if (status === 'failed') return 'failed'
  return 'attention'
}

const importStatusLabel = (item: HomeImportItem): string => {
  if (item.status === 'paused') return t('dashboard.continue.statusPaused')
  if (item.status === 'failed') return t('dashboard.continue.statusFailed')
  return t('dashboard.continue.statusReviewReady')
}

const compositionPath = (item: Pick<HomeCompositionItem, 'id' | 'owner_type'>) =>
  `/compositions/${item.owner_type === 'team' ? 'shared' : 'personal'}/${item.id}`

const ownerBadgeText = (item: HomeCompositionItem): string | null => {
  if (!props.hasCollaboration) return null
  if (item.owner_kind === 'me') return t('dashboard.continue.ownerPersonal')
  if (item.owner_kind === 'team') return item.owner_label || t('dashboard.continue.ownerTeam')
  return item.owner_label
    ? t('dashboard.continue.ownerSharedBy', { name: item.owner_label })
    : t('dashboard.continue.ownerShared')
}

const hasAlerts = computed(
  () => props.attention.outdated_compositions_total > 0 || props.attention.restricted_compositions_total > 0,
)
</script>

<template>
  <div class="grid gap-4">
    <div class="grid gap-4 lg:grid-cols-2">
      <!-- 左卡：跨题库待审核 / 暂停 / 失败导入 -->
      <section class="rounded-xl border bg-card">
        <header class="flex items-center justify-between gap-2 px-4 pt-4 pb-2">
          <h2 class="text-headline">{{ t('dashboard.continue.reviewTitle') }}</h2>
          <NuxtLink to="/imports" class="inline-flex items-center gap-1 text-callout text-tint hover:underline">
            {{ t('dashboard.continue.openQueue') }}<ArrowRight class="size-3.5" />
          </NuxtLink>
        </header>
        <ul v-if="imports.length" class="divide-y divide-border-muted pb-2">
          <li v-for="task in imports" :key="task.id">
            <NuxtLink :to="`/imports/${task.id}`" class="flex items-center gap-3 px-4 py-2.5 hover:bg-muted/60">
              <StatusGlyph :kind="importGlyphKind(task.status)" :size="14" />
              <div class="min-w-0 flex-1">
                <div class="truncate text-body">{{ task.original_filename }}</div>
                <div class="truncate text-footnote text-muted-foreground">
                  {{ importStatusLabel(task) }}<template v-if="task.subject_name"> · {{ task.subject_name }}</template>
                </div>
              </div>
              <span v-if="task.updated_at" class="shrink-0 text-footnote text-muted-foreground">
                {{ formatRelativeTime(task.updated_at) }}
              </span>
            </NuxtLink>
          </li>
          <li v-if="importTotal > imports.length" class="px-4 pt-2 text-footnote text-muted-foreground">
            {{ t('dashboard.continue.moreReviews', { count: formatNumber(importTotal - imports.length) }) }}
          </li>
        </ul>
        <p v-else class="flex items-center gap-2 px-4 pt-1 pb-4 text-callout text-muted-foreground">
          <Inbox class="size-4" aria-hidden="true" />{{ t('dashboard.continue.noReviews') }}
        </p>
      </section>

      <!-- 右卡：跨归属最近编辑组稿 -->
      <section class="rounded-xl border bg-card">
        <header class="flex items-center justify-between gap-2 px-4 pt-4 pb-2">
          <h2 class="text-headline">{{ t('dashboard.continue.papersTitle') }}</h2>
          <NuxtLink to="/compositions/me" class="inline-flex items-center gap-1 text-callout text-tint hover:underline">
            {{ t('dashboard.continue.allPapers') }}<ArrowRight class="size-3.5" />
          </NuxtLink>
        </header>
        <ul v-if="compositions.length" class="divide-y divide-border-muted pb-2">
          <li v-for="paper in compositions" :key="paper.id">
            <NuxtLink :to="compositionPath(paper)" class="flex items-center gap-3 px-4 py-2.5 hover:bg-muted/60">
              <FileText class="size-4 shrink-0 text-tint/80" aria-hidden="true" />
              <div class="min-w-0 flex-1">
                <div class="truncate text-body">{{ paper.title }}</div>
                <div
                  v-if="ownerBadgeText(paper) || paper.outdated_count > 0 || paper.has_restricted_sources"
                  class="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-footnote text-muted-foreground"
                >
                  <span v-if="ownerBadgeText(paper)">{{ ownerBadgeText(paper) }}</span>
                  <span v-if="paper.outdated_count > 0" class="text-info">
                    {{ t('dashboard.continue.outdatedBadge', { count: formatNumber(paper.outdated_count) }) }}
                  </span>
                  <span v-if="paper.has_restricted_sources" class="text-warning">
                    {{ t('dashboard.continue.restrictedBadge') }}
                  </span>
                </div>
              </div>
              <span v-if="paper.updated_at" class="shrink-0 text-footnote text-muted-foreground">
                {{ formatRelativeTime(paper.updated_at) }}
              </span>
            </NuxtLink>
          </li>
        </ul>
        <p v-else class="flex items-center gap-2 px-4 pt-1 pb-4 text-callout text-muted-foreground">
          <FileText class="size-4" aria-hidden="true" />{{ t('dashboard.continue.noPapers') }}
        </p>
      </section>
    </div>

    <!-- 组稿同步与受限来源提醒（仅存在时展示，零噪音） -->
    <section v-if="hasAlerts" class="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-xl border bg-card px-4 py-3 text-callout">
      <div v-if="attention.outdated_compositions_total > 0" class="flex flex-wrap items-center gap-2">
        <RefreshCw class="size-4 shrink-0 text-info" aria-hidden="true" />
        <span class="text-muted-foreground">
          {{ t('dashboard.attention.outdatedSummary', { count: formatNumber(attention.outdated_compositions_total) }) }}
        </span>
        <NuxtLink
          v-for="item in attention.outdated_compositions.slice(0, 3)"
          :key="`outdated-${item.id}`"
          :to="compositionPath(item)"
          class="text-tint hover:underline"
        >
          {{ item.title }}
        </NuxtLink>
      </div>
      <div v-if="attention.restricted_compositions_total > 0" class="flex flex-wrap items-center gap-2">
        <ShieldAlert class="size-4 shrink-0 text-warning" aria-hidden="true" />
        <span class="text-muted-foreground">
          {{ t('dashboard.attention.restrictedSummary', { count: formatNumber(attention.restricted_compositions_total) }) }}
        </span>
        <NuxtLink
          v-for="item in attention.restricted_compositions.slice(0, 3)"
          :key="`restricted-${item.id}`"
          :to="compositionPath(item)"
          class="text-tint hover:underline"
        >
          {{ item.title }}
        </NuxtLink>
      </div>
    </section>
  </div>
</template>
