<script setup lang="ts">
import { BookOpen, RefreshCw, Upload } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Skeleton } from '@/components/ui/skeleton'
import PageHeader from '~/components/PageHeader.vue'
import StatCards from '~/components/dashboard/StatCards.vue'
import ContinueWork from '~/components/dashboard/ContinueWork.vue'
import OnboardingChecklist from '~/components/dashboard/OnboardingChecklist.vue'
import TrendChart from '~/components/dashboard/TrendChart.vue'
import TypeDonut from '~/components/dashboard/TypeDonut.vue'
import QualityCard from '~/components/dashboard/QualityCard.vue'
import KnowledgeCoverage from '~/components/dashboard/KnowledgeCoverage.vue'
import ContributorBoard from '~/components/dashboard/ContributorBoard.vue'
import type { DashboardStats } from '~/types/dashboard'
import type { AIProvider } from '~/types/ai-config'
import { useLocalStorage } from '@vueuse/core'
import { crossedMilestone, dayPeriod } from '@/lib/moments'
import { buildOnboardingSteps, shouldShowOnboardingChecklist } from '@/lib/onboardingGuide'

const { t } = useI18n()
const { $api } = useNuxtApp()
const { currentSubjectId, currentSubject } = useSubjectContext()
const { isAdmin } = usePermissions()
const { checklistDismissed, dismissChecklist, openQuickGuide } = useOnboardingGuide()

const stats = ref<DashboardStats | null>(null)
const aiConfigured = ref(false)
const loading = ref(false)
const error = ref(false)
const refreshKey = ref(0)
let seq = 0

const loadAiStatus = async () => {
  if (!isAdmin.value) {
    aiConfigured.value = true
    return
  }
  try {
    const providers = await $api<AIProvider[]>('/ai-config/providers')
    aiConfigured.value = providers.some((p) => p.is_active && p.models.length > 0)
  } catch {
    // 探测失败时不阻塞概览页
    aiConfigured.value = false
  }
}

const load = async () => {
  const subjectId = currentSubjectId.value
  if (subjectId == null) {
    stats.value = null
    return
  }
  const id = ++seq
  loading.value = true
  error.value = false
  try {
    const [res] = await Promise.all([
      $api<DashboardStats>('/dashboard/stats', { query: { subject_id: subjectId } }),
      loadAiStatus(),
    ])
    if (id === seq) stats.value = res
  } catch {
    if (id === seq) error.value = true
  } finally {
    if (id === seq) loading.value = false
  }
}

const refresh = () => {
  refreshKey.value++
  load()
}

watch(currentSubjectId, () => {
  stats.value = null
  load()
}, { immediate: true })

// 页面被 keepalive 缓存:切回来时静默刷新,保证数字不过期。
let firstActivation = true
onActivated(() => {
  if (firstActivation) {
    firstActivation = false
    return
  }
  refresh()
})

const isEmpty = computed(() => stats.value?.overview.total_questions === 0)

const onboardingSteps = computed(() => {
  if (!stats.value) return []
  return buildOnboardingSteps({
    isAdmin: isAdmin.value,
    overview: stats.value.overview,
    aiConfigured: aiConfigured.value,
  })
})

const showOnboardingChecklist = computed(() =>
  !!stats.value && shouldShowOnboardingChecklist({
    dismissed: checklistDismissed.value,
    steps: onboardingSteps.value,
  }),
)

// A light, time-aware greeting; hidden when the user reduces prompts.
const { user } = useAuth()
const moments = useMoments()
const greeting = computed(() => {
  if (moments.reduced.value) return undefined
  const name = user.value?.full_name || user.value?.username || ''
  return t(`dashboard.greeting.${dayPeriod(new Date().getHours())}`, { name })
})

