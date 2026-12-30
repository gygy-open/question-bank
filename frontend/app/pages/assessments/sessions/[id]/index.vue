<script setup lang="ts">
// 任务(投放)详情:概览 / 成绩册(追加式录分)/ 题目统计 / 知识点诊断。
// 逐行草稿,只提交相较已加载行发生变化的题目;乐观锁冲突(409)统一 toast 后刷新当前页。
// 按 id 访问,写权限由任务归属空间决定;多班联考时成绩册与统计可按班级筛选,
// 知识点诊断附各班对比,并可针对全员或单个班级生成巩固卷。
import { ref, computed, watch, nextTick, onActivated, onMounted, onBeforeUnmount, onDeactivated } from 'vue'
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
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  ArrowLeft,
  Camera,
  PenLine,
  Loader2,
  Lock,
  LockOpen,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  Download,
  Ellipsis,
  FileDown,
  Upload,
  Sparkles,
  Send,
  Tags,
} from '@lucide/vue'
import { toast } from 'vue-sonner'
import AssignCompositionDialog, { type ReassignTarget } from '~/components/assessments/AssignCompositionDialog.vue'
import AttendanceMenu from '~/components/assessments/AttendanceMenu.vue'
import HomeworkMarkPanel from '~/components/assessments/HomeworkMarkPanel.vue'
import HomeworkOriginals from '~/components/assessments/HomeworkOriginals.vue'
import KnowledgePointsDialog from '~/components/assessments/KnowledgePointsDialog.vue'
import CaptureButton from '~/components/assessments/CaptureButton.vue'
import ExportStudentFieldsItem from '~/components/ExportStudentFieldsItem.vue'
import CaptureDialog from '~/components/assessments/CaptureDialog.vue'
import PendingStackBanner from '~/components/assessments/PendingStackBanner.vue'
import { useAssessments, AssessmentConflictError } from '~/composables/useAssessments'
import { summarizeStacks } from '~/lib/captureStack'
import { ALL_GROUPS_FILTER, groupFilterQuery, spaceOf, UNGROUPED_FILTER } from '~/lib/assessments'
import { questionTypeDisplayLabel } from '~/lib/answerFormat'
import { isMarkedHomework, questionLabel } from '~/lib/homework'
import { getApiErrorDetail } from '~/lib/apiErrors'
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
const homework = useHomework()
const captureBatches = useCaptureBatches()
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
// 从“存进题库”返回时直接回到题目统计
const activeTab = ref(route.query.tab === 'statistics' ? 'statistics' : 'overview')

const GRADING_VARIANTS: Record<GradingStatus, 'secondary' | 'default' | 'outline'> = {
  not_started: 'outline',
  in_progress: 'default',
  finalized: 'secondary',
}
const ATTENDANCE_VARIANTS: Record<string, 'secondary' | 'default' | 'outline' | 'destructive'> = {
  present: 'default',
  absent: 'destructive',
  excused: 'secondary',
  not_submitted: 'destructive',
}

function gradingMeta(status: string) {
  const variant = GRADING_VARIANTS[status as GradingStatus] ?? 'outline'
  return { label: status in GRADING_VARIANTS ? t(`assessments.gradingStatus.${status}`) : status, variant }
}
function attendanceMeta(status: string) {
  const variant = ATTENDANCE_VARIANTS[status] ?? 'secondary'
  return { label: status in ATTENDANCE_VARIANTS ? t(`assessmentSession.attendance.${status}`) : status, variant }
}

/** 题目不在系统里的作业:用“记错题”代替成绩册,不显示分数。 */
const isMarked = computed(() => isMarkedHomework(session.value?.items ?? []))
const knowledgePointsOpen = ref(false)
/** 已存进题库的题:条目 id → 题目 id。 */
const linkedQuestions = computed(() => new Map((session.value?.items ?? []).map((i) => [i.id, i.source_question_id])))
/** 取消关联:题库里的题保留,错题本里的记录随之移除;重新关联即可恢复。 */
async function unlinkQuestion(itemId: number) {
  try {
    await homework.linkQuestion(sessionId.value, itemId, null)
    await loadSession({ silent: true })
    toast.success(t('homework.save.unlinkedDone'))
  } catch (e) {
    toast.error(getApiErrorDetail(e, t('homework.save.unlinkFailed')))
  }
}
async function onKnowledgePointsSaved() {
  kpStatisticsLoaded.value = false
  await loadKpStatistics()
}

