<script setup lang="ts">
// 作业与考试:当前空间(我的 / 团队)下的投放列表 + 布置入口。
// 与题库选择器无关;空间由 useTeachingSpace 管理,加入团队后才显示空间切换器。
import { ref, computed, watch, onActivated, onBeforeUnmount, onDeactivated, onMounted } from 'vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { ClipboardCheck, Plus, Loader2, AlertTriangle, Search, MoreHorizontal } from '@lucide/vue'
import ExportStudentFieldsItem from '~/components/ExportStudentFieldsItem.vue'
import PageHeader from '~/components/PageHeader.vue'
import TeachingSpaceSwitcher from '~/components/assessments/TeachingSpaceSwitcher.vue'
import AssignCompositionDialog, { type ReassignTarget } from '~/components/assessments/AssignCompositionDialog.vue'
import { useAssessments } from '~/composables/useAssessments'
import { ASSESSMENT_PURPOSES } from '~/lib/assessments'
import { isMarkedHomework } from '~/lib/homework'
import { stackRoute } from '~/lib/captureStack'
import { aiProgressLabel } from '~/lib/submissions'
import { formatDateTime } from '~/lib/locale'
import type { AssessmentPurpose, GradingStatus, Session, SessionDetail } from '~/types/assessment'

const { t } = useI18n()
const router = useRouter()
const route = useRoute()
const api = useAssessments()
const { space, canManage, ensureTeams } = useTeachingSpace()

const GRADING_VARIANTS: Record<GradingStatus, 'secondary' | 'default' | 'outline'> = {
  not_started: 'outline',
  in_progress: 'default',
  finalized: 'secondary',
}

function gradingMeta(status: string) {
  const variant = GRADING_VARIANTS[status as GradingStatus] ?? 'outline'
  const key = `assessments.gradingStatus.${status}`
  return { label: status in GRADING_VARIANTS ? t(key) : status, variant }
}

function formatTime(iso: string): string {
  return formatDateTime(iso)
}

/** 受众摘要:“高一(1)班 等 2 个班 · 3 名学生”。 */
function audienceSummary(s: Session): string {
  const parts: string[] = []
  if (s.group_labels.length === 1) parts.push(s.group_labels[0]!)
  else if (s.group_labels.length > 1) {
    parts.push(t('assessments.audience.manyClasses', { first: s.group_labels[0], count: s.group_labels.length }))
  }
  if (s.ungrouped_count > 0) parts.push(t('assessments.audience.students', { count: s.ungrouped_count }))
  return parts.join(' · ') || '—'
}

// region 过滤

const ALL = '__all__'
const gradingFilter = ref<GradingStatus | typeof ALL>(ALL)
const purposeFilter = ref<AssessmentPurpose | typeof ALL>(ALL)
const nameSearch = ref('')

const sessions = ref<Session[]>([])
const loading = ref(false)
const error = ref(false)

const filteredSessions = computed(() => {
  const q = nameSearch.value.trim().toLowerCase()
  if (!q) return sessions.value
  return sessions.value.filter(
    (s) => s.name.toLowerCase().includes(q) || (s.assessment_title ?? '').toLowerCase().includes(q),
  )
})

function currentFilters() {
  const opts: { gradingStatus?: GradingStatus; purpose?: AssessmentPurpose } = {}
  if (gradingFilter.value !== ALL) opts.gradingStatus = gradingFilter.value
  if (purposeFilter.value !== ALL) opts.purpose = purposeFilter.value
  return opts
}

async function load() {
  loading.value = true
  error.value = false
  try {
    sessions.value = await api.listSessions(space.value, currentFilters())
  } catch {
    error.value = true
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await ensureTeams()
  await load()
})
onActivated(load)

/** 有答卷在排队或识别时定时静默刷新,识别完自动变成“待确认”。 */
const AI_POLL_MS = 10_000
async function pollAiProgress() {
  if (loading.value || document.hidden || !sessions.value.some((s) => aiProgressLabel(s.ai_progress)?.key === 'recognizing')) return
  const target = space.value
  try {
    const rows = await api.listSessions(target, currentFilters())
    if (target !== space.value || loading.value) return
    const progress = new Map(rows.map((s) => [s.id, s]))
    sessions.value = sessions.value.map((s) => progress.get(s.id) ?? s)
  } catch {
    // 下一轮再试,不打断正在看的列表
  }
}
let aiTimer: ReturnType<typeof setInterval> | null = null
const stopAiTimer = () => {
  if (aiTimer) clearInterval(aiTimer)
  aiTimer = null
}
const startAiTimer = () => {
  stopAiTimer()
  aiTimer = setInterval(() => void pollAiProgress(), AI_POLL_MS)
}
onMounted(startAiTimer)
onActivated(startAiTimer)
onDeactivated(stopAiTimer)
onBeforeUnmount(stopAiTimer)
watch([space, gradingFilter, purposeFilter], load)

