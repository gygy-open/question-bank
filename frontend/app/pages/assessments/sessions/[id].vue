<script setup lang="ts">
// 任务(投放)详情:概览 / 成绩册(追加式录分)/ 题目统计 / 知识点诊断。
// 逐行草稿,只提交相较已加载行发生变化的题目;乐观锁冲突(409)统一 toast 后刷新当前页。
// 按 id 访问,写权限由任务归属空间决定;多班联考时成绩册与统计可按班级筛选,
// 知识点诊断附各班对比,并可针对全员或单个班级生成巩固卷。
import { ref, computed, watch, onActivated, onMounted } from 'vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  ArrowLeft,
  Loader2,
  Play,
  Lock,
  Save,
  AlertTriangle,
  CheckCircle2,
  Download,
  Upload,
  Sparkles,
  Send,
} from '@lucide/vue'
import { toast } from 'vue-sonner'
import AssignCompositionDialog, { type ReassignTarget } from '~/components/assessments/AssignCompositionDialog.vue'
import { useAssessments, AssessmentConflictError } from '~/composables/useAssessments'
import { ALL_GROUPS_FILTER, groupFilterQuery, spaceOf, UNGROUPED_FILTER } from '~/lib/assessments'
import { formatDateTime } from '~/lib/locale'
import type {
  GradingStatus,
  Gradebook,
  GradebookRow,
  ItemStatistics,
  KnowledgePointStatistics,
  ScoreImportPreview,
  SessionDetail,
} from '~/types/assessment'

const PAGE_SIZE = 20

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const api = useAssessments()
const { canManageOwner, ensureTeams } = useTeachingSpace()

const sessionId = computed(() => Number(route.params.id))
// 写权限按任务所属空间判断(个人空间 = 本人;团队空间 = editor / manager)
const canEditScores = computed(() => canManageOwner(session.value))
onMounted(ensureTeams)

const session = ref<SessionDetail | null>(null)
const loading = ref(false)
const error = ref(false)
const transitioning = ref(false)
const finalizeConfirmOpen = ref(false)
const activeTab = ref('overview')

const GRADING_VARIANTS: Record<GradingStatus, 'secondary' | 'default' | 'outline'> = {
  not_started: 'outline',
  in_progress: 'default',
  finalized: 'secondary',
}
const DELIVERY_VARIANTS: Record<string, 'secondary' | 'default' | 'outline'> = {
  draft: 'outline',
  open: 'default',
  closed: 'secondary',
}
const ATTENDANCE_VARIANTS: Record<string, 'secondary' | 'default' | 'outline' | 'destructive'> = {
  present: 'default',
  absent: 'destructive',
  excused: 'secondary',
}

function gradingMeta(status: string) {
  const variant = GRADING_VARIANTS[status as GradingStatus] ?? 'outline'
  return { label: status in GRADING_VARIANTS ? t(`assessments.gradingStatus.${status}`) : status, variant }
}
function deliveryMeta(status: string) {
  const variant = DELIVERY_VARIANTS[status] ?? 'outline'
  return { label: status in DELIVERY_VARIANTS ? t(`assessments.deliveryStatus.${status}`) : status, variant }
}
function attendanceMeta(status: string) {
  const variant = ATTENDANCE_VARIANTS[status] ?? 'secondary'
  return { label: status in ATTENDANCE_VARIANTS ? t(`assessmentSession.attendance.${status}`) : status, variant }
}

const gradingStatus = computed<string | null>(() => session.value?.grading_status ?? null)
const isNotStarted = computed(() => gradingStatus.value === 'not_started')
const isInProgress = computed(() => gradingStatus.value === 'in_progress')
const isFinalized = computed(() => gradingStatus.value === 'finalized')
const canEditGrades = computed(() => canEditScores.value && isInProgress.value)

function formatTime(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : formatDateTime(d)
}

// -------------------------------------------------------------- 加载 session //
/** silent=true 时后台刷新(不显示整页 loading,避免切 tab 时闪烁)。 */
async function loadSession(opts: { silent?: boolean } = {}) {
  if (!Number.isFinite(sessionId.value)) return
  if (!opts.silent) loading.value = true
  error.value = false
  try {
    session.value = await api.getSession(sessionId.value)
    overviewStale.value = false
  } catch {
    if (!opts.silent) error.value = true
  } finally {
    if (!opts.silent) loading.value = false
  }
}

/** 录分后概览里的“已评分”计数需要刷新;切回概览时按需重拉。 */
const overviewStale = ref(false)

// KeepAlive 重新进入:可能有别处(其他老师 / Excel 导入)改过成绩,刷新详情并让统计缓存失效
onActivated(async () => {
  await loadSession({ silent: session.value != null })
  markDerivedStale()
  overviewStale.value = false
  if (activeTab.value === 'gradebook' && gradebookLoaded.value) await loadGradebook()
  if (activeTab.value === 'statistics') await loadStatistics()
  if (activeTab.value === 'knowledge-points') await loadKpStatistics()
})
watch(sessionId, () => {
  session.value = null
  groupFilter.value = ALL_GROUPS_FILTER
  gradebook.value = null
  statistics.value = null
  kpStatistics.value = null
  gradebookLoaded.value = false
  statisticsLoaded.value = false
  kpStatisticsLoaded.value = false
  page.value = 1
  loadSession()
})

// -------------------------------------------------------------- 状态流转 //
async function startGrading() {
  if (transitioning.value) return
  transitioning.value = true
  try {
    session.value = await api.startGrading(sessionId.value)
    toast.success(t('assessmentSession.toast.gradingStarted'))
    await refreshData()
  } catch (e) {
    if (e instanceof AssessmentConflictError) {
      toast.error(t('assessmentSession.toast.conflict', { detail: e.detail || t('assessmentSession.toast.statusChanged') }))
      await loadSession()
    } else {
      toast.error((e as Error)?.message || t('assessmentSession.toast.actionFailed'))
    }
  } finally {
    transitioning.value = false
  }
}

