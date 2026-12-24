<script setup lang="ts">
// 学生个人学情面板:跨场次实时聚合(全部条目计入,不受错题本设置影响)。
// 展示:知识点薄弱排行(累计 / 最近一次得分率)、成绩走势、按题型得分率、解答题(如作文)逐次得分曲线。
import { ref, watch, onActivated, onMounted } from 'vue'
import { AlertTriangle, ChevronRight, Loader2 } from '@lucide/vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { questionTypeDisplayLabel } from '@/lib/answerFormat'
import { ASSESSMENT_PURPOSES } from '@/lib/assessments'
import { formatDate } from '@/lib/locale'
import type { AssessmentPurpose, ProfileKnowledgePoint, StudentLearningProfile } from '@/types/assessment'

const props = defineProps<{
  studentId: number
  /** 题库筛选(与错题本共用);null 表示全部题库。 */
  subjectId: number | null
}>()
/** 点击有失分的知识点:由页面切到错题本并按该知识点筛选。 */
const emit = defineEmits<{ selectKnowledgePoint: [kp: ProfileKnowledgePoint] }>()

const { t } = useI18n()
const api = useAssessments()

const ALL = '__all__'
const purposeFilter = ref<AssessmentPurpose | typeof ALL>(ALL)
const profile = ref<StudentLearningProfile | null>(null)
const loading = ref(false)
const error = ref(false)

async function load() {
  loading.value = true
  error.value = false
  try {
    profile.value = await api.getStudentLearningProfile(props.studentId, {
      subjectId: props.subjectId,
      purpose: purposeFilter.value === ALL ? null : purposeFilter.value,
    })
  } catch {
    error.value = true
  } finally {
    loading.value = false
  }
}

onMounted(load)
// 页面被 KeepAlive 缓存:录分后再回来时刷新;首次挂载也会触发 activated,已在加载则跳过
onActivated(() => {
  if (!loading.value) void load()
})
watch(() => [props.studentId, props.subjectId, purposeFilter.value], load)

function percent(v: string | null | undefined): string {
  if (v == null) return '—'
  const num = Number(v)
  return Number.isNaN(num) ? v : `${(num * 100).toFixed(0)}%`
}

/** 有失分才可能有错题;满分的知识点不提供跳转。 */
function hasLostScore(kp: ProfileKnowledgePoint): boolean {
  return kp.score_rate != null && Number(kp.score_rate) < 1
}

function barWidth(v: string | null | undefined): string {
  const num = v == null ? 0 : Number(v)
  return `${Math.max(0, Math.min(100, Math.round((Number.isNaN(num) ? 0 : num) * 100)))}%`
}

function barClass(v: string | null | undefined): string {
  if (v == null) return 'bg-muted-foreground/30'
  const num = Number(v)
  if (num < 0.6) return 'bg-destructive'
  if (num < 0.8) return 'bg-warning'
  return 'bg-success'
}

</script>