// Recognize question-count milestones once, the first time the dashboard sees them crossed.
const lastCounts = useLocalStorage<Record<string, number>>('qb-question-counts', {})
watch(stats, (value) => {
  if (!value) return
  const key = String(value.subject_id)
  const current = value.overview.total_questions
  const previous = lastCounts.value[key]
  lastCounts.value = { ...lastCounts.value, [key]: current }
  if (previous === undefined) return
  const milestone = crossedMilestone(previous, current)
  if (milestone) {
    moments.celebrateOnce(`milestone-${key}-${milestone}`, t('moments.milestone.title', { count: milestone }), {
      description: t('moments.milestone.description', { subject: currentSubject.value?.name ?? '' }),
    })
  }
})
</script>

<template>
  <PageHeader :title="t('nav.dashboard')" :description="greeting">
    <template #actions>
      <Button variant="ghost" size="icon" :disabled="loading" :title="t('dashboard.refresh')" :aria-label="t('dashboard.refresh')" @click="refresh">
        <RefreshCw class="size-4" :class="loading ? 'animate-spin' : ''" />
      </Button>
    </template>
  </PageHeader>

  <div class="mx-auto grid w-full max-w-7xl gap-4 p-4 md:p-6">
    <Empty v-if="currentSubjectId == null" class="border">
      <EmptyHeader>
        <EmptyTitle>{{ t('dashboard.noSubject') }}</EmptyTitle>
      </EmptyHeader>
    </Empty>

    <Empty v-else-if="error && !stats" class="border">
      <EmptyHeader>
        <EmptyTitle>{{ t('dashboard.loadFailed') }}</EmptyTitle>
      </EmptyHeader>
      <EmptyContent>
        <Button variant="outline" @click="refresh">{{ t('dashboard.retry') }}</Button>
      </EmptyContent>
    </Empty>

    <template v-else-if="!stats">
      <div class="grid gap-4 sm:grid-cols-3">
        <Skeleton v-for="i in 3" :key="i" class="h-32 rounded-xl" />
      </div>
      <div class="grid gap-4 lg:grid-cols-3">
        <Skeleton class="h-80 rounded-xl lg:col-span-2" />
        <Skeleton class="h-80 rounded-xl" />
      </div>
    </template>

    <template v-else>
      <OnboardingChecklist
        v-if="showOnboardingChecklist"
        :steps="onboardingSteps"
        @dismiss="dismissChecklist"
        @open-guide="openQuickGuide"
      />
      <!-- Pick up unfinished work first; statistics come after. -->
      <ContinueWork :subject-id="stats.subject_id" :refresh-key="refreshKey" />
      <StatCards :overview="stats.overview" />

      <Empty v-if="isEmpty" class="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><BookOpen /></EmptyMedia>
          <EmptyTitle>{{ t('dashboard.empty.title') }}</EmptyTitle>
          <EmptyDescription>{{ t('dashboard.empty.description') }}</EmptyDescription>
        </EmptyHeader>
        <EmptyContent class="flex-row justify-center gap-2">
          <Button as-child>
            <NuxtLink to="/imports?new=1"><Upload class="size-4" />{{ t('imports.new') }}</NuxtLink>
          </Button>
          <Button variant="outline" as-child>
            <NuxtLink to="/questions">{{ t('nav.questionBank') }}</NuxtLink>
          </Button>
        </EmptyContent>
      </Empty>

      <template v-else>
        <div class="grid gap-4 lg:grid-cols-3">
          <TrendChart class="lg:col-span-2" :trend="stats.trend" />
          <TypeDonut :items="stats.distribution.q_type" :total="stats.overview.total_questions" />
        </div>
        <div class="grid gap-4 lg:grid-cols-2">
          <QualityCard :distribution="stats.distribution" :total="stats.overview.total_questions" />
          <KnowledgeCoverage :coverage="stats.knowledge_coverage" />
        </div>
      </template>

      <ContributorBoard :subject-id="stats.subject_id" :refresh-key="refreshKey" />
    </template>
  </div>
</template>