async function confirmFinalize() {
  if (transitioning.value) return
  transitioning.value = true
  try {
    session.value = await api.finalizeGrading(sessionId.value)
    finalizeConfirmOpen.value = false
    toast.success(t('assessmentSession.toast.finalized'))
    await refreshData()
  } catch (e) {
    if (e instanceof AssessmentConflictError) {
      toast.error(t('assessmentSession.toast.conflict', { detail: e.detail || t('assessmentSession.toast.statusChanged') }))
      await loadSession()
    } else {
      toast.error((e as Error)?.message || t('assessmentSession.toast.actionFailed'))
    }
  } finally {
    transitioning.value = false
  }
}

// -------------------------------------------------------------- 成绩册 //
const gradebook = ref<Gradebook | null>(null)
const gradebookLoading = ref(false)
const gradebookError = ref(false)
const gradebookLoaded = ref(false)
const page = ref(1)

const totalPages = computed(() => {
  const gb = gradebook.value
  if (!gb || gb.page_size <= 0) return 1
  return Math.max(1, Math.ceil(gb.total / gb.page_size))
})
const hasPrev = computed(() => page.value > 1)
const hasNext = computed(() => page.value < totalPages.value)

interface RowDraft {
  participation_id: number
  attempt_id: number | null
  attempt_revision: number
  attempt_status: string | null
  display_name: string
  identifier: string
  attendance_status: string
  participation_status: string
  values: Record<number, string>
  original: Record<number, string>
  total_score: string | null
  graded_count: number
  saving: boolean
}

const drafts = ref<RowDraft[]>([])

function scoreToInput(v: string | null): string {
  return v == null ? '' : v
}

function buildDraft(row: GradebookRow): RowDraft {
  const values: Record<number, string> = {}
  const original: Record<number, string> = {}
  for (const s of row.scores) {
    const str = scoreToInput(s.score)
    values[s.item_id] = str
    original[s.item_id] = str
  }
  return {
    participation_id: row.participation_id,
    attempt_id: row.attempt_id,
    attempt_revision: row.attempt_revision,
    attempt_status: row.attempt_status,
    display_name: row.display_name ?? '—',
    identifier: row.identifier ?? '',
    attendance_status: row.attendance_status,
    participation_status: row.participation_status,
    values,
    original,
    total_score: row.total_score,
    graded_count: row.graded_count,
    saving: false,
  }
}

function rebuildDrafts() {
  drafts.value = (gradebook.value?.participants ?? []).map(buildDraft)
}

function maxScoreOf(itemId: number): number {
  const item = gradebook.value?.items.find((i) => i.id === itemId)
  return item ? Number(item.max_score) : 0
}

// 单元格本地校验：空(清除)或 0<=score<=max 且最多两位小数。
function cellInvalid(itemId: number, raw: string): boolean {
  const v = raw.trim()
  if (v === '') return false
  if (!/^\d+(\.\d{1,2})?$/.test(v)) return true
  const num = Number(v)
  return num < 0 || num > maxScoreOf(itemId)
}

function rowEditable(draft: RowDraft): boolean {
  return (
    canEditGrades.value
    && draft.attempt_id != null
    && draft.attendance_status === 'present'
    && draft.participation_status !== 'withdrawn'
  )
}

function changedItems(draft: RowDraft): Array<{ item_id: number; score: number | null }> {
  const items: Array<{ item_id: number; score: number | null }> = []
  for (const item of gradebook.value?.items ?? []) {
    const cur = (draft.values[item.id] ?? '').trim()
    const prev = (draft.original[item.id] ?? '').trim()
    if (cur === prev) continue
    items.push({ item_id: item.id, score: cur === '' ? null : Number(cur) })
  }
  return items
}

function isRowDirty(draft: RowDraft): boolean {
  return changedItems(draft).length > 0
}

function rowHasInvalid(draft: RowDraft): boolean {
  return (gradebook.value?.items ?? []).some((item) => cellInvalid(item.id, draft.values[item.id] ?? ''))
}

function genBatchId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return 'xxxxxxxxxxxx4xxxyxxxxxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    const v = c === 'x' ? r : (r & 0x3) | 0x8
    return v.toString(16)
  })
}

async function saveRow(draft: RowDraft) {
  if (draft.saving || draft.attempt_id == null) return
  if (rowHasInvalid(draft)) {
    toast.error(t('assessmentSession.toast.invalidScores'))
    return
  }
  const items = changedItems(draft)
  if (items.length === 0) return
  draft.saving = true
  try {
    const result = await api.appendGrades(draft.attempt_id, {
      expected_revision: draft.attempt_revision,
      batch_id: genBatchId(),
      items,
    })
    draft.attempt_revision = result.revision
    draft.total_score = result.total_score
    draft.graded_count = result.graded_count
    for (const g of result.grades) {
      const str = scoreToInput(g.score)
      draft.values[g.item_id] = str
      draft.original[g.item_id] = str
    }
    // 成绩变了:统计 / 诊断 / 概览的缓存全部失效,下次切到对应 tab 时重新拉取
    markDerivedStale()
    toast.success(t('assessmentSession.toast.rowSaved', { name: draft.display_name }))
  } catch (e) {
    if (e instanceof AssessmentConflictError) {
      toast.error(t('assessmentSession.toast.saveConflict', { detail: e.detail || t('assessmentSession.toast.dataChanged') }))
      await loadGradebook()
    } else {
      toast.error((e as Error)?.message || t('assessmentSession.toast.saveFailed'))
    }
  } finally {
    draft.saving = false
  }
}