const gradingStatus = computed<string | null>(() => session.value?.grading_status ?? null)
const isNotStarted = computed(() => gradingStatus.value === 'not_started')
const isInProgress = computed(() => gradingStatus.value === 'in_progress')
const isFinalized = computed(() => gradingStatus.value === 'finalized')
// 未录分 / 录分中都可直接录分;首笔成绩写入时后端自动进入“录分中”,只有完成批改后只读
const canEditGrades = computed(() => canEditScores.value && !isFinalized.value)

/** 已完整录分人数(应评且每题都有分),用于统计页“实时”提示。 */
const fullyGradedCount = computed(() => {
  const s = session.value
  if (!s) return 0
  const itemCount = s.item_count ?? s.items.length
  return s.participants.filter(
    (p) => p.attendance_status === 'present' && p.status !== 'withdrawn' && (p.attempts[0]?.graded_count ?? 0) >= itemCount,
  ).length
})
const gradableCount = computed(
  () => session.value?.participants.filter((p) => p.attendance_status === 'present' && p.status !== 'withdrawn').length ?? 0,
)

function formatTime(iso: string | null): string {
  if (!iso) return '—'
  return formatDateTime(iso)
}

// -------------------------------------------------------------- 加载 session //
/** 还没核对完的整叠答卷。 */
const pendingStacks = ref({ batches: 0, pages: 0 })
async function loadPendingStacks() {
  await ensureTeams()
  if (!canEditScores.value) return
  try {
    pendingStacks.value = summarizeStacks(await captureBatches.list(sessionId.value))
  } catch {
    // 只是提示信息
  }
}