// endregion

// region 布置 / 再布置

const assignOpen = ref(false)
const prefillVersionId = ref<number | null>(null)
const prefillTitle = ref<string | null>(null)
const reassign = ref<ReassignTarget | null>(null)
const { downloadPaper, isDownloading } = usePaperDownload()

function openAssign() {
  prefillVersionId.value = null
  prefillTitle.value = null
  reassign.value = null
  assignOpen.value = true
}

/** 再布置给其他班级 / 学生:复用同一评测版本。 */
async function openReassign(s: Session) {
  try {
    const detail = await api.getSession(s.id)
    reassign.value = {
      assessmentId: detail.assessment_id,
      title: detail.assessment_title ?? detail.name,
      compositionVersionId: detail.composition_version_id,
      marked: isMarkedHomework(detail.items),
    }
    prefillVersionId.value = null
    prefillTitle.value = null
    assignOpen.value = true
  } catch {
    error.value = true
  }
}

function onCreated(created: SessionDetail) {
  router.push(`/assessments/sessions/${created.id}`)
}

/** 从稿件侧带着 compositionVersionId(+ title / space)进入时,自动打开布置弹窗并锁定该定稿。 */
function consumeQueryPrefill() {
  const rawId = route.query.compositionVersionId
  const rawTitle = route.query.title
  const idVal = Array.isArray(rawId) ? rawId[0] : rawId
  const titleVal = Array.isArray(rawTitle) ? rawTitle[0] : rawTitle
  const parsed = idVal != null ? Number(idVal) : NaN
  if (!Number.isFinite(parsed) || parsed <= 0) return
  reassign.value = null
  prefillVersionId.value = parsed
  prefillTitle.value = typeof titleVal === 'string' ? titleVal : null
  assignOpen.value = true
  // 消费后移除一次性参数,避免 KeepAlive 返回时重复弹出
  const query = { ...route.query }
  delete query.compositionVersionId
  delete query.title
  void router.replace({ query })
}

onMounted(consumeQueryPrefill)
onActivated(consumeQueryPrefill)

// endregion
</script>