async function loadGradebook() {
  if (!Number.isFinite(sessionId.value)) return
  gradebookLoading.value = true
  gradebookError.value = false
  try {
    gradebook.value = await api.getGradebook(sessionId.value, {
      page: page.value,
      pageSize: PAGE_SIZE,
      group: groupFilter.value,
    })
    page.value = gradebook.value.page
    rebuildDrafts()
    gradebookLoaded.value = true
  } catch {
    gradebookError.value = true
  } finally {
    gradebookLoading.value = false
  }
}

function goPage(next: number) {
  if (next < 1 || next > totalPages.value || next === page.value) return
  page.value = next
  loadGradebook()
}

// -------------------------------------------------------------- 题目统计 //
const statistics = ref<ItemStatistics | null>(null)
const statisticsLoading = ref(false)
const statisticsError = ref(false)
const statisticsLoaded = ref(false)

async function loadStatistics() {
  if (!Number.isFinite(sessionId.value)) return
  statisticsLoading.value = true
  statisticsError.value = false
  try {
    statistics.value = await api.getItemStatistics(sessionId.value, { group: groupFilter.value })
    statisticsLoaded.value = true
  } catch {
    statisticsError.value = true
  } finally {
    statisticsLoading.value = false
  }
}

function formatRate(v: string | null): string {
  if (v == null) return '—'
  const num = Number(v)
  if (Number.isNaN(num)) return v
  return `${(num * 100).toFixed(1)}%`
}

// -------------------------------------------------------------- 知识点诊断 //
const kpStatistics = ref<KnowledgePointStatistics | null>(null)
const kpStatisticsLoading = ref(false)
const kpStatisticsError = ref(false)
const kpStatisticsLoaded = ref(false)
const generatingRemedial = ref(false)

async function generateClassRemedial() {
  if (generatingRemedial.value) return
  generatingRemedial.value = true
  try {
    // 选中某个班级时只针对该班的薄弱点出卷
    const result = await api.generateSessionRemedialComposition(sessionId.value, {
      max_questions: 10,
      ...groupFilterQuery(groupFilter.value),
      ungrouped: groupFilter.value === UNGROUPED_FILTER,
    })
    toast.success(t('assessmentSession.kpStats.remedialGenerated', { count: result.question_count }))
    router.push(result.edit_path)
  } catch (err) {
    toast.error((err as { data?: { detail?: string } })?.data?.detail || t('assessmentSession.kpStats.remedialFailed'))
  } finally {
    generatingRemedial.value = false
  }
}

async function loadKpStatistics() {
  if (!Number.isFinite(sessionId.value)) return
  kpStatisticsLoading.value = true
  kpStatisticsError.value = false
  try {
    kpStatistics.value = await api.getKnowledgePointStatistics(sessionId.value, { group: groupFilter.value })
    kpStatisticsLoaded.value = true
  } catch {
    kpStatisticsError.value = true
  } finally {
    kpStatisticsLoading.value = false
  }
}

function scoreRatePercent(v: string | null): number {
  if (v == null) return 0
  const num = Number(v)
  if (Number.isNaN(num)) return 0
  return Math.max(0, Math.min(100, Math.round(num * 100)))
}

function scoreRateBarClass(v: string | null): string {
  if (v == null) return 'bg-muted-foreground/30'
  const num = Number(v)
  if (num < 0.6) return 'bg-destructive'
  if (num < 0.8) return 'bg-warning'
  return 'bg-success'
}

/** 录分后标记依赖成绩的派生数据为过期(统计、知识点诊断、概览计数)。 */
function markDerivedStale() {
  statisticsLoaded.value = false
  kpStatisticsLoaded.value = false
  overviewStale.value = true
}

// 按需加载:进入对应 tab 时,首次或数据已过期才拉取。
watch(activeTab, (tab) => {
  if (tab === 'overview' && overviewStale.value) loadSession({ silent: true })
  if (tab === 'gradebook' && !gradebookLoaded.value && !gradebookLoading.value) loadGradebook()
  if (tab === 'statistics' && !statisticsLoaded.value && !statisticsLoading.value) loadStatistics()
  if (tab === 'knowledge-points' && !kpStatisticsLoaded.value && !kpStatisticsLoading.value) loadKpStatistics()
})

// region 分班筛选 / 再布置

/** 分组筛选:ALL_GROUPS_FILTER = 全员;班级名 = 该班;UNGROUPED_FILTER = 未分班。只有多个分组时才显示。 */
const groupFilter = ref<string>(ALL_GROUPS_FILTER)
const hasUngrouped = computed(() => session.value?.participants.some((p) => p.group_label == null) ?? false)
const groupOptionCount = computed(() => (session.value?.group_labels.length ?? 0) + (hasUngrouped.value ? 1 : 0))
const showGroupFilter = computed(() => groupOptionCount.value > 1)

watch(groupFilter, async () => {
  page.value = 1
  if (gradebookLoaded.value) await loadGradebook()
  if (statisticsLoaded.value) await loadStatistics()
  if (kpStatisticsLoaded.value) await loadKpStatistics()
})

function groupDisplay(label: string | null): string {
  return label ?? t('assessmentSession.groups.ungrouped')
}

const reassignOpen = ref(false)
const reassignTarget = computed<ReassignTarget | null>(() =>
  session.value
    ? {
        assessmentId: session.value.assessment_id,
        title: session.value.assessment_title ?? session.value.name,
        compositionVersionId: session.value.composition_version_id,
      }
    : null,
)