/** silent=true 时后台刷新(不显示整页 loading,避免切 tab 时闪烁)。 */
async function loadSession(opts: { silent?: boolean } = {}) {
  if (!Number.isFinite(sessionId.value)) return
  if (!opts.silent) loading.value = true
  error.value = false
  try {
    const first = session.value == null
    session.value = await api.getSession(sessionId.value)
    void loadPendingStacks()
    overviewStale.value = false
    // 作业打开后最常做的是记错题
    if (first && isMarked.value && !isFinalized.value && route.query.tab == null) activeTab.value = 'gradebook'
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

/** 撤销“完成批改”:回到录分中,可继续改分(后端记录操作人与时间)。可逆操作,不弹确认。 */
async function reopenGrading() {
  if (transitioning.value) return
  transitioning.value = true
  try {
    session.value = await api.reopenGrading(sessionId.value)
    toast.success(t('assessmentSession.toast.reopened'))
    await refreshData()
  } catch (e) {
    if (e instanceof AssessmentConflictError) {
      toast.error(t('assessmentSession.toast.conflict', { detail: e.detail || t('assessmentSession.toast.statusChanged') }))
      await loadSession()
    } else {
      toast.error(getApiErrorDetail(e, t('assessmentSession.toast.actionFailed')))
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
  /** 保存进行中又有新改动:本次完成后立即再存一次。 */
  resave: boolean
  /** 最近一次保存失败(非冲突),状态列显示重试。 */
  error: boolean
  /** 本页会话内至少成功保存过一次,状态列显示“已保存”。 */
  saved: boolean
  /** 进行中的保存,用于离开页面前等待。 */
  pending: Promise<void> | null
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
    resave: false,
    error: false,
    saved: false,
    pending: null,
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

// region 自动保存 / 防误改
//
// 保存时机:离开单元格(回车 / Tab / 点别处)立即保存;仍停留在格子里时,停止输入约 1 秒也会保存。
// 同一行的请求串行发出(attempt.revision 乐观锁),保存进行中的新改动在本次完成后再补存一次。
// 防误改:已有分数的格子默认只读,双击或回车才进入编辑;修改已有分数后给出带“撤销”的提示。
// 离开保护:站内跳转 / 翻页 / 切班级前先等保存完成;关闭标签页时若仍有未保存内容,浏览器会提示。

const IDLE_SAVE_MS = 1000

/** 正在编辑的单元格 `${participation_id}:${item_id}`;为空表示没有格子处于编辑态。 */
const editingCell = ref<string | null>(null)
const rowTimers = new Map<number, ReturnType<typeof setTimeout>>()
const gradebookTable = ref<HTMLElement | null>(null)

function cellKey(draft: RowDraft, itemId: number): string {
  return `${draft.participation_id}:${itemId}`
}

/** 已有分数且未处于编辑态的格子只读,防止误触改分。 */
function cellLocked(draft: RowDraft, itemId: number): boolean {
  return (draft.original[itemId] ?? '') !== '' && editingCell.value !== cellKey(draft, itemId)
}

function startEdit(draft: RowDraft, itemId: number, event?: Event) {
  if (!rowEditable(draft)) return
  editingCell.value = cellKey(draft, itemId)
  const input = event?.target as HTMLInputElement | undefined
  void nextTick(() => input?.select())
}

function onCellFocus(draft: RowDraft, itemId: number) {
  // 空格子获得焦点即可直接输入
  if (rowEditable(draft) && (draft.original[itemId] ?? '') === '') editingCell.value = cellKey(draft, itemId)
}

function onCellBlur(draft: RowDraft, itemId: number) {
  if (editingCell.value === cellKey(draft, itemId)) editingCell.value = null
  scheduleSave(draft, 0)
}

function onCellInput(draft: RowDraft) {
  draft.error = false
  scheduleSave(draft, IDLE_SAVE_MS)
}

function onCellKeydown(event: KeyboardEvent, draft: RowDraft, itemId: number, rowIndex: number) {
  const key = cellKey(draft, itemId)
  if (event.key === 'Enter') {
    event.preventDefault()
    if (editingCell.value !== key) {
      startEdit(draft, itemId, event)
      return
    }
    // 提交本格并跳到下一位学生的同一题,便于按题竖着录
    editingCell.value = null
    scheduleSave(draft, 0)
    focusCell(rowIndex + 1, itemId)
  } else if (event.key === 'Escape' && editingCell.value === key) {
    event.preventDefault()
    draft.values[itemId] = draft.original[itemId] ?? ''
    editingCell.value = null
  }
}

function focusCell(rowIndex: number, itemId: number) {
  const next = drafts.value[rowIndex]
  if (!next) return
  const el = gradebookTable.value?.querySelector<HTMLInputElement>(`[data-cell="${cellKey(next, itemId)}"]`)
  el?.focus()
}

function scheduleSave(draft: RowDraft, delay: number) {
  const timer = rowTimers.get(draft.participation_id)
  if (timer) clearTimeout(timer)
  rowTimers.set(
    draft.participation_id,
    setTimeout(() => {
      rowTimers.delete(draft.participation_id)
      void saveRow(draft)
    }, delay),
  )
}

/** 待保存(有效)的改动;无效格保持红框,不提交。 */
function savableItems(draft: RowDraft): Array<{ item_id: number; score: number | null }> {
  return changedItems(draft).filter((it) => !cellInvalid(it.item_id, draft.values[it.item_id] ?? ''))
}

function saveRow(draft: RowDraft): Promise<void> {
  if (draft.attempt_id == null) return Promise.resolve()
  if (draft.saving) {
    draft.resave = true
    return draft.pending ?? Promise.resolve()
  }
  const items = savableItems(draft)
  if (items.length === 0) return Promise.resolve()
  draft.pending = doSaveRow(draft, items).finally(() => {
    draft.pending = null
  })
  return draft.pending
}

async function doSaveRow(draft: RowDraft, items: Array<{ item_id: number; score: number | null }>) {
  draft.saving = true
  draft.resave = false
  // 记录改动前的已保存值,用于“已将…改为…”提示与撤销
  const before = new Map(items.map((it) => [it.item_id, draft.original[it.item_id] ?? '']))
  const sent = new Map(items.map((it) => [it.item_id, (draft.values[it.item_id] ?? '').trim()]))
  try {
    const result = await api.appendGrades(draft.attempt_id!, {
      expected_revision: draft.attempt_revision,
      batch_id: genBatchId(),
      items,
    })
    draft.attempt_revision = result.revision
    draft.total_score = result.total_score
    draft.graded_count = result.graded_count
    for (const g of result.grades) {
      if (!sent.has(g.item_id)) continue
      const str = scoreToInput(g.score)
      draft.original[g.item_id] = str
      // 保存期间用户又改了这一格:保留新输入,稍后补存
      if ((draft.values[g.item_id] ?? '').trim() === sent.get(g.item_id)) draft.values[g.item_id] = str
    }
    draft.error = false
    draft.saved = true
    markDerivedStale()
    void loadSession({ silent: true })
    notifyChanges(draft, items, before)
  } catch (e) {
    if (e instanceof AssessmentConflictError) {
      toast.error(t('assessmentSession.toast.saveConflict', { detail: e.detail || t('assessmentSession.toast.dataChanged') }))
      await loadGradebook({ skipFlush: true })
      return
    }
    draft.error = true
    toast.error(getApiErrorDetail(e, t('assessmentSession.toast.saveFailed')))
    return
  } finally {
    draft.saving = false
  }
  if (draft.resave || savableItems(draft).length > 0) await saveRow(draft)
}

/** 修改已有分数(含清除)时提示并提供撤销;首次录入不打扰。 */
function notifyChanges(
  draft: RowDraft,
  items: Array<{ item_id: number; score: number | null }>,
  before: Map<number, string>,
) {
  const modified = items.filter((it) => (before.get(it.item_id) ?? '') !== '')
  if (modified.length === 0) return
  const first = modified[0]!
  const index = (gradebook.value?.items.findIndex((i) => i.id === first.item_id) ?? 0) + 1
  const from = before.get(first.item_id) ?? ''
  const to = draft.original[first.item_id] || t('assessmentSession.gradebook.emptyScore')
  const message =
    modified.length === 1
      ? t('assessmentSession.toast.scoreChanged', { name: draft.display_name, index, from, to })
      : t('assessmentSession.toast.scoresChanged', { name: draft.display_name, count: modified.length })
  toast.success(message, {
    action: {
      label: t('assessmentSession.toast.undo'),
      onClick: () => {
        for (const it of modified) draft.values[it.item_id] = before.get(it.item_id) ?? ''
        void saveRow(draft)
      },
    },
  })
}

/** 立即保存所有待保存的行并等待完成(翻页 / 切班级 / 离开页面前调用)。 */
async function flushAllSaves() {
  for (const [pid, timer] of rowTimers) {
    clearTimeout(timer)
    rowTimers.delete(pid)
  }
  await Promise.all(drafts.value.map((draft) => saveRow(draft)))
}

/** 是否仍有未保存(或保存中)的成绩。 */
const hasUnsavedGrades = computed(() =>
  drafts.value.some((draft) => draft.saving || savableItems(draft).length > 0),
)

function onBeforeUnload(event: BeforeUnloadEvent) {
  if (!hasUnsavedGrades.value) return
  void flushAllSaves()
  // 触发浏览器“离开此页?”提示,给保存请求留出时间
  event.preventDefault()
  event.returnValue = ''
}

onMounted(() => window.addEventListener('beforeunload', onBeforeUnload))
onBeforeUnmount(() => window.removeEventListener('beforeunload', onBeforeUnload))
onBeforeRouteLeave(async () => {
  await flushAllSaves()
})
onDeactivated(() => {
  void flushAllSaves()
})

type RowStatus = 'saving' | 'error' | 'dirty' | 'saved' | 'idle'

function rowStatus(draft: RowDraft): RowStatus {
  if (draft.saving) return 'saving'
  if (draft.error) return 'error'
  if (isRowDirty(draft)) return 'dirty'
  return draft.saved ? 'saved' : 'idle'
}

// endregion

async function loadGradebook(opts: { skipFlush?: boolean } = {}) {
  if (!Number.isFinite(sessionId.value)) return
  // 重建草稿会丢弃未保存的输入:先把待保存的成绩存掉(冲突重载时跳过)
  if (!opts.skipFlush && drafts.value.length) await flushAllSaves()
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

/** 出席状态影响统计口径与成绩册能否录分,全部重新取。 */
const markPanel = ref<InstanceType<typeof HomeworkMarkPanel> | null>(null)
/** 记错题后刷新概览人数;统计在切换过去时重新加载。 */
function onMarksChanged() {
  markDerivedStale()
  void loadSession({ silent: true })
}

async function onAttendanceChanged() {
  void markPanel.value?.reload()
  markDerivedStale()
  gradebookLoaded.value = false
  await loadSession({ silent: true })
  overviewStale.value = false
}

/** 录分后标记依赖成绩的派生数据为过期(统计、知识点诊断、概览计数)。 */
function markDerivedStale() {
  statisticsLoaded.value = false
  kpStatisticsLoaded.value = false
  overviewStale.value = true
}

// 按需加载:进入对应 tab 时,首次或数据已过期才拉取。
watch(activeTab, async (tab) => {
  // 先存完刚点的错题,统计才是最新的
  if (isMarked.value) await markPanel.value?.flush()
  if (tab === 'overview' && overviewStale.value) loadSession({ silent: true })
  if (tab === 'gradebook' && !isMarked.value && !gradebookLoaded.value && !gradebookLoading.value) loadGradebook()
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
const captureOpen = ref(false)
const { downloadPaper, isDownloading } = usePaperDownload()
const reassignTarget = computed<ReassignTarget | null>(() =>
  session.value
    ? {
        assessmentId: session.value.assessment_id,
        title: session.value.assessment_title ?? session.value.name,
        compositionVersionId: session.value.composition_version_id,
        marked: isMarked.value,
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
          <template v-if="session.composition">
            <NuxtLink
              :to="`/compositions/${session.owner_type === 'team' ? 'shared' : 'personal'}/${session.composition.id}/versions/${session.composition.version_no}`"
              class="hover:text-foreground hover:underline"
            >{{ t('assessmentSession.paper', { title: session.composition.title, version: session.composition.version_no }) }}</NuxtLink>
            ·
          </template>
          {{ isMarked ? t('assignDialog.paper.total', { count: session.item_count ?? session.items.length }) : t('assessmentSession.metaLine', { totalScore: session.total_score ?? '—', itemCount: session.item_count ?? 0 }) }}
        </p>
      </div>
      <template v-if="session">
        <Badge variant="outline">{{ t(`assessments.purpose.${session.purpose}`) }}</Badge>
        <Badge :variant="gradingMeta(session.grading_status).variant">
          {{ gradingMeta(session.grading_status).label }}
        </Badge>
      </template>
      <DropdownMenu v-if="session?.composition">
        <DropdownMenuTrigger as-child>
          <Button size="sm" variant="outline" class="shrink-0" :disabled="isDownloading(session.composition)" :title="t('assessmentSession.actions.downloadPaperTitle')">
            <Loader2 v-if="isDownloading(session.composition)" class="h-4 w-4 animate-spin sm:mr-2" />
            <FileDown v-else class="h-4 w-4 sm:mr-2" />
            <span class="hidden sm:inline">{{ t('assessmentSession.actions.downloadPaper') }}</span>
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem @click="downloadPaper(session.composition, 'docx')">{{ t('assessments.downloadPaper.word') }}</DropdownMenuItem>
          <DropdownMenuItem @click="downloadPaper(session.composition, 'latex')">{{ t('assessments.downloadPaper.latex') }}</DropdownMenuItem>
          <ExportStudentFieldsItem />
        </DropdownMenuContent>
      </DropdownMenu>
      <input ref="importInput" type="file" accept=".xlsx" class="hidden" @change="handleImportFile">
      <CaptureButton v-if="canEditGrades && session" :session-id="session.id" @capture="captureOpen = true" />
      <Button v-if="session" as-child size="sm" :variant="isMarked ? 'outline' : 'default'" class="shrink-0" :title="t('assessmentSession.actions.gradeTitle')">
        <NuxtLink :to="`/assessments/sessions/${session.id}/grading`">
          <PenLine class="h-4 w-4 sm:mr-2" />
          <span class="hidden sm:inline">{{ t('assessmentSession.actions.grade') }}</span>
        </NuxtLink>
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
      <Button
        v-if="canEditScores && isFinalized"
        size="sm"
        variant="outline"
        class="shrink-0"
        :disabled="transitioning"
        :title="t('assessmentSession.actions.reopenTitle')"
        @click="reopenGrading"
      >
        <Loader2 v-if="transitioning" class="h-4 w-4 animate-spin sm:mr-2" />
        <LockOpen v-else class="h-4 w-4 sm:mr-2" />
        <span class="hidden sm:inline">{{ t('assessmentSession.actions.reopen') }}</span>
      </Button>
      <DropdownMenu v-if="session">
        <DropdownMenuTrigger as-child>
          <Button size="icon-sm" variant="ghost" class="shrink-0" :aria-label="t('assessmentSession.actions.more')">
            <Loader2 v-if="exporting" class="h-4 w-4 animate-spin" />
            <Ellipsis v-else class="h-4 w-4" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem :disabled="exporting || loading" @click="exportExcel"><Download />{{ t('assessmentSession.actions.export') }}</DropdownMenuItem>
          <DropdownMenuItem v-if="canEditScores && !isFinalized" @click="selectImportFile"><Upload />{{ t('assessmentSession.actions.import') }}</DropdownMenuItem>
          <template v-if="canEditScores">
            <DropdownMenuSeparator />
            <DropdownMenuItem @click="reassignOpen = true"><Send />{{ t('assessments.reassign') }}</DropdownMenuItem>
          </template>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>

    <PendingStackBanner v-if="session && pendingStacks.batches" :session-id="session.id" :pending="pendingStacks" />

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
            <TabsTrigger value="gradebook">{{ t(isMarked ? 'homework.tab' : 'assessmentSession.tabs.gradebook') }}</TabsTrigger>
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
          <HomeworkOriginals v-if="isMarked" :session-id="session.id" :editable="canEditScores" />
          <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div class="rounded-md border p-3">
              <p class="text-xs text-muted-foreground">{{ t('assessmentSession.overview.participants') }}</p>
              <p class="text-lg font-semibold">{{ session.participants.length }}</p>
            </div>
            <div class="rounded-md border p-3">
              <p class="text-xs text-muted-foreground">{{ t('assessmentSession.overview.items') }}</p>
              <p class="text-lg font-semibold">{{ session.item_count ?? session.items.length }}</p>
            </div>
            <div v-if="!isMarked" class="rounded-md border p-3">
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
                    <AttendanceMenu
                      :participation-id="p.id"
                      :name="p.display_name ?? '—'"
                      :status="p.attendance_status"
                      :graded-count="p.attempts[0]?.graded_count ?? 0"
                      :editable="canEditGrades"
                      @changed="onAttendanceChanged"
                    />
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
        <!-- 记错题面板保持挂载:切到统计时不丢未保存的改动 -->
        <TabsContent value="gradebook" class="flex-1" :class="activeTab === 'gradebook' ? '' : 'hidden'" :force-mount="isMarked || undefined">
          <HomeworkMarkPanel
            v-if="isMarked"
            ref="markPanel"
            :session-id="session.id"
            :group="groupFilter"
            :editable="canEditGrades"
            :show-group="groupOptionCount > 1"
            @changed="onMarksChanged"
          />
          <div v-else-if="gradebookLoading" class="flex justify-center py-16">
            <Loader2 class="h-6 w-6 animate-spin text-muted-foreground" />
          </div>

          <div v-else-if="gradebookError" class="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted-foreground">
            <AlertTriangle class="h-5 w-5 text-warning" />
            <span>{{ t('assessmentSession.gradebook.loadFailed') }}</span>
            <Button size="sm" variant="outline" @click="loadGradebook">{{ t('assessmentSession.retry') }}</Button>
          </div>

          <template v-else-if="gradebook">
            <p v-if="isFinalized" class="mb-3 rounded-md border border-dashed p-3 text-sm text-muted-foreground">
              {{ canEditScores ? t('assessmentSession.gradebook.finalizedHintEditable') : t('assessmentSession.gradebook.finalizedHint') }}
            </p>
            <p v-else-if="canEditGrades" class="mb-3 text-xs text-muted-foreground">
              {{ t('assessmentSession.gradebook.autosaveHint') }}
            </p>

            <div ref="gradebookTable" class="overflow-x-auto rounded-md border">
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
                      <div class="flex flex-col items-center" :title="item.stem_preview || undefined">
                        <span>{{ t('assessmentSession.gradebook.questionHeader', { index: i + 1 }) }}</span>
                        <span class="text-xs font-normal text-muted-foreground">/ {{ item.max_score }}</span>
                      </div>
                    </TableHead>
                    <TableHead class="w-20 text-center">{{ t('assessmentSession.gradebook.totalScore') }}</TableHead>
                    <TableHead class="sticky right-0 z-20 w-12 bg-background text-center">
                      <span class="sr-only">{{ t('assessmentSession.gradebook.statusHeader') }}</span>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  <TableRow v-for="(draft, rowIndex) in drafts" :key="draft.participation_id">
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
                        :data-cell="cellKey(draft, item.id)"
                        class="h-8 w-full min-w-0 text-center tabular-nums"
                        :class="[
                          cellInvalid(item.id, draft.values[item.id] ?? '') ? 'border-destructive focus-visible:ring-destructive' : '',
                          rowEditable(draft) && cellLocked(draft, item.id) ? 'cursor-default border-transparent bg-transparent shadow-none' : '',
                        ]"
                        :readonly="cellLocked(draft, item.id)"
                        :title="rowEditable(draft) && cellLocked(draft, item.id)
                          ? t('assessmentSession.gradebook.editHint')
                          : t('assessmentSession.gradebook.maxScoreTitle', { score: item.max_score })"
                        :disabled="!rowEditable(draft)"
                        @focus="onCellFocus(draft, item.id)"
                        @blur="onCellBlur(draft, item.id)"
                        @dblclick="startEdit(draft, item.id, $event)"
                        @input="onCellInput(draft)"
                        @keydown="onCellKeydown($event, draft, item.id, rowIndex)"
                      />
                    </TableCell>
                    <TableCell class="w-20 text-center font-medium">
                      {{ draft.total_score ?? '—' }}
                    </TableCell>
                    <TableCell class="sticky right-0 z-10 w-12 bg-background text-center">
                      <Loader2
                        v-if="rowStatus(draft) === 'saving'"
                        class="mx-auto size-4 animate-spin text-muted-foreground"
                        :aria-label="t('assessmentSession.gradebook.statusSaving')"
                      />
                      <Button
                        v-else-if="rowStatus(draft) === 'error'"
                        variant="ghost"
                        size="icon-sm"
                        :aria-label="t('assessmentSession.gradebook.statusRetry')"
                        :title="t('assessmentSession.gradebook.statusRetry')"
                        @click="saveRow(draft)"
                      >
                        <AlertTriangle class="size-4 text-destructive" />
                      </Button>
                      <span
                        v-else-if="rowStatus(draft) === 'dirty'"
                        class="mx-auto block size-2 rounded-full bg-warning"
                        :title="rowHasInvalid(draft) ? t('assessmentSession.toast.invalidScores') : t('assessmentSession.gradebook.statusDirty')"
                        :aria-label="t('assessmentSession.gradebook.statusDirty')"
                      />
                      <CheckCircle2
                        v-else-if="rowStatus(draft) === 'saved'"
                        class="mx-auto size-4 text-success"
                        :aria-label="t('assessmentSession.gradebook.statusSaved')"
                      />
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
              {{ t('assessmentSession.liveHint', { graded: fullyGradedCount, total: gradableCount }) }}
              {{ t('assessmentSession.statistics.summaryHint', { count: statistics.participation_count }) }}
            </p>
            <div class="overflow-x-auto rounded-md border">
              <Table class="min-w-max">
                <TableHeader>
                  <TableRow>
                    <TableHead class="w-20 text-center">{{ t('assessmentSession.statistics.index') }}</TableHead>
                    <TableHead v-if="!isMarked">{{ t('assessmentSession.statistics.question') }}</TableHead>
                    <TableHead v-if="!isMarked" class="w-20 text-center">{{ t('assessmentSession.statistics.maxScore') }}</TableHead>
                    <TableHead class="w-28 text-center">{{ t('assessmentSession.statistics.gradedRatio') }}</TableHead>
                    <TableHead v-if="!isMarked" class="w-24 text-center">{{ t('assessmentSession.statistics.averageScore') }}</TableHead>
                    <TableHead class="w-24 text-center">{{ t(isMarked ? 'homework.wrongPeople' : 'assessmentSession.statistics.incorrectCount') }}</TableHead>
                    <TableHead class="w-24 text-center">{{ t(isMarked ? 'homework.missRate' : 'assessmentSession.statistics.errorRate') }}</TableHead>
                    <TableHead class="w-24 text-center">{{ t(isMarked ? 'homework.rightPeople' : 'assessmentSession.statistics.fullMarksCount') }}</TableHead>
                    <TableHead v-if="isMarked" class="w-36"><span class="sr-only">{{ t('homework.save.column') }}</span></TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  <TableRow v-for="(it, i) in statistics.items" :key="it.item_id">
                    <TableCell class="text-center text-muted-foreground">{{ questionLabel(it, i) }}</TableCell>
                    <TableCell v-if="!isMarked" class="max-w-md">
                      <p class="truncate text-sm" :title="it.stem_preview">{{ it.stem_preview || '—' }}</p>
                      <p v-if="it.item_type" class="text-xs text-muted-foreground">{{ questionTypeDisplayLabel(it.item_type) }}</p>
                    </TableCell>
                    <TableCell v-if="!isMarked" class="text-center">{{ it.max_score }}</TableCell>
                    <TableCell class="text-center">{{ it.graded_count }} / {{ statistics.participation_count }}</TableCell>
                    <TableCell v-if="!isMarked" class="text-center font-medium">{{ it.average_score ?? '—' }}</TableCell>
                    <TableCell class="text-center">{{ it.incorrect_count }}</TableCell>
                    <TableCell class="text-center">{{ formatRate(it.error_rate) }}</TableCell>
                    <TableCell class="text-center">{{ it.full_marks_count }}</TableCell>
                    <TableCell v-if="isMarked" class="text-right">
                      <DropdownMenu v-if="linkedQuestions.get(it.item_id)">
                        <DropdownMenuTrigger as-child>
                          <Button size="sm" variant="ghost">{{ t('homework.save.saved') }}<ChevronDown class="size-4" /></Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end">
                          <DropdownMenuItem @click="router.push(`/questions/${linkedQuestions.get(it.item_id)}`)">{{ t('homework.save.view') }}</DropdownMenuItem>
                          <template v-if="canEditScores">
                            <DropdownMenuItem @click="router.push(`/assessments/sessions/${sessionId}/questions/${it.item_id}`)">{{ t('homework.save.change') }}</DropdownMenuItem>
                            <DropdownMenuItem @click="unlinkQuestion(it.item_id)">{{ t('homework.save.unlink') }}</DropdownMenuItem>
                          </template>
                        </DropdownMenuContent>
                      </DropdownMenu>
                      <Button v-else-if="canEditScores" as-child size="sm" variant="outline">
                        <NuxtLink :to="`/assessments/sessions/${sessionId}/questions/${it.item_id}`">{{ t('homework.save.action') }}</NuxtLink>
                      </Button>
                    </TableCell>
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
                <p>{{ t('assessmentSession.liveHint', { graded: fullyGradedCount, total: gradableCount }) }}</p>
                <p>{{ t('assessmentSession.kpStats.summaryHint', { count: kpStatistics.participation_count }) }}</p>
                <Badge v-if="kpStatistics.untagged_item_count > 0" variant="outline">
                  {{ t('assessmentSession.kpStats.untaggedNotice', { count: kpStatistics.untagged_item_count }) }}
                </Badge>
              </div>
              <Button v-if="isMarked && canEditScores" size="sm" variant="outline" class="ml-auto" @click="knowledgePointsOpen = true">
                <Tags class="mr-2 h-4 w-4" />{{ t('homework.knowledgePoints.edit') }}
              </Button>
              <Button
                v-if="!isMarked || [...linkedQuestions.values()].some((id) => id != null)"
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

    <CaptureDialog v-if="session" v-model:open="captureOpen" :session-id="session.id" :ai-available="!isMarked" />
    <KnowledgePointsDialog
      v-if="session && isMarked && kpStatistics"
      v-model:open="knowledgePointsOpen"
      :session-id="session.id"
      :items="session.items"
      :current="kpStatistics.knowledge_points"
      @saved="onKnowledgePointsSaved"
    />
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
            <span v-if="pendingStacks.batches" class="mt-2 block text-warning-soft-foreground">{{ t('captureStack.banner.finalize', pendingStacks) }}</span>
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