<template>
  <div class="flex flex-1 flex-col">
    <PageHeader :title="t('assessments.title')">
      <template #leading>
        <TeachingSpaceSwitcher />
      </template>
      <template #actions>
        <Button v-if="canManage" size="sm" @click="openAssign">
          <Plus class="mr-2 h-4 w-4" />
          {{ t('assessments.create') }}
        </Button>
      </template>
    </PageHeader>

    <div class="flex flex-1 flex-col gap-4 p-4">
      <!-- 过滤工具条 -->
      <div class="flex flex-wrap items-center gap-2">
        <Select v-model="purposeFilter">
          <SelectTrigger class="w-[130px]">
            <SelectValue :placeholder="t('assessments.filters.purposePlaceholder')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem :value="ALL">{{ t('assessments.filters.allPurposes') }}</SelectItem>
            <SelectItem v-for="p in ASSESSMENT_PURPOSES" :key="p" :value="p">{{ t(`assessments.purpose.${p}`) }}</SelectItem>
          </SelectContent>
        </Select>
        <Select v-model="gradingFilter">
          <SelectTrigger class="w-[150px]">
            <SelectValue :placeholder="t('assessments.filters.gradingStatusPlaceholder')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem :value="ALL">{{ t('assessments.filters.allGradingStatus') }}</SelectItem>
            <SelectItem value="not_started">{{ t('assessments.gradingStatus.not_started') }}</SelectItem>
            <SelectItem value="in_progress">{{ t('assessments.gradingStatus.in_progress') }}</SelectItem>
            <SelectItem value="finalized">{{ t('assessments.gradingStatus.finalized') }}</SelectItem>
          </SelectContent>
        </Select>
        <div class="relative w-full sm:w-64">
          <Search class="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
          <Input v-model="nameSearch" :placeholder="t('assessments.filters.searchPlaceholder')" class="pl-9" />
        </div>
      </div>

      <div v-if="loading" class="flex justify-center py-16">
        <Loader2 class="h-6 w-6 animate-spin text-muted-foreground" />
      </div>

      <div v-else-if="error" class="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted-foreground">
        <AlertTriangle class="h-5 w-5 text-warning" />
        <span>{{ t('assessments.loadFailed') }}</span>
        <Button size="sm" variant="outline" @click="load">{{ t('assessments.retry') }}</Button>
      </div>

      <div v-else-if="filteredSessions.length === 0" class="flex flex-col items-center gap-2 py-16 text-center text-sm text-muted-foreground">
        <ClipboardCheck class="h-5 w-5" />
        <span>{{ sessions.length === 0 ? t('assessments.emptyNoSessions') : t('assessments.emptyNoMatches') }}</span>
        <Button v-if="canManage && sessions.length === 0" size="sm" variant="outline" @click="openAssign">
          <Plus class="mr-2 h-4 w-4" />
          {{ t('assessments.create') }}
        </Button>
      </div>

      <div v-else class="rounded-md border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{{ t('assessments.table.name') }}</TableHead>
              <TableHead class="w-20">{{ t('assessments.table.purpose') }}</TableHead>
              <TableHead>{{ t('assessments.table.audience') }}</TableHead>
              <TableHead class="w-28 text-center">{{ t('assessments.table.progress') }}</TableHead>
              <TableHead class="w-36 text-center">{{ t('assessments.table.gradingStatus') }}</TableHead>
              <TableHead class="w-44">{{ t('assessments.table.createdAt') }}</TableHead>
              <TableHead class="w-12" />
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow
              v-for="s in filteredSessions"
              :key="s.id"
              class="cursor-pointer"
              @click="router.push(`/assessments/sessions/${s.id}`)"
            >
              <TableCell>
                <p class="font-medium">{{ s.name }}</p>
                <p v-if="s.assessment_title && s.assessment_title !== s.name" class="text-footnote text-muted-foreground">
                  {{ s.assessment_title }}
                </p>
              </TableCell>
              <TableCell>
                <Badge variant="outline">{{ t(`assessments.purpose.${s.purpose}`) }}</Badge>
              </TableCell>
              <TableCell class="text-sm text-muted-foreground">{{ audienceSummary(s) }}</TableCell>
              <TableCell class="text-center text-sm tabular-nums">
                {{ t('assessments.table.progressValue', { graded: s.graded_participant_count, total: s.gradable_participant_count }) }}
              </TableCell>
              <TableCell class="text-center">
                <Badge :variant="gradingMeta(s.grading_status).variant">
                  {{ gradingMeta(s.grading_status).label }}
                </Badge>
                <NuxtLink
                  v-if="aiProgressLabel(s.ai_progress)"
                  :to="`/assessments/sessions/${s.id}/grading`"
                  class="mt-1 block text-footnote hover:underline"
                  :class="['paused', 'failed', 'review'].includes(aiProgressLabel(s.ai_progress)!.key) ? 'text-warning-soft-foreground' : 'text-muted-foreground'"
                  @click.stop
                >{{ t(`assessments.aiProgress.${aiProgressLabel(s.ai_progress)!.key}`, { count: aiProgressLabel(s.ai_progress)!.count }) }}</NuxtLink>
                <NuxtLink
                  v-if="s.pending_stacks && canManage"
                  :to="stackRoute(s.id)"
                  class="mt-1 block text-footnote text-warning-soft-foreground hover:underline"
                  @click.stop
                >{{ t('assessments.pendingStacks') }}</NuxtLink>
              </TableCell>
              <TableCell class="text-xs text-muted-foreground">{{ formatTime(s.created_at) }}</TableCell>
              <TableCell class="text-right" @click.stop>
                <DropdownMenu v-if="canManage || s.composition">
                  <DropdownMenuTrigger as-child>
                    <Button variant="ghost" size="icon-sm" :aria-label="t('assessments.table.actions')">
                      <MoreHorizontal class="size-4" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem v-if="canManage" @click="openReassign(s)">{{ t('assessments.reassign') }}</DropdownMenuItem>
                    <template v-if="s.composition">
                      <DropdownMenuSeparator v-if="canManage" />
                      <DropdownMenuItem :disabled="isDownloading(s.composition)" @click="downloadPaper(s.composition, 'docx')">{{ t('assessments.downloadPaper.word') }}</DropdownMenuItem>
                      <DropdownMenuItem :disabled="isDownloading(s.composition)" @click="downloadPaper(s.composition, 'latex')">{{ t('assessments.downloadPaper.latex') }}</DropdownMenuItem>
                      <ExportStudentFieldsItem />
                    </template>
                  </DropdownMenuContent>
                </DropdownMenu>
              </TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </div>
    </div>

    <AssignCompositionDialog
      v-model:open="assignOpen"
      :space="space"
      :prefill-version-id="prefillVersionId"
      :prefill-title="prefillTitle"
      :reassign="reassign"
      @created="onCreated"
    />
  </div>
</template>