function onReassigned(created: SessionDetail) {
  router.push(`/assessments/sessions/${created.id}`)
}

// endregion

// 数据变更(状态流转 / 导入)后刷新已加载的分页与统计。
async function refreshData() {
  await loadSession()
  if (gradebookLoaded.value) await loadGradebook()
  if (statisticsLoaded.value) await loadStatistics()
  if (kpStatisticsLoaded.value) await loadKpStatistics()
}

// -------------------------------------------------------------- Excel //
const exporting = ref(false)
const importInput = ref<HTMLInputElement | null>(null)
const importFile = ref<File | null>(null)
const importBatchId = ref<string | null>(null)
const importPreview = ref<ScoreImportPreview | null>(null)
const importDialogOpen = ref(false)
const previewingImport = ref(false)
const applyingImport = ref(false)

async function exportExcel() {
  if (exporting.value) return
  exporting.value = true
  try {
    const blob = await api.exportGradebook(sessionId.value)
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${(session.value?.name || t('assessmentSession.toast.defaultFilename')).replace(/[\\/:*?"<>|]/g, '_')}.xlsx`
    document.body.appendChild(link)
    link.click()
    link.remove()
    window.URL.revokeObjectURL(url)
    toast.success(t('assessmentSession.toast.exported'))
  } catch {
    toast.error(t('assessmentSession.toast.exportFailed'))
  } finally {
    exporting.value = false
  }
}

function selectImportFile() {
  importInput.value?.click()
}

async function handleImportFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (!file.name.toLowerCase().endsWith('.xlsx')) {
    toast.error(t('assessmentSession.toast.selectXlsx'))
    return
  }
  if (file.size > 5 * 1024 * 1024) {
    toast.error(t('assessmentSession.toast.fileTooLarge'))
    return
  }
  importFile.value = file
  importBatchId.value = genBatchId()
  importPreview.value = null
  importDialogOpen.value = true
  previewingImport.value = true
  try {
    importPreview.value = await api.previewGradeImport(sessionId.value, file)
  } catch (err) {
    importDialogOpen.value = false
    toast.error((err as { data?: { detail?: string } })?.data?.detail || t('assessmentSession.toast.previewFailed'))
  } finally {
    previewingImport.value = false
  }
}

async function applyImport() {
  if (
    !importFile.value
    || !importPreview.value?.valid
    || applyingImport.value
  ) return
  applyingImport.value = true
  try {
    const result = await api.applyGradeImport(
      sessionId.value,
      importFile.value,
      importBatchId.value ?? undefined,
    )
    importDialogOpen.value = false
    toast.success(
      result.replayed
        ? t('assessmentSession.toast.importReplayed')
        : t('assessmentSession.toast.imported', { rows: result.changed_rows, scores: result.changed_scores }),
    )
    await refreshData()
  } catch (err) {
    if (err instanceof AssessmentConflictError) {
      toast.error(t('assessmentSession.toast.importConflict', { detail: err.detail }))
      await refreshData()
    } else {
      toast.error((err as { data?: { detail?: string } })?.data?.detail || t('assessmentSession.toast.importFailed'))
    }
  } finally {
    applyingImport.value = false
  }
}
</script>

<template>
  <div class="flex flex-1 flex-col">
    <header class="flex min-h-16 shrink-0 flex-wrap items-center gap-x-2 gap-y-2 border-b px-4 py-2">
      <Button
        variant="ghost"
        size="icon"
        class="h-8 w-8 shrink-0"
        :aria-label="t('assessmentSession.back')"
        @click="router.push(session ? { path: '/assessments', query: spaceOf(session) === 'me' ? {} : { space: spaceOf(session) } } : '/assessments')"
      >
        <ArrowLeft class="h-4 w-4" />
      </Button>
      <div class="min-w-0 flex-1 basis-48">
        <p class="truncate text-sm font-medium">{{ session?.name || t('assessmentSession.defaultTitle') }}</p>
        <p v-if="session" class="truncate text-xs text-muted-foreground">
          {{ t('assessmentSession.metaLine', { version: session.version_no, totalScore: session.total_score ?? '—', itemCount: session.item_count ?? 0 }) }}
        </p>
      </div>
      <template v-if="session">
        <Badge variant="outline">{{ t(`assessments.purpose.${session.purpose}`) }}</Badge>
        <Badge :variant="gradingMeta(session.grading_status).variant">
          {{ gradingMeta(session.grading_status).label }}
        </Badge>
        <Badge :variant="deliveryMeta(session.delivery_status).variant">
          {{ deliveryMeta(session.delivery_status).label }}
        </Badge>
      </template>
      <Button
        size="sm"
        variant="outline"
        class="shrink-0"
        :disabled="exporting || loading"
        :title="t('assessmentSession.actions.exportTitle')"
        @click="exportExcel"
      >
        <Loader2 v-if="exporting" class="h-4 w-4 animate-spin sm:mr-2" />
        <Download v-else class="h-4 w-4 sm:mr-2" />
        <span class="hidden sm:inline">{{ t('assessmentSession.actions.export') }}</span>
      </Button>
      <Button
        v-if="canEditScores && isInProgress"
        size="sm"
        variant="outline"
        class="shrink-0"
        :title="t('assessmentSession.actions.importTitle')"
        @click="selectImportFile"
      >
        <Upload class="h-4 w-4 sm:mr-2" />
        <span class="hidden sm:inline">{{ t('assessmentSession.actions.import') }}</span>
      </Button>
      <input ref="importInput" type="file" accept=".xlsx" class="hidden" @change="handleImportFile">
      <Button
        v-if="canEditScores && session"
        size="sm"
        variant="outline"
        class="shrink-0"
        :title="t('assessments.reassign')"
        @click="reassignOpen = true"
      >
        <Send class="h-4 w-4 sm:mr-2" />
        <span class="hidden sm:inline">{{ t('assessments.reassign') }}</span>
      </Button>
      <Button
        v-if="canEditScores && isNotStarted"
        size="sm"
        class="shrink-0"
        :disabled="transitioning"
        @click="startGrading"
      >
        <Loader2 v-if="transitioning" class="h-4 w-4 animate-spin sm:mr-2" />
        <Play v-else class="h-4 w-4 sm:mr-2" />
        <span class="hidden sm:inline">{{ t('assessmentSession.actions.startGrading') }}</span>
      </Button>
      <Button
        v-if="canEditScores && isInProgress"
        size="sm"
        variant="outline"
        class="shrink-0"
        :disabled="transitioning"
        @click="finalizeConfirmOpen = true"
      >
        <Lock class="h-4 w-4 sm:mr-2" />
        <span class="hidden sm:inline">{{ t('assessmentSession.actions.finalize') }}</span>
      </Button>
    </header>

    <div class="flex flex-1 flex-col p-4">
      <div v-if="loading" class="flex justify-center py-16">
        <Loader2 class="h-6 w-6 animate-spin text-muted-foreground" />
      </div>

      <div v-else-if="error" class="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted-foreground">
        <AlertTriangle class="h-5 w-5 text-warning" />
        <span>{{ t('assessmentSession.loadFailed') }}</span>
        <Button size="sm" variant="outline" @click="loadSession">{{ t('assessmentSession.retry') }}</Button>
      </div>

      <Tabs v-else-if="session" v-model="activeTab" class="flex flex-1 flex-col">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <TabsList class="w-fit">
            <TabsTrigger value="overview">{{ t('assessmentSession.tabs.overview') }}</TabsTrigger>
            <TabsTrigger value="gradebook">{{ t('assessmentSession.tabs.gradebook') }}</TabsTrigger>
            <TabsTrigger value="statistics">{{ t('assessmentSession.tabs.statistics') }}</TabsTrigger>
            <TabsTrigger value="knowledge-points">{{ t('assessmentSession.tabs.knowledgePoints') }}</TabsTrigger>
          </TabsList>
          <!-- 多班联考:按班级筛选成绩册与统计(概览始终显示全员) -->
          <Select v-if="showGroupFilter && activeTab !== 'overview'" v-model="groupFilter">
            <SelectTrigger size="sm" class="w-44" :aria-label="t('assessmentSession.groups.filterLabel')">
              <SelectValue :placeholder="t('assessmentSession.groups.all')" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem :value="ALL_GROUPS_FILTER">{{ t('assessmentSession.groups.all') }}</SelectItem>
              <SelectItem v-for="label in session.group_labels" :key="label" :value="label">{{ label }}</SelectItem>
              <SelectItem v-if="hasUngrouped" :value="UNGROUPED_FILTER">{{ t('assessmentSession.groups.ungrouped') }}</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <!-- 概览 -->
        <TabsContent value="overview" class="flex-1 space-y-4">
          <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div class="rounded-md border p-3">
              <p class="text-xs text-muted-foreground">{{ t('assessmentSession.overview.participants') }}</p>
              <p class="text-lg font-semibold">{{ session.participants.length }}</p>
            </div>
            <div class="rounded-md border p-3">
              <p class="text-xs text-muted-foreground">{{ t('assessmentSession.overview.items') }}</p>
              <p class="text-lg font-semibold">{{ session.item_count ?? session.items.length }}</p>
            </div>
            <div class="rounded-md border p-3">
              <p class="text-xs text-muted-foreground">{{ t('assessmentSession.overview.totalScore') }}</p>
              <p class="text-lg font-semibold">{{ session.total_score ?? '—' }}</p>
            </div>
            <div class="rounded-md border p-3">
              <p class="text-xs text-muted-foreground">{{ t('assessmentSession.overview.createdAt') }}</p>
              <p class="truncate text-sm font-medium">{{ formatTime(session.created_at) }}</p>
            </div>
          </div>

          <div class="rounded-md border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead class="w-40">{{ t('assessmentSession.overview.identifier') }}</TableHead>
                  <TableHead>{{ t('assessmentSession.overview.name') }}</TableHead>
                  <TableHead v-if="groupOptionCount > 1" class="w-36">{{ t('assessmentSession.overview.group') }}</TableHead>
                  <TableHead class="w-24 text-center">{{ t('assessmentSession.overview.attendance') }}</TableHead>
                  <TableHead class="w-28 text-center">{{ t('assessmentSession.overview.graded') }}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                <TableRow v-for="p in session.participants" :key="p.id">
                  <TableCell class="font-mono text-xs text-muted-foreground">{{ p.identifier ?? '—' }}</TableCell>
                  <TableCell>{{ p.display_name ?? '—' }}</TableCell>
                  <TableCell v-if="groupOptionCount > 1" class="text-sm text-muted-foreground">{{ groupDisplay(p.group_label) }}</TableCell>
                  <TableCell class="text-center">
                    <Badge :variant="attendanceMeta(p.attendance_status).variant">
                      {{ attendanceMeta(p.attendance_status).label }}
                    </Badge>
                  </TableCell>
                  <TableCell class="text-center text-xs text-muted-foreground">
                    <template v-if="p.attempts.length">
                      {{ p.attempts[0]!.graded_count }} / {{ session.item_count ?? session.items.length }}
                    </template>
                    <template v-else>—</template>
                  </TableCell>
                </TableRow>
              </TableBody>
            </Table>
            <p v-if="session.participants.length === 0" class="py-10 text-center text-sm text-muted-foreground">
              {{ t('assessmentSession.overview.emptyParticipants') }}
            </p>
          </div>
        </TabsContent>

        <!-- 成绩册 -->
        <TabsContent value="gradebook" class="flex-1">
          <div v-if="gradebookLoading" class="flex justify-center py-16">
            <Loader2 class="h-6 w-6 animate-spin text-muted-foreground" />
          </div>

          <div v-else-if="gradebookError" class="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted-foreground">
            <AlertTriangle class="h-5 w-5 text-warning" />
            <span>{{ t('assessmentSession.gradebook.loadFailed') }}</span>
            <Button size="sm" variant="outline" @click="loadGradebook">{{ t('assessmentSession.retry') }}</Button>
          </div>

          <template v-else-if="gradebook">
            <p v-if="isNotStarted" class="mb-3 rounded-md border border-dashed p-3 text-sm text-muted-foreground">
              {{ t('assessmentSession.gradebook.notStartedHint') }}
            </p>
            <p v-else-if="isFinalized" class="mb-3 rounded-md border border-dashed p-3 text-sm text-muted-foreground">
              {{ t('assessmentSession.gradebook.finalizedHint') }}
            </p>

            <div class="overflow-x-auto rounded-md border">
              <Table class="min-w-max">
                <TableHeader>
                  <TableRow>
                    <TableHead class="sticky left-0 z-20 w-32 bg-background">{{ t('assessmentSession.gradebook.identifier') }}</TableHead>
                    <TableHead class="sticky left-32 z-20 w-36 bg-background">{{ t('assessmentSession.gradebook.name') }}</TableHead>
                    <TableHead
                      v-for="(item, i) in gradebook.items"
                      :key="item.id"
                      class="w-24 text-center"
                    >
                      <div class="flex flex-col items-center">
                        <span>{{ t('assessmentSession.gradebook.questionHeader', { index: i + 1 }) }}</span>
                        <span class="text-xs font-normal text-muted-foreground">/ {{ item.max_score }}</span>
                      </div>
                    </TableHead>
                    <TableHead class="w-20 text-center">{{ t('assessmentSession.gradebook.totalScore') }}</TableHead>
                    <TableHead class="sticky right-0 z-20 w-20 bg-background text-center">{{ t('assessmentSession.gradebook.actions') }}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  <TableRow v-for="draft in drafts" :key="draft.participation_id">
                    <TableCell class="sticky left-0 z-10 w-32 bg-background font-mono text-xs text-muted-foreground">
                      <div class="flex items-center gap-1">
                        <span class="truncate">{{ draft.identifier || '—' }}</span>
                        <Badge
                          v-if="draft.participation_status === 'withdrawn'"
                          variant="destructive"
                          class="shrink-0 text-[10px]"
                        >
                          {{ t('assessmentSession.attendance.withdrawn') }}
                        </Badge>
                        <Badge
                          v-else-if="draft.attendance_status !== 'present'"
                          :variant="attendanceMeta(draft.attendance_status).variant"
                          class="shrink-0 text-[10px]"
                        >
                          {{ attendanceMeta(draft.attendance_status).label }}
                        </Badge>
                      </div>
                    </TableCell>
                    <TableCell class="sticky left-32 z-10 w-36 truncate bg-background">
                      {{ draft.display_name }}
                    </TableCell>
                    <TableCell v-for="item in gradebook.items" :key="item.id" class="w-24">
                      <Input
                        v-model="draft.values[item.id]"
                        type="text"
                        inputmode="decimal"
                        class="h-8 w-full min-w-0 text-center"
                        :class="cellInvalid(item.id, draft.values[item.id] ?? '') ? 'border-destructive focus-visible:ring-destructive' : ''"
                        :title="t('assessmentSession.gradebook.maxScoreTitle', { score: item.max_score })"
                        :disabled="!rowEditable(draft) || draft.saving"
                      />
                    </TableCell>
                    <TableCell class="w-20 text-center font-medium">
                      {{ draft.total_score ?? '—' }}
                    </TableCell>
                    <TableCell class="sticky right-0 z-10 w-20 bg-background text-center">
                      <Button
                        size="sm"
                        variant="outline"
                        class="h-8"
                        :disabled="!rowEditable(draft) || draft.saving || !isRowDirty(draft) || rowHasInvalid(draft)"
                        @click="saveRow(draft)"
                      >
                        <Loader2 v-if="draft.saving" class="h-4 w-4 animate-spin" />
                        <Save v-else class="h-4 w-4" />
                      </Button>
                    </TableCell>
                  </TableRow>
                </TableBody>
              </Table>
            </div>

            <p v-if="drafts.length === 0" class="py-10 text-center text-sm text-muted-foreground">
              {{ t('assessmentSession.gradebook.emptyParticipants') }}
            </p>

            <!-- 分页 -->
            <div v-if="drafts.length > 0" class="mt-3 flex items-center justify-between text-sm">
              <span class="text-xs text-muted-foreground">
                {{ t('assessmentSession.gradebook.pagination', { page: gradebook.page, totalPages, total: gradebook.total }) }}
              </span>
              <div class="flex items-center gap-2">
                <Button size="sm" variant="outline" :disabled="!hasPrev || gradebookLoading" @click="goPage(page - 1)">
                  {{ t('assessmentSession.gradebook.prevPage') }}
                </Button>
                <Button size="sm" variant="outline" :disabled="!hasNext || gradebookLoading" @click="goPage(page + 1)">
                  {{ t('assessmentSession.gradebook.nextPage') }}
                </Button>
              </div>
            </div>
          </template>
        </TabsContent>

        <!-- 题目统计 -->
        <TabsContent value="statistics" class="flex-1">
          <div v-if="statisticsLoading" class="flex justify-center py-16">
            <Loader2 class="h-6 w-6 animate-spin text-muted-foreground" />
          </div>

          <div v-else-if="statisticsError" class="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted-foreground">
            <AlertTriangle class="h-5 w-5 text-warning" />
            <span>{{ t('assessmentSession.statistics.loadFailed') }}</span>
            <Button size="sm" variant="outline" @click="loadStatistics">{{ t('assessmentSession.retry') }}</Button>
          </div>

          <template v-else-if="statistics">
            <p class="mb-3 text-xs text-muted-foreground">
              {{ t('assessmentSession.statistics.summaryHint', { count: statistics.participation_count }) }}
            </p>
            <div class="overflow-x-auto rounded-md border">
              <Table class="min-w-max">
                <TableHeader>
                  <TableRow>
                    <TableHead class="w-20 text-center">{{ t('assessmentSession.statistics.index') }}</TableHead>
                    <TableHead>{{ t('assessmentSession.statistics.question') }}</TableHead>
                    <TableHead class="w-20 text-center">{{ t('assessmentSession.statistics.maxScore') }}</TableHead>
                    <TableHead class="w-28 text-center">{{ t('assessmentSession.statistics.gradedRatio') }}</TableHead>
                    <TableHead class="w-24 text-center">{{ t('assessmentSession.statistics.averageScore') }}</TableHead>
                    <TableHead class="w-24 text-center">{{ t('assessmentSession.statistics.incorrectCount') }}</TableHead>
                    <TableHead class="w-24 text-center">{{ t('assessmentSession.statistics.errorRate') }}</TableHead>
                    <TableHead class="w-24 text-center">{{ t('assessmentSession.statistics.fullMarksCount') }}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  <TableRow v-for="(it, i) in statistics.items" :key="it.item_id">
                    <TableCell class="text-center text-muted-foreground">{{ i + 1 }}</TableCell>
                    <TableCell class="font-mono text-xs">{{ it.item_key }}</TableCell>
                    <TableCell class="text-center">{{ it.max_score }}</TableCell>
                    <TableCell class="text-center">{{ it.graded_count }} / {{ statistics.participation_count }}</TableCell>
                    <TableCell class="text-center font-medium">{{ it.average_score ?? '—' }}</TableCell>
                    <TableCell class="text-center">{{ it.incorrect_count }}</TableCell>
                    <TableCell class="text-center">{{ formatRate(it.error_rate) }}</TableCell>
                    <TableCell class="text-center">{{ it.full_marks_count }}</TableCell>
                  </TableRow>
                </TableBody>
              </Table>
              <p v-if="statistics.items.length === 0" class="py-10 text-center text-sm text-muted-foreground">
                {{ t('assessmentSession.statistics.empty') }}
              </p>
            </div>
          </template>
        </TabsContent>

        <!-- 知识点诊断 -->
        <TabsContent value="knowledge-points" class="flex-1">
          <div v-if="kpStatisticsLoading" class="flex justify-center py-16">
            <Loader2 class="h-6 w-6 animate-spin text-muted-foreground" />
          </div>

          <div v-else-if="kpStatisticsError" class="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted-foreground">
            <AlertTriangle class="h-5 w-5 text-warning" />
            <span>{{ t('assessmentSession.kpStats.loadFailed') }}</span>
            <Button size="sm" variant="outline" @click="loadKpStatistics">{{ t('assessmentSession.retry') }}</Button>
          </div>

          <template v-else-if="kpStatistics">
            <!-- 多班联考:各班对比(全员口径,不随班级筛选变化) -->
            <div v-if="kpStatistics.group_comparisons.length > 0" class="mb-4 space-y-2">
              <p class="text-sm font-medium">{{ t('assessmentSession.groups.comparisonTitle') }}</p>
              <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <button
                  v-for="g in kpStatistics.group_comparisons"
                  :key="g.group_label ?? UNGROUPED_FILTER"
                  type="button"
                  class="rounded-md border p-3 text-left transition-colors hover:bg-muted"
                  :class="groupFilter === (g.group_label ?? UNGROUPED_FILTER) ? 'bg-selection' : ''"
                  @click="groupFilter = groupFilter === (g.group_label ?? UNGROUPED_FILTER) ? ALL_GROUPS_FILTER : (g.group_label ?? UNGROUPED_FILTER)"
                >
                  <p class="truncate text-sm font-medium">{{ groupDisplay(g.group_label) }}</p>
                  <p class="mt-1 text-xs text-muted-foreground">
                    {{ t('assessmentSession.groups.average', { score: g.average_score ?? '—', rate: formatRate(g.average_rate) }) }}
                  </p>
                  <p class="text-xs text-muted-foreground">
                    {{ t('assessmentSession.groups.fullMarksRate', { rate: formatRate(g.full_marks_rate) }) }}
                    · {{ t('assessmentSession.groups.graded', { graded: g.graded_count, total: g.participant_count }) }}
                  </p>
                </button>
              </div>
            </div>
            <div class="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
              <div class="flex flex-wrap items-center gap-2">
                <p>{{ t('assessmentSession.kpStats.summaryHint', { count: kpStatistics.participation_count }) }}</p>
                <Badge v-if="kpStatistics.untagged_item_count > 0" variant="outline">
                  {{ t('assessmentSession.kpStats.untaggedNotice', { count: kpStatistics.untagged_item_count }) }}
                </Badge>
              </div>
              <Button
                size="sm"
                :disabled="generatingRemedial"
                @click="generateClassRemedial"
              >
                <Loader2 v-if="generatingRemedial" class="mr-2 h-4 w-4 animate-spin" />
                <Sparkles v-else class="mr-2 h-4 w-4" />
                {{ groupFilter !== ALL_GROUPS_FILTER ? t('assessmentSession.kpStats.generateGroupRemedial') : t('assessmentSession.kpStats.generateRemedial') }}
              </Button>
            </div>
            <div class="overflow-x-auto rounded-md border">
              <Table class="min-w-max">
                <TableHeader>
                  <TableRow>
                    <TableHead>{{ t('assessmentSession.kpStats.name') }}</TableHead>
                    <TableHead class="w-24 text-center">{{ t('assessmentSession.kpStats.questionCount') }}</TableHead>
                    <TableHead class="w-48">{{ t('assessmentSession.kpStats.scoreRate') }}</TableHead>
                    <TableHead class="w-36 text-center">{{ t('assessmentSession.kpStats.earnedPossible') }}</TableHead>
                    <TableHead class="w-24 text-center">{{ t('assessmentSession.kpStats.errorRate') }}</TableHead>
                    <TableHead class="w-24 text-center">{{ t('assessmentSession.kpStats.gradedInstances') }}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  <TableRow v-for="kp in kpStatistics.knowledge_points" :key="kp.knowledge_point_id">
                    <TableCell class="font-medium">{{ kp.name }}</TableCell>
                    <TableCell class="text-center">{{ kp.question_count }}</TableCell>
                    <TableCell>
                      <div class="flex items-center gap-2">
                        <div class="h-2 flex-1 overflow-hidden rounded-full bg-muted">
                          <div
                            class="h-full rounded-full transition-all"
                            :class="scoreRateBarClass(kp.score_rate)"
                            :style="{ width: `${scoreRatePercent(kp.score_rate)}%` }"
                          />
                        </div>
                        <span class="w-12 text-right font-mono text-xs">{{ formatRate(kp.score_rate) }}</span>
                      </div>
                    </TableCell>
                    <TableCell class="text-center font-mono text-xs">
                      {{ kp.earned_score }} / {{ kp.possible_score }}
                    </TableCell>
                    <TableCell class="text-center">{{ formatRate(kp.error_rate) }}</TableCell>
                    <TableCell class="text-center">{{ kp.graded_instances }}</TableCell>
                  </TableRow>
                </TableBody>
              </Table>
              <p v-if="kpStatistics.knowledge_points.length === 0" class="py-10 text-center text-sm text-muted-foreground">
                {{ t('assessmentSession.kpStats.empty') }}
              </p>
            </div>
          </template>
        </TabsContent>
      </Tabs>
    </div>

    <AssignCompositionDialog
      v-if="session"
      v-model:open="reassignOpen"
      :space="spaceOf(session)"
      :reassign="reassignTarget"
      @created="onReassigned"
    />

    <AlertDialog v-model:open="finalizeConfirmOpen">
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{{ t('assessmentSession.finalizeDialog.title') }}</AlertDialogTitle>
          <AlertDialogDescription>
            {{ t('assessmentSession.finalizeDialog.description') }}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel :disabled="transitioning">{{ t('assessmentSession.finalizeDialog.cancel') }}</AlertDialogCancel>
          <AlertDialogAction :disabled="transitioning" @click="confirmFinalize">
            <Loader2 v-if="transitioning" class="mr-2 h-4 w-4 animate-spin" />
            {{ t('assessmentSession.finalizeDialog.confirm') }}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>

    <Dialog v-model:open="importDialogOpen">
      <DialogContent class="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{{ t('assessmentSession.importDialog.title') }}</DialogTitle>
          <DialogDescription class="truncate">
            {{ importFile?.name }}
          </DialogDescription>
        </DialogHeader>

        <div v-if="previewingImport" class="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground">
          <Loader2 class="h-5 w-5 animate-spin" />
          {{ t('assessmentSession.importDialog.validating') }}
        </div>
        <div v-else-if="importPreview" class="space-y-4">
          <div v-if="importPreview.valid" class="grid grid-cols-3 border-y py-4 text-center">
            <div>
              <p class="text-xl font-semibold">{{ importPreview.changed_rows }}</p>
              <p class="text-xs text-muted-foreground">{{ t('assessmentSession.importDialog.changedRows') }}</p>
            </div>
            <div>
              <p class="text-xl font-semibold">{{ importPreview.changed_scores }}</p>
              <p class="text-xs text-muted-foreground">{{ t('assessmentSession.importDialog.changedScores') }}</p>
            </div>
            <div>
              <p class="text-xl font-semibold">{{ importPreview.unchanged_rows }}</p>
              <p class="text-xs text-muted-foreground">{{ t('assessmentSession.importDialog.unchangedRows') }}</p>
            </div>
          </div>
          <div v-else class="max-h-64 overflow-y-auto border-y py-2">
            <div
              v-for="(item, index) in importPreview.errors"
              :key="`${item.row}-${item.field}-${index}`"
              class="flex gap-2 px-2 py-2 text-sm"
            >
              <AlertTriangle class="mt-0.5 h-4 w-4 shrink-0 text-warning" />
              <span>{{ t('assessmentSession.importDialog.errorLine', { row: item.row, field: item.field, message: item.message }) }}</span>
            </div>
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" :disabled="applyingImport" @click="importDialogOpen = false">
            {{ t('assessmentSession.importDialog.cancel') }}
          </Button>
          <Button
            :disabled="previewingImport || applyingImport || !importPreview?.valid || importPreview.changed_scores === 0"
            @click="applyImport"
          >
            <Loader2 v-if="applyingImport" class="mr-2 h-4 w-4 animate-spin" />
            <Upload v-else class="mr-2 h-4 w-4" />
            {{ t('assessmentSession.importDialog.confirm') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
