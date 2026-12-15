<script setup lang="ts">
import type { Component } from 'vue'
import { BookOpen, Clock, FolderKanban, Layers } from '@lucide/vue'
import { formatNumber } from '@/lib/locale'
import type { HomeOverview } from '~/types/dashboard'

// 首页第二屏：4 张跨题库个人资产 KPI 卡片。
const props = defineProps<{
  overview: HomeOverview
  hasCollaboration: boolean
}>()
const { t } = useI18n()
const NuxtLink = resolveComponent('NuxtLink')

interface StatCard {
  key: string
  label: string
  value: number
  hint?: string
  icon: Component
  to?: string
  tone: string
}

const cards = computed<StatCard[]>(() => {
  const o = props.overview
  const pendingTotal = o.pending_review_questions + o.actionable_imports

  return [
    {
      key: 'questions',
      label: t('dashboard.overview.totalQuestions'),
      value: o.total_questions,
      hint: t('dashboard.overview.newAndMine', {
        added: formatNumber(o.new_questions_7d),
        mine: formatNumber(o.my_created_30d),
      }),
      icon: BookOpen,
      to: o.accessible_banks > 0 ? '/questions' : undefined,
      tone: 'text-tint-soft-foreground bg-tint-soft',
    },
    {
      key: 'pending',
      label: t('dashboard.overview.todoForMe'),
      value: pendingTotal,
      hint: t('dashboard.overview.todoBreakdown', {
        questions: formatNumber(o.pending_review_questions),
        imports: formatNumber(o.actionable_imports),
      }),
      icon: Clock,
      to: o.actionable_imports > 0 ? '/imports' : (o.accessible_banks > 0 ? '/questions?status=pending' : undefined),
      tone: pendingTotal > 0 ? 'text-warning bg-warning-soft' : 'text-success bg-success-soft',
    },
    {
      key: 'compositions',
      label: t('dashboard.overview.compositions'),
      value: o.compositions_total,
      hint: props.hasCollaboration
        ? t('dashboard.overview.compositionsBreakdown', {
            personal: formatNumber(o.compositions_personal),
            collab: formatNumber(o.compositions_collab),
          })
        : t('dashboard.overview.finalizedRecent', { count: formatNumber(o.my_finalized_30d) }),
      icon: Layers,
      to: '/compositions/me',
      tone: 'text-info bg-info-soft',
    },
    {
      key: 'banks',
      label: t('dashboard.overview.accessibleBanks'),
      value: o.accessible_banks,
      hint: props.hasCollaboration
        ? t('dashboard.overview.teamsCount', { count: formatNumber(o.team_count) })
        : t('dashboard.overview.reviewedRecent', { count: formatNumber(o.my_reviewed_30d) }),
      icon: FolderKanban,
      to: o.accessible_banks > 0 ? '/questions' : '/settings/subject',
      tone: 'text-muted-foreground bg-muted',
    },
  ]
})
</script>

<template>
  <div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
    <component
      :is="card.to ? NuxtLink : 'div'"
      v-for="card in cards"
      :key="card.key"
      :to="card.to"
      class="bg-card text-card-foreground flex flex-col gap-3 rounded-xl border p-5 transition-colors"
      :class="card.to ? 'hover:border-primary/40' : ''"
    >
      <div class="flex items-center justify-between">
        <span class="text-muted-foreground text-callout">{{ card.label }}</span>
        <span class="flex size-8 items-center justify-center rounded-lg" :class="card.tone">
          <component :is="card.icon" class="size-4" />
        </span>
      </div>
      <div class="text-3xl font-semibold tabular-nums tracking-tight">{{ formatNumber(card.value) }}</div>
      <div v-if="card.hint" class="text-muted-foreground text-footnote">{{ card.hint }}</div>
    </component>
  </div>
</template>
