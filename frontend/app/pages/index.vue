<script setup lang="ts">
import { BookOpen, RefreshCw, Upload } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Skeleton } from '@/components/ui/skeleton'
import PageHeader from '~/components/PageHeader.vue'
import StatCards from '~/components/dashboard/StatCards.vue'
import ContinueWork from '~/components/dashboard/ContinueWork.vue'
import OnboardingChecklist from '~/components/dashboard/OnboardingChecklist.vue'
import BankOverviewCard from '~/components/dashboard/BankOverviewCard.vue'
import TrendChart from '~/components/dashboard/TrendChart.vue'
import CollabFeedCard from '~/components/dashboard/CollabFeedCard.vue'
import type { DashboardHome, HomeTrendScope } from '~/types/dashboard'
import type { AIProvider } from '~/types/ai-config'
import { useLocalStorage } from '@vueuse/core'
import { crossedMilestone, dayPeriod } from '@/lib/moments'
import { buildOnboardingSteps, shouldShowOnboardingChecklist } from '@/lib/onboardingGuide'

// 首页定位为跨题库个人工作台，不依赖侧边栏的当前题库上下文。
const { t } = useI18n()
const { $api } = useNuxtApp()
const { isAdmin } = usePermissions()
const { checklistDismissed, dismissChecklist, openQuickGuide } = useOnboardingGuide()

const home = ref<DashboardHome | null>(null)
const trendScope = ref<HomeTrendScope>('all')
const aiConfigured = ref(false)
const loading = ref(false)
const error = ref(false)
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
  const id = ++seq
  loading.value = true
  error.value = false
  try {
    const [res] = await Promise.all([
      $api<DashboardHome>('/dashboard/home', { query: { trend_scope: trendScope.value } }),
      loadAiStatus(),
    ])
    if (id === seq) home.value = res
  } catch {
    if (id === seq) error.value = true
  } finally {
    if (id === seq) loading.value = false
  }
}

const refresh = () => {
  load()
}

watch(trendScope, () => {
  load()
})

onMounted(() => {
  load()
})

// 页面被 keepalive 缓存：切回来时静默刷新，保证数字不过期。
let firstActivation = true
onActivated(() => {
  if (firstActivation) {
    firstActivation = false
    return
  }
  refresh()
})

const hasNoQuestions = computed(() => (home.value?.overview.total_questions ?? 0) === 0)

const onboardingSteps = computed(() => {
  if (!home.value) return []
  return buildOnboardingSteps({
    isAdmin: isAdmin.value,
    overview: home.value.overview,
    aiConfigured: aiConfigured.value,
  })
})

const showOnboardingChecklist = computed(() =>
  !!home.value && shouldShowOnboardingChecklist({
    dismissed: checklistDismissed.value,
    steps: onboardingSteps.value,
  }),
)

// 随时间变化的轻量问候语；用户开启“减少动效/提示”时隐藏。
const { user } = useAuth()
const moments = useMoments()
const greeting = computed(() => {
  if (moments.reduced.value) return undefined
  const name = user.value?.full_name || user.value?.username || ''
  return t(`dashboard.greeting.${dayPeriod(new Date().getHours())}`, { name })
})

// 跨题库题量里程碑庆祝（按全局维度记录，避免绑定单个题库名）。
const lastCounts = useLocalStorage<Record<string, number>>('qb-question-counts', {})
watch(home, (value) => {
  if (!value) return
  const key = 'global'
  const current = value.overview.total_questions
  const previous = lastCounts.value[key]
  lastCounts.value = { ...lastCounts.value, [key]: current }
  if (previous === undefined) return
  const milestone = crossedMilestone(previous, current)
  if (milestone) {
    moments.celebrateOnce(`milestone-${key}-${milestone}`, t('moments.milestone.title', { count: milestone }), {
      description: t('dashboard.milestoneGlobalDescription'),
    })
  }
})
</script>

<template>
  <PageHeader :title="t('nav.dashboard')" :description="greeting">
    <template #actions>
      <Button
        variant="ghost"
        size="icon"
        :disabled="loading"
        :title="t('dashboard.refresh')"
        :aria-label="t('dashboard.refresh')"
        @click="refresh"
      >
        <RefreshCw class="size-4" :class="loading ? 'animate-spin' : ''" />
      </Button>
    </template>
  </PageHeader>

  <div class="mx-auto grid w-full max-w-7xl gap-4 p-4 md:p-6">
    <Empty v-if="error && !home" class="border">
      <EmptyHeader>
        <EmptyTitle>{{ t('dashboard.loadFailed') }}</EmptyTitle>
      </EmptyHeader>
      <EmptyContent>
        <Button variant="outline" @click="refresh">{{ t('dashboard.retry') }}</Button>
      </EmptyContent>
    </Empty>

    <template v-else-if="!home">
      <div class="grid gap-4 lg:grid-cols-2">
        <Skeleton v-for="i in 2" :key="i" class="h-44 rounded-xl" />
      </div>
      <div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Skeleton v-for="i in 4" :key="i" class="h-28 rounded-xl" />
      </div>
      <div class="grid gap-4 lg:grid-cols-5">
        <Skeleton class="h-72 rounded-xl lg:col-span-3" />
        <Skeleton class="h-72 rounded-xl lg:col-span-2" />
      </div>
    </template>

    <template v-else>
      <OnboardingChecklist
        v-if="showOnboardingChecklist"
        :steps="onboardingSteps"
        @dismiss="dismissChecklist"
        @open-guide="openQuickGuide"
      />

      <!-- 第一屏：立刻继续手头工作（跨题库导入 + 跨归属组稿 + 同步/受限提醒） -->
      <ContinueWork
        :imports="home.recent_imports"
        :import-total="home.import_attention_total"
        :compositions="home.recent_compositions"
        :attention="home.attention"
        :has-collaboration="home.has_collaboration"
      />

      <!-- 第二屏：4 张跨题库个人资产 KPI 卡片 -->
      <StatCards :overview="home.overview" :has-collaboration="home.has_collaboration" />

      <!-- 无题时的引导空状态（仍允许上方查看个人/共享组稿） -->
      <Empty v-if="hasNoQuestions && home.banks.length > 0" class="border">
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

      <!-- 第三屏：分库健康度概览 + 跨题库 30 天录入趋势 -->
      <div v-else class="grid gap-4 lg:grid-cols-5">
        <BankOverviewCard
          class="lg:col-span-3"
          :banks="home.banks"
          :has-collaboration="home.has_collaboration"
        />
        <TrendChart
          class="lg:col-span-2"
          :trend="home.trend"
          v-model:scope="trendScope"
          :show-scope-switch="home.has_collaboration"
        />
      </div>

      <!-- 多人协作模式下展示团队与共享动态，单人模式隐藏 -->
      <CollabFeedCard v-if="home.has_collaboration" :items="home.collab_feed" />
    </template>
  </div>
</template>