<template>
  <div class="flex flex-col gap-4">
    <div class="flex flex-wrap items-center gap-2">
      <Select v-model="purposeFilter">
        <SelectTrigger class="w-[150px]">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem :value="ALL">{{ t('studentProfile.allPurposes') }}</SelectItem>
          <SelectItem v-for="p in ASSESSMENT_PURPOSES" :key="p" :value="p">{{ t(`assessments.purpose.${p}`) }}</SelectItem>
        </SelectContent>
      </Select>
      <p class="text-xs text-muted-foreground">{{ t('studentProfile.hint') }}</p>
    </div>

    <div v-if="loading" class="flex justify-center py-16">
      <Loader2 class="h-6 w-6 animate-spin text-muted-foreground" />
    </div>

    <div v-else-if="error" class="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted-foreground">
      <AlertTriangle class="h-5 w-5 text-warning" />
      <span>{{ t('studentProfile.loadFailed') }}</span>
      <Button size="sm" variant="outline" @click="load">{{ t('common.retry') }}</Button>
    </div>

    <div
      v-else-if="!profile || profile.session_count === 0"
      class="rounded-md border border-dashed py-16 text-center text-sm text-muted-foreground"
    >
      {{ t('studentProfile.empty') }}
    </div>

    <template v-else>
      <p v-if="profile.hidden_count > 0" class="text-xs text-muted-foreground">
        {{ t('studentProfile.hiddenNotice', { count: profile.hidden_count }) }}
      </p>

      <div class="grid gap-4 lg:grid-cols-2">
        <!-- 知识点薄弱排行 -->
        <section class="rounded-md border p-3">
          <h3 class="mb-2 text-sm font-medium">{{ t('studentProfile.knowledgePoints') }}</h3>
          <p v-if="profile.knowledge_points.length === 0" class="py-6 text-center text-xs text-muted-foreground">
            {{ t('studentProfile.noKnowledgePoints') }}
          </p>
          <ul v-else class="space-y-2">
            <li v-for="kp in profile.knowledge_points" :key="kp.knowledge_point_id" class="flex items-center gap-2 text-sm">
              <button
                v-if="hasLostScore(kp)"
                type="button"
                class="flex min-h-7 w-32 shrink-0 items-center gap-0.5 rounded-sm text-left transition-colors hover:text-tint hover:underline focus-visible:ring-3 focus-visible:ring-ring focus-visible:outline-none"
                :title="t('studentProfile.viewMistakes', { name: kp.name })"
                :aria-label="t('studentProfile.viewMistakes', { name: kp.name })"
                @click="emit('selectKnowledgePoint', kp)"
              >
                <span class="truncate">{{ kp.name }}</span>
                <ChevronRight class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
              </button>
              <span v-else class="flex min-h-7 w-32 shrink-0 items-center" :title="kp.name">
                <span class="truncate">{{ kp.name }}</span>
              </span>
              <div class="h-2 flex-1 overflow-hidden rounded-full bg-muted">
                <div class="h-full rounded-full" :class="barClass(kp.score_rate)" :style="{ width: barWidth(kp.score_rate) }" />
              </div>
              <span class="w-12 text-right font-mono text-xs">{{ percent(kp.score_rate) }}</span>
              <span class="w-20 text-right text-xs text-muted-foreground">
                {{ t('studentProfile.latest', { rate: percent(kp.latest_score_rate) }) }}
              </span>
            </li>
          </ul>
        </section>

        <!-- 成绩走势 -->
        <section class="rounded-md border p-3">
          <h3 class="mb-2 text-sm font-medium">{{ t('studentProfile.sessions') }}</h3>
          <ul class="space-y-2">
            <li v-for="s in profile.sessions" :key="s.session_id" class="flex items-center gap-2 text-sm">
              <span class="w-20 shrink-0 text-xs text-muted-foreground">{{ formatDate(new Date(s.created_at)) }}</span>
              <span class="min-w-0 flex-1 truncate" :title="s.session_name">{{ s.session_name }}</span>
              <Badge variant="outline" class="shrink-0">{{ t(`assessments.purpose.${s.purpose}`) }}</Badge>
              <div class="h-2 w-24 shrink-0 overflow-hidden rounded-full bg-muted">
                <div class="h-full rounded-full" :class="barClass(s.score_rate)" :style="{ width: barWidth(s.score_rate) }" />
              </div>
              <span class="w-12 text-right font-mono text-xs">{{ percent(s.score_rate) }}</span>
            </li>
          </ul>
        </section>

        <!-- 按题型 -->
        <section class="rounded-md border p-3">
          <h3 class="mb-2 text-sm font-medium">{{ t('studentProfile.itemTypes') }}</h3>
          <ul class="space-y-2">
            <li v-for="it in profile.items_by_type" :key="it.item_type" class="flex items-center gap-2 text-sm">
              <span class="w-24 shrink-0">{{ questionTypeDisplayLabel(it.item_type) }}</span>
              <div class="h-2 flex-1 overflow-hidden rounded-full bg-muted">
                <div class="h-full rounded-full" :class="barClass(it.score_rate)" :style="{ width: barWidth(it.score_rate) }" />
              </div>
              <span class="w-12 text-right font-mono text-xs">{{ percent(it.score_rate) }}</span>
              <span class="w-16 text-right text-xs text-muted-foreground">{{ t('studentProfile.itemCount', { count: it.item_count }) }}</span>
            </li>
          </ul>
        </section>

        <!-- 解答题(如作文)逐次得分 -->
        <section class="rounded-md border p-3">
          <h3 class="mb-1 text-sm font-medium">{{ t('studentProfile.freeResponse') }}</h3>
          <p class="mb-2 text-xs text-muted-foreground">{{ t('studentProfile.freeResponseHint') }}</p>
          <p v-if="profile.free_response_trend.length === 0" class="py-6 text-center text-xs text-muted-foreground">
            {{ t('studentProfile.noFreeResponse') }}
          </p>
          <ul v-else class="space-y-1.5">
            <li
              v-for="point in profile.free_response_trend"
              :key="`${point.session_id}-${point.item_key}`"
              class="flex items-center gap-2 text-sm"
            >
              <span class="min-w-0 flex-1 truncate" :title="point.session_name">
                {{ point.session_name }} · {{ t('assignDialog.itemLabel', { index: point.position + 1 }) }}
              </span>
              <span class="shrink-0 font-mono text-xs">{{ Number(point.score) }} / {{ Number(point.max_score) }}</span>
              <span class="w-12 text-right font-mono text-xs">{{ percent(point.score_rate) }}</span>
            </li>
          </ul>
        </section>
      </div>
    </template>
  </div>
</template>
