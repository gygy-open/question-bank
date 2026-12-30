<script setup lang="ts">
// 批改页:左侧学生名单与收卷 / 批改进度,中间答卷照片,右侧逐题给分。
// 开启 AI 阅卷后显示逐题建议分,老师采纳、改分或一键确认后才成为成绩。
// 没有照片也可以直接打分。成绩仍经 grades 接口追加写入(attempt.revision 乐观锁),
// 离开输入框或切换学生时自动保存;同一份答卷的保存请求串行发出。
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowRightLeft, Camera, CheckCheck, ChevronLeft, ChevronRight, Ellipsis, Eraser, ImagePlus, Layers, ScanText, Sparkles, UserRoundPen, ZoomIn, ZoomOut } from '@lucide/vue'
import { toast } from 'vue-sonner'
import AiGradingBar from '~/components/assessments/AiGradingBar.vue'
import AnswerSheetPage from '~/components/assessments/AnswerSheetPage.vue'
import AttendanceMenu from '~/components/assessments/AttendanceMenu.vue'
import CaptureButton from '~/components/assessments/CaptureButton.vue'
import CaptureDialog from '~/components/assessments/CaptureDialog.vue'
import MarkChips from '~/components/assessments/MarkChips.vue'
import PendingStackBanner from '~/components/assessments/PendingStackBanner.vue'
import SheetMoveDialog from '~/components/assessments/SheetMoveDialog.vue'
import SuggestionHint from '~/components/assessments/SuggestionHint.vue'
import StudentAnswer from '~/components/assessments/StudentAnswer.vue'
import GradingItemReference from '~/components/assessments/GradingItemReference.vue'
import PageHeader from '~/components/PageHeader.vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { getApiErrorDetail, isRevisionConflict } from '@/lib/apiErrors'
import { questionTypeDisplayLabel } from '@/lib/answerFormat'
import { generateNodeId } from '@/lib/compositionDocument'
import { fillMarks, isMarkedHomework, toMark, type Marks } from '@/lib/homework'
import {
  collectState,
  isScoreInputValid,
  nextNeedingReview,
  PhotoDecodeError,
  preparePhoto,
  summarizeAiGrading,
} from '@/lib/submissions'
import type { StatusKind } from '@/lib/status'
import type { AttemptGradeResult, AttendanceStatus, GradingItem, SessionDetail } from '@/types/assessment'
import type { AnswerContent, AnswerSetResult, GradeSuggestion, SubmissionDetail, SubmissionOverview, SubmissionPage, SubmissionParticipant } from '@/types/submission'
import { undoToast } from '@/lib/undoToast'

definePageMeta({ documentLayout: true, keepalive: false })

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const api = useAssessments()
const submissions = useSubmissions()
const { canManageOwner, ensureTeams } = useTeachingSpace()

const sessionId = Number(route.params.id)
const session = ref<SessionDetail | null>(null)
const overview = ref<SubmissionOverview | null>(null)
/** 题目与标准答案;取不到时退回题干摘要,不影响打分。 */
const references = ref<Map<number, GradingItem>>(new Map())
const detail = ref<SubmissionDetail | null>(null)
const loadFailed = ref(false)
const detailFailed = ref(false)
const currentId = ref<number | null>(null)

const participants = computed(() => overview.value?.participants ?? [])
const currentIndex = computed(() => participants.value.findIndex((p) => p.attempt_id === currentId.value))
const current = computed<SubmissionParticipant | null>(() => participants.value[currentIndex.value] ?? null)
const finalized = computed(() => overview.value?.grading_status === 'finalized')
const canEdit = computed(() => canManageOwner(session.value) && !finalized.value)
const canScore = computed(() => canEdit.value && current.value?.attendance_status === 'present')
const items = computed(() => session.value?.items ?? [])
/** 题目不在系统里的作业:点题号记对错,不逐题打分,也没有 AI 阅卷。 */
const isMarkedWork = computed(() => isMarkedHomework(items.value))
const marks = computed<Marks>(() => Object.fromEntries(items.value.map((i) => [i.id, toMark(values.value[i.id] ?? null)])))
const gradable = computed(() => participants.value.filter((p) => p.attendance_status === 'present'))
const gradedCount = computed(() => gradable.value.filter((p) => isGraded(p)).length)
const pageCount = computed(() => participants.value.reduce((sum, p) => sum + p.page_count, 0))
const showGroups = computed(() => new Set(participants.value.map((p) => p.group_label)).size > 1)

function isGraded(p: SubmissionParticipant): boolean {
  return p.graded_count >= (overview.value?.item_count ?? 0)
}

function glyph(p: SubmissionParticipant): StatusKind {
  if (isGraded(p)) return 'done'
  return p.graded_count > 0 ? 'progress' : 'todo'
}

function participantMeta(p: SubmissionParticipant): string {
  if (p.attendance_status !== 'present') return t(`assessmentSession.attendance.${p.attendance_status}`)
  if (p.review_count > 0) return t('aiGrading.review', { count: p.review_count })
  const recognition = p.recognition?.status
  if (recognition === 'pending') return t('aiGrading.status.queued')
  if (recognition === 'processing') return t('aiGrading.status.running')
  if (recognition === 'failed') return t('aiGrading.status.failed')
  if (p.confirmable_count > 0) return t('aiGrading.status.confirmable', { count: p.confirmable_count })
  const state = collectState(p)
  return state === 'none' ? t('capture.state.none') : t(`capture.state.${state}`, { count: p.page_count })
}

// region 加载与切换学生

async function load() {
  loadFailed.value = false
  try {
    await ensureTeams()
    ;[session.value, overview.value] = await Promise.all([api.getSession(sessionId), submissions.getOverview(sessionId)])
    if (canManageOwner(session.value)) void loadReferences()
    const wanted = Number(route.query.attempt)
    const start = participants.value.find((p) => p.attempt_id === wanted)
      // 默认从第一份已收卷但没批完的开始,其次是第一个没批完的
      ?? gradable.value.find((p) => p.page_count > 0 && !isGraded(p))
      ?? gradable.value.find((p) => !isGraded(p))
      ?? participants.value[0]
    if (start) await select(start.attempt_id)
  } catch {
    loadFailed.value = true
  }
}

async function loadReferences() {
  try {
    const rows = await api.getGradingItems(sessionId)
    references.value = new Map(rows.map((row) => [row.item_id, row]))
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('grading.reference.loadFailed')))
  }
}

/** 标为缺席 / 请假或改回出席后,输入框是否可用与班级进度都会变化。 */
async function onAttendanceChanged(status: AttendanceStatus) {
  if (current.value) current.value.attendance_status = status
  await refreshOverview()
  await nextTick()
  if (canScore.value) focusFirstEmpty()
}

async function refreshOverview() {
  try {
    overview.value = await submissions.getOverview(sessionId)
  } catch {
    // 名单进度是辅助信息,失败时保留旧数据
  }
}

async function select(attemptId: number) {
  if (attemptId === currentId.value) return
  // 先存完当前学生的分数;没存上时留在原处,避免丢失输入
  if (!(await flush())) {
    toast.error(t('grading.toast.unsaved'))
    return
  }
  currentId.value = attemptId
  void router.replace({ query: { ...route.query, attempt: String(attemptId) } })
  await loadDetail()
  void refreshOverview()
}

async function loadDetail() {
  const attemptId = currentId.value
  if (attemptId == null) return
  detail.value = null
  detailFailed.value = false
  try {
    const result = await submissions.getSubmission(attemptId)
    // 快速连续切换时丢弃过期的响应
    if (currentId.value !== attemptId) return
    detail.value = result
    resetDrafts(result.attempt)
    await nextTick()
    focusFirstEmpty()
  } catch {
    if (currentId.value === attemptId) detailFailed.value = true
  }
}

async function reloadPages() {
  const attemptId = currentId.value
  if (attemptId == null) return
  try {
    const result = await submissions.getSubmission(attemptId)
    // 只更新照片与识别结果,不动正在输入的分数
    if (currentId.value === attemptId && detail.value) {
      detail.value.pages = result.pages
      detail.value.recognition = result.recognition
      detail.value.suggestions = result.suggestions
      detail.value.answers = result.answers
    }
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('grading.toast.reloadFailed')))
  }
  await refreshOverview()
}

function step(offset: number) {
  const target = participants.value[currentIndex.value + offset]
  if (target) void select(target.attempt_id)
}

/** 手机正在收当前学生的卷时,新照片自动出现。 */
function onCaptureProgress(next: SubmissionOverview) {
  const before = current.value?.page_count
  overview.value = next
  if (current.value && current.value.page_count !== before) void reloadPages()
}

// endregion

// region 给分

const values = ref<Record<number, string>>({})
const saved = ref<Record<number, string>>({})
const revision = ref(0)
const saveState = ref<'idle' | 'saving' | 'saved' | 'error'>('idle')
const scorePanel = ref<HTMLElement | null>(null)
let queue: Promise<boolean> = Promise.resolve(true)

const toInput = (score: string | null) => (score == null ? '' : String(Number(score)))
const maxOf = (itemId: number) => Number(items.value.find((i) => i.id === itemId)?.max_score ?? 0)
const isValid = (itemId: number) => isScoreInputValid(values.value[itemId] ?? '', maxOf(itemId))
const changedIds = () =>
  items.value.map((i) => i.id).filter((id) => (values.value[id] ?? '').trim() !== (saved.value[id] ?? ''))
const total = computed(() =>
  Number(items.value.reduce((sum, i) => sum + (isValid(i.id) ? Number(values.value[i.id] || 0) : 0), 0).toFixed(2)),
)

function resetDrafts(attempt: AttemptGradeResult) {
  const next = Object.fromEntries(attempt.grades.map((g) => [g.item_id, toInput(g.score)]))
  values.value = { ...next }
  saved.value = { ...next }
  revision.value = attempt.revision
  saveState.value = 'idle'
}

/**
 * 保存全部有效改动;返回是否已没有未保存内容。
 * 请求排队串行发出(attempt.revision 乐观锁),失焦、点按钮、切换学生同时触发也不会互相冲突。
 */
function flush(): Promise<boolean> {
  queue = queue.then(async () => {
    let ids = changedIds()
    while (canScore.value && ids.length > 0) {
      const valid = ids.filter(isValid)
      // 只剩填错的分数:输入框已标红,不提交
      if (valid.length === 0 || !(await save(valid))) return false
      ids = changedIds()
    }
    return true
  })
  return queue
}

async function save(ids: number[]): Promise<boolean> {
  const attemptId = currentId.value
  if (attemptId == null) return true
  const sent = new Map(ids.map((id) => [id, (values.value[id] ?? '').trim()]))
  saveState.value = 'saving'
  try {
    const result = await api.appendGrades(attemptId, {
      expected_revision: revision.value,
      batch_id: generateNodeId(),
      items: ids.map((id) => ({ item_id: id, score: sent.get(id) === '' ? null : Number(sent.get(id)) })),
    })
    revision.value = result.revision
    for (const [id, value] of sent) saved.value[id] = value
    if (detail.value?.suggestions.length && currentId.value === attemptId) {
      detail.value.suggestions = detail.value.suggestions.filter((s) => !sent.get(s.item_id))
      void refreshOverview()
    }
    const row = participants.value.find((p) => p.attempt_id === attemptId)
    if (row) {
      row.graded_count = result.graded_count
      row.total_score = result.total_score
    }
    saveState.value = 'saved'
    return true
  } catch (error) {
    saveState.value = 'error'
    if (isRevisionConflict(error)) {
      // 其他老师改过这份答卷:以服务器上的最新成绩为准,提示后由老师核对
      toast.error(t('grading.toast.conflict'))
      await reloadGrades(attemptId)
    } else {
      toast.error(getApiErrorDetail(error, t('grading.toast.saveFailed')))
    }
    return false
  }
}

async function reloadGrades(attemptId: number) {
  try {
    const [fresh] = await Promise.all([submissions.getSubmission(attemptId), refreshOverview()])
    if (currentId.value !== attemptId) return
    detail.value = fresh
    resetDrafts(fresh.attempt)
  } catch {
    detailFailed.value = true
  }
}

function scoreInputs(): HTMLInputElement[] {
  return Array.from(scorePanel.value?.querySelectorAll<HTMLInputElement>('[data-score]') ?? [])
}

function focusFirstEmpty() {
  const inputs = scoreInputs()
  ;(inputs.find((el) => el.value === '') ?? inputs[0])?.focus()
}

/** 回车到下一题,最后一题回车进入下一位学生;↑↓ 在题目间移动。 */
async function onScoreKeydown(event: KeyboardEvent, index: number, itemId: number) {
  if (event.isComposing) return
  if (event.key === 'Escape') {
    values.value[itemId] = saved.value[itemId] ?? ''
    return
  }
  const offset = event.key === 'Enter' || event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0
  if (offset === 0) return
  event.preventDefault()
  const next = scoreInputs()[index + offset]
  if (next) next.focus()
  else if (event.key === 'Enter' && (await flush())) step(1)
}

function setScore(itemId: number, score: number, index: number) {
  values.value[itemId] = String(score)
  void flush()
  scoreInputs()[index + 1]?.focus()
}

function setMarks(next: Marks) {
  for (const [id, mark] of Object.entries(next)) values.value[Number(id)] = mark == null ? '' : String(mark)
  void flush()
}

function onBeforeUnload(event: BeforeUnloadEvent) {
  if (!canScore.value || changedIds().length === 0) return
  void flush()
  event.preventDefault()
  event.returnValue = ''
}

onBeforeRouteLeave(async () => {
  if (await flush()) return true
  return confirmAction({
    title: t('grading.leave.title'),
    description: t('grading.leave.hint'),
    confirmLabel: t('grading.leave.confirm'),
    destructive: true,
  })
})

// endregion

// region 学生作答

const answerBusy = ref(false)
const answerByItem = computed(() => new Map((detail.value?.answers ?? []).map((a) => [a.item_id, a])))

/** 更正作答;客观题由服务器按新作答改分,完成后可撤销(恢复原作答与原分数)。 */
async function setAnswer(itemId: number, answer: AnswerContent | null) {
  const attemptId = currentId.value
  if (attemptId == null) return
  const before = answerByItem.value.get(itemId) ?? null
  const beforeScore = saved.value[itemId] ?? ''
  if (!(await flush())) {
    toast.error(t('grading.toast.unsaved'))
    return
  }
  answerBusy.value = true
  try {
    await sendAnswer(attemptId, itemId, { answer })
  } catch (error) {
    if (isRevisionConflict(error)) {
      toast.error(t('grading.toast.conflict'))
      await reloadGrades(attemptId)
    } else {
      toast.error(getApiErrorDetail(error, t('studentAnswer.toast.failed')))
    }
    return
  } finally {
    answerBusy.value = false
  }
  const after = saved.value[itemId] ?? ''
  const message = after !== beforeScore
    ? t('studentAnswer.toast.rescored', { score: after === '' ? '—' : after })
    : t(answer ? 'studentAnswer.toast.saved' : before?.original ? 'studentAnswer.toast.restored' : 'studentAnswer.toast.cleared')
  undoToast(message, () =>
    sendAnswer(attemptId, itemId, {
      answer: before?.source === 'teacher' ? contentOf(before) : null,
      score: beforeScore === '' ? null : Number(beforeScore),
    }),
  )
}

function contentOf(answer: AnswerContent): AnswerContent {
  return { state: answer.state, choices: answer.choices, parts: answer.parts, text: answer.text }
}

/** 写入作答并更新界面;撤销时可能已切到别的学生,此时取那份答卷的最新版本号。 */
async function sendAnswer(attemptId: number, itemId: number, body: { answer: AnswerContent | null; score?: number | null }) {
  const isCurrent = currentId.value === attemptId
  if (isCurrent && !(await flush())) throw new Error('unsaved scores')
  const expected = isCurrent ? revision.value : (await submissions.getSubmission(attemptId)).attempt.revision
  const result = await submissions.setAnswer(attemptId, itemId, { expected_revision: expected, ...body })
  if (currentId.value === attemptId) applyAnswer(itemId, result)
  const row = participants.value.find((p) => p.attempt_id === attemptId)
  if (row) {
    row.graded_count = result.attempt.graded_count
    row.total_score = result.attempt.total_score
  }
  void refreshOverview()
}

function applyAnswer(itemId: number, result: AnswerSetResult) {
  revision.value = result.attempt.revision
  const score = toInput(result.attempt.grades.find((g) => g.item_id === itemId)?.score ?? null)
  values.value[itemId] = score
  saved.value[itemId] = score
  if (!detail.value) return
  detail.value.attempt = result.attempt
  detail.value.answers = [...detail.value.answers.filter((a) => a.item_id !== itemId), ...(result.answer ? [result.answer] : [])]
  if (score !== '') detail.value.suggestions = detail.value.suggestions.filter((s) => s.item_id !== itemId)
  // 撤销后分数清空,原先的 AI 建议重新待处理,取回来显示
  else void reloadPages()
}

// endregion

// region AI 阅卷

const AI_POLL_MS = 5000
const aiBusy = ref(false)
const aiSwitch = useAiGradingSwitch(() => sessionId)
const aiSummary = computed(() => summarizeAiGrading(participants.value))
const suggestionByItem = computed(() => new Map((detail.value?.suggestions ?? []).map((s) => [s.item_id, s])))
const recognizing = computed(() => ['pending', 'processing'].includes(detail.value?.recognition?.status ?? ''))
/** 当前学生可直接确认的建议:没有疑点,且该题还没有分数。 */
const confirmableHere = computed(() =>
  (detail.value?.suggestions ?? []).filter((s) => s.review_reason == null && s.score != null && (saved.value[s.item_id] ?? '') === ''),
)

/** 已有分数的题只在建议与成绩不同时才显示,供老师对照。 */
function visibleSuggestion(itemId: number): GradeSuggestion | null {
  const suggestion = suggestionByItem.value.get(itemId)
  if (!suggestion) return null
  const score = saved.value[itemId] ?? ''
  return score === '' || (suggestion.score != null && Number(suggestion.score) !== Number(score)) ? suggestion : null
}

async function toggleAi(on: boolean) {
  if (await (on ? aiSwitch.enable() : aiSwitch.disable())) await reloadPages()
}

async function runAi(action: () => Promise<unknown>, failed: string) {
  aiBusy.value = true
  try {
    await action()
  } catch (error) {
    toast.error(getApiErrorDetail(error, t(failed)))
  } finally {
    aiBusy.value = false
  }
  await reloadPages()
}

const recognizeAll = () => runAi(() => submissions.recognizeAll(sessionId), 'aiGrading.toast.recognizeFailed')

async function stopQueue() {
  await runAi(async () => {
    const { stopped } = await submissions.stopRecognition(sessionId)
    // 只停掉已排队的:开关还开着,之后新拍的仍会自动识别
    toast.success(t('aiGrading.toast.stopped', { count: stopped }))
  }, 'aiGrading.toast.stopFailed')
}

async function recognizeCurrent() {
  const attemptId = currentId.value
  if (attemptId != null) await runAi(() => submissions.recognizeAttempt(attemptId), 'aiGrading.toast.recognizeFailed')
}

async function confirmSuggestions(attemptId: number | null) {
  // 先存完手动输入的分数,避免与建议同时写同一份答卷
  if (!(await flush())) {
    toast.error(t('grading.toast.unsaved'))
    return
  }
  // 只确认界面上已经显示的建议;刚识别出来、还没看到的留到下一次
  const shown = attemptId == null
    ? overview.value?.latest_suggestion_id ?? 0
    : Math.max(0, ...confirmableHere.value.map((s) => s.id))
  aiBusy.value = true
  try {
    const result = await submissions.confirmSuggestions(sessionId, shown, attemptId)
    toast.success(t('aiGrading.toast.confirmed', { items: result.items, students: result.attempts }))
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('aiGrading.toast.confirmFailed')))
  } finally {
    aiBusy.value = false
  }
  if (currentId.value != null) await reloadGrades(currentId.value)
}

async function confirmRecognized() {
  const { confirmableItems, confirmableStudents, reviewItems } = aiSummary.value
  const ok = await confirmAction({
    title: t('aiGrading.confirmDialog.title', { items: confirmableItems, students: confirmableStudents }),
    description: t(reviewItems ? 'aiGrading.confirmDialog.hintWithReview' : 'aiGrading.confirmDialog.hint', { count: reviewItems }),
    confirmLabel: t('aiGrading.confirmDialog.confirm'),
  })
  if (ok) await confirmSuggestions(null)
}

async function goToReview() {
  const target = nextNeedingReview(participants.value, currentId.value)
  if (!target) return
  await select(target.attempt_id)
  await nextTick()
  const flagged = items.value.findIndex((i) => suggestionByItem.value.get(i.id)?.review_reason && !saved.value[i.id])
  if (flagged >= 0) scoreInputs()[flagged]?.focus()
}

/** 识别在后台进行,定时刷新名单;当前学生的识别状态变化时一并取回建议。 */
async function pollAi() {
  if (!overview.value?.ai_grading || finalized.value || captureOpen.value || aiBusy.value || document.hidden) return
  await refreshOverview()
  const row = current.value
  if (row && detail.value && row.recognition?.status !== detail.value.recognition?.status) await reloadPages()
}
const aiTimer = setInterval(() => void pollAi(), AI_POLL_MS)
onBeforeUnmount(() => clearInterval(aiTimer))

// endregion

// region 答卷照片

const ZOOM_STEPS = [50, 75, 100, 150, 200, 300]
const zoom = ref(100)
const captureOpen = ref(false)
const captureButton = ref<InstanceType<typeof CaptureButton> | null>(null)
const moveKind = ref<'reassign' | 'shift' | null>(null)
const uploading = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
const reassigning = ref<SubmissionPage | null>(null)
const reassignTarget = ref('')
const reassignOptions = computed(() => participants.value.filter((p) => p.attempt_id !== currentId.value))

function changeZoom(direction: 1 | -1) {
  zoom.value = ZOOM_STEPS[ZOOM_STEPS.indexOf(zoom.value) + direction] ?? zoom.value
}

async function onUpload(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  const attemptId = currentId.value
  if (attemptId == null || files.length === 0) return
  uploading.value = true
  try {
    for (const file of files) {
      await submissions.uploadPage(attemptId, await preparePhoto(file), generateNodeId())
    }
  } catch (error) {
    toast.error(
      error instanceof PhotoDecodeError ? t('capture.decodeFailed') : getApiErrorDetail(error, t('capture.uploadFailed')),
    )
  } finally {
    uploading.value = false
    // 电脑补传没有“完成”这一步,传完即可识别
    if (overview.value?.ai_grading) await recognizeCurrent()
    else await reloadPages()
  }
}

async function runPageAction(action: () => Promise<unknown>) {
  try {
    await action()
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('grading.toast.pageFailed')))
  }
  await reloadPages()
}

async function removePage(page: SubmissionPage) {
  const ok = await confirmAction({
    title: t('grading.page.deleteTitle'),
    description: t('grading.page.deleteHint'),
    confirmLabel: t('grading.page.delete'),
    destructive: true,
  })
  if (ok) await runPageAction(() => submissions.deletePage(page.id))
}

function openReassign(page: SubmissionPage) {
  reassignTarget.value = ''
  reassigning.value = page
}

async function confirmReassign() {
  const page = reassigning.value
  const target = Number(reassignTarget.value)
  if (!page || !target) return
  reassigning.value = null
  await runPageAction(() => submissions.updatePage(page.id, { attempt_id: target }))
}

async function clearAll() {
  const ok = await confirmAction({
    title: t('grading.clear.title', { count: pageCount.value }),
    description: t('grading.clear.hint'),
    confirmLabel: t('grading.clear.confirm'),
    destructive: true,
  })
  if (!ok) return
  try {
    const { deleted } = await submissions.clearAll(sessionId)
    toast.success(t('grading.clear.done', { count: deleted }))
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('grading.clear.failed')))
  }
  await reloadPages()
}

// endregion

watch(captureOpen, (value) => {
  if (!value) void reloadPages()
})
onMounted(() => {
  window.addEventListener('beforeunload', onBeforeUnload)
  void load()
})
onBeforeUnmount(() => window.removeEventListener('beforeunload', onBeforeUnload))
</script>

<template>
  <div class="flex flex-1 flex-col lg:min-h-0">
    <PageHeader
      :title="t('grading.title')"
      :breadcrumbs="[{ label: session?.name ?? t('assessmentSession.defaultTitle'), to: `/assessments/sessions/${sessionId}` }]"
    >
      <template #leading>
        <span v-if="overview" class="shrink-0 text-footnote text-muted-foreground">
          {{ t('grading.progress', { done: gradedCount, total: gradable.length }) }}
        </span>
      </template>
      <template #actions>
        <Button v-if="canEdit && !isMarkedWork && overview && !overview.ai_grading" variant="outline" size="sm" :disabled="aiSwitch.switching.value" @click="toggleAi(true)">
          <Sparkles class="size-4" /><span class="hidden sm:inline">{{ t('aiGrading.title') }}</span>
        </Button>
        <CaptureButton v-if="canEdit" :session-id="sessionId" ref="captureButton" @capture="captureOpen = true" />
        <DropdownMenu v-if="canManageOwner(session) && pageCount > 0">
          <DropdownMenuTrigger as-child>
            <Button variant="ghost" size="icon-sm" :aria-label="t('grading.more')"><Ellipsis class="size-4" /></Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <template v-if="canEdit && detail?.pages.length">
              <DropdownMenuItem @select="moveKind = 'reassign'"><UserRoundPen />{{ t('grading.sheet.reassign') }}</DropdownMenuItem>
              <DropdownMenuItem @select="moveKind = 'shift'"><ArrowRightLeft />{{ t('grading.sheet.shift') }}</DropdownMenuItem>
              <DropdownMenuSeparator />
            </template>
            <DropdownMenuItem variant="destructive" @select="clearAll"><Eraser />{{ t('grading.clear.action') }}</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </template>
    </PageHeader>

    <PendingStackBanner v-if="canEdit && overview?.pending_stacks.batches" :session-id="sessionId" :pending="overview.pending_stacks" />

    <AiGradingBar
      v-if="canEdit && overview?.ai_grading"
      :summary="aiSummary"
      :busy="aiBusy"
      :queued-ahead="overview.queued_ahead"
      :stalled="overview.queue_stalled"
      @confirm="confirmRecognized"
      @review="goToReview"
      @recognize="recognizeAll"
      @stop="stopQueue"
      @disable="toggleAi(false)"
    />

    <div v-if="loadFailed" class="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
      <StatusGlyph kind="attention" :size="24" />
      <p class="text-callout text-muted-foreground">{{ t('assessmentSession.loadFailed') }}</p>
      <Button variant="outline" size="sm" @click="load">{{ t('assessmentSession.retry') }}</Button>
    </div>
    <div v-else-if="!session || !overview" class="flex flex-1 items-center justify-center"><Spinner class="size-6" /></div>

    <div v-else class="flex flex-1 flex-col lg:min-h-0 lg:flex-row lg:overflow-hidden">
      <!-- 学生名单(宽屏) -->
      <nav class="qb-scroll hidden w-56 shrink-0 overflow-y-auto border-r border-border/60 p-2 lg:block" :aria-label="t('grading.students')">
        <button
          v-for="p in participants"
          :key="p.attempt_id"
          type="button"
          class="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          :class="p.attempt_id === currentId ? 'bg-selection' : ''"
          :aria-current="p.attempt_id === currentId ? 'true' : undefined"
          @click="select(p.attempt_id)"
        >
          <StatusGlyph :kind="glyph(p)" :size="14" />
          <span class="min-w-0 flex-1">
            <span class="block truncate text-callout">{{ p.display_name ?? '—' }}</span>
            <span class="block truncate text-caption text-muted-foreground">
              {{ showGroups && p.group_label ? `${p.group_label} · ` : '' }}{{ participantMeta(p) }}
            </span>
          </span>
          <span v-if="p.total_score != null" class="text-footnote tabular-nums text-muted-foreground">{{ Number(p.total_score) }}</span>
        </button>
      </nav>

      <!-- 答卷照片 -->
      <section class="flex min-w-0 flex-1 flex-col bg-muted/40 lg:min-h-0" :aria-label="t('grading.photos')">
        <div class="flex shrink-0 items-center gap-1 border-b border-border/60 bg-background px-3 py-1.5">
          <Button variant="ghost" size="icon-sm" :disabled="currentIndex <= 0" :aria-label="t('grading.previous')" :title="t('grading.previous')" @click="step(-1)">
            <ChevronLeft class="size-4" />
          </Button>
          <Button variant="ghost" size="icon-sm" :disabled="currentIndex >= participants.length - 1" :aria-label="t('grading.next')" :title="t('grading.next')" @click="step(1)">
            <ChevronRight class="size-4" />
          </Button>
          <Select :model-value="String(currentId ?? '')" @update:model-value="(v) => select(Number(v))">
            <SelectTrigger size="sm" class="min-w-0 flex-1 lg:hidden" :aria-label="t('grading.students')"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem v-for="p in participants" :key="p.attempt_id" :value="String(p.attempt_id)">{{ p.display_name ?? '—' }}</SelectItem>
            </SelectContent>
          </Select>
          <p class="hidden min-w-0 flex-1 truncate text-headline lg:block">
            {{ current?.display_name ?? '—' }}
            <span v-if="current?.identifier" class="text-footnote font-normal text-muted-foreground">{{ current.identifier }}</span>
          </p>
          <Button variant="ghost" size="icon-sm" :disabled="zoom === ZOOM_STEPS[0]" :aria-label="t('grading.zoomOut')" @click="changeZoom(-1)">
            <ZoomOut class="size-4" />
          </Button>
          <span class="w-11 text-center text-footnote tabular-nums text-muted-foreground">{{ zoom }}%</span>
          <Button variant="ghost" size="icon-sm" :disabled="zoom === ZOOM_STEPS.at(-1)" :aria-label="t('grading.zoomIn')" @click="changeZoom(1)">
            <ZoomIn class="size-4" />
          </Button>
          <Button v-if="canEdit" variant="ghost" size="icon-sm" :disabled="uploading || !detail" :aria-label="t('grading.upload')" :title="t('grading.upload')" @click="fileInput?.click()">
            <Spinner v-if="uploading" class="size-4" /><ImagePlus v-else class="size-4" />
          </Button>
          <Button
            v-if="canEdit && overview.ai_grading && detail?.pages.length"
            variant="ghost"
            size="icon-sm"
            :disabled="aiBusy || recognizing"
            :aria-label="t('aiGrading.recognizeAgain')"
            :title="t('aiGrading.recognizeAgain')"
            @click="recognizeCurrent"
          >
            <Spinner v-if="recognizing" class="size-4" /><ScanText v-else class="size-4" />
          </Button>
          <input ref="fileInput" type="file" accept="image/*" multiple class="hidden" @change="onUpload">
        </div>

        <div class="qb-scroll max-h-[60svh] min-h-0 flex-1 overflow-auto p-4 lg:max-h-none">
          <div v-if="detailFailed" class="flex flex-col items-center gap-3 py-16 text-center text-callout text-muted-foreground">
            {{ t('grading.detailFailed') }}
            <Button variant="outline" size="sm" @click="loadDetail">{{ t('assessmentSession.retry') }}</Button>
          </div>
          <div v-else-if="!detail" class="flex justify-center py-16"><Spinner class="size-5" /></div>
          <div v-else-if="detail.pages.length === 0" class="mx-auto flex max-w-sm flex-col items-center gap-3 py-16 text-center">
            <p class="text-headline">{{ t('grading.empty.title') }}</p>
            <p class="text-callout text-muted-foreground">{{ t(canEdit ? 'grading.empty.hint' : 'grading.empty.readonlyHint') }}</p>
            <div v-if="canEdit" class="flex flex-wrap justify-center gap-2">
              <Button variant="outline" size="sm" @click="captureOpen = true">
                <Camera class="size-4" />{{ t('assessmentSession.actions.capture') }}
              </Button>
              <Button variant="outline" size="sm" @click="captureButton?.pickFiles()">
                <Layers class="size-4" />{{ t('captureStack.entry.upload') }}
              </Button>
            </div>
          </div>
          <div v-else class="space-y-5">
            <div v-if="canEdit && detail.recognition?.status === 'failed'" class="flex flex-wrap items-center gap-2 rounded-xl bg-warning-soft px-4 py-3 text-callout text-warning-soft-foreground" role="status">
              <StatusGlyph kind="failed" :size="16" />
              <p class="min-w-0 flex-1 basis-60">{{ t(`aiGrading.failure.${detail.recognition.error_code ?? 'unknown'}`) }}</p>
              <Button v-if="overview.ai_grading && detail.recognition.error_code !== 'photo_missing'" variant="outline" size="sm" :disabled="aiBusy" @click="recognizeCurrent">
                {{ t('aiGrading.retryOne') }}
              </Button>
            </div>
            <AnswerSheetPage
              v-for="(page, index) in detail.pages"
              :key="page.id"
              :page="page"
              :index="index"
              :count="detail.pages.length"
              :zoom="zoom"
              :editable="canEdit"
              @move="(position) => runPageAction(() => submissions.updatePage(page.id, { position }))"
              @reassign="openReassign(page)"
              @remove="removePage(page)"
              @rotate="(rotation) => runPageAction(() => submissions.updatePage(page.id, { rotation }))"
            />
          </div>
        </div>
      </section>

      <!-- 逐题给分 -->
      <section ref="scorePanel" class="flex w-full shrink-0 flex-col border-l border-border/60 lg:w-96" :aria-label="t('grading.scores')">
        <div class="flex items-center gap-2 border-b border-border/60 px-4 py-3">
          <span class="text-title tabular-nums">{{ total }}</span>
          <span class="flex-1 text-footnote text-muted-foreground">/ {{ Number(session.total_score ?? 0) }}</span>
          <span class="text-footnote" :class="saveState === 'error' ? 'text-destructive' : 'text-muted-foreground'" aria-live="polite">
            {{ saveState === 'idle' ? '' : t(`grading.save.${saveState}`) }}
          </span>
          <AttendanceMenu
            v-if="current"
            :key="current.participation_id"
            :participation-id="current.participation_id"
            :name="current.display_name ?? '—'"
            :status="current.attendance_status"
            :graded-count="current.graded_count"
            :editable="canEdit"
            @changed="onAttendanceChanged"
          />
        </div>
        <p v-if="finalized" class="border-b border-border/60 bg-muted px-4 py-2 text-footnote text-muted-foreground">{{ t('grading.finalized') }}</p>
        <p v-else-if="current && current.attendance_status !== 'present'" class="border-b border-border/60 bg-muted px-4 py-2 text-footnote text-muted-foreground">
          {{ t('grading.notPresent') }}
        </p>
        <div v-if="isMarkedWork" class="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3">
          <p v-if="canScore" class="text-footnote text-muted-foreground">{{ t('homework.hint') }}</p>
          <MarkChips :items="items" :marks="marks" :disabled="!canScore || !detail" @change="setMarks" />
          <Button v-if="canScore" variant="outline" size="sm" :disabled="!detail" @click="setMarks(fillMarks(marks, 1))">{{ t('homework.allRight') }}</Button>
        </div>
        <ol v-else class="qb-scroll min-h-0 flex-1 divide-y divide-border/60 overflow-y-auto">
          <li v-for="(item, index) in items" :key="item.id" class="space-y-1.5 px-4 py-2.5">
            <label :for="`score-${item.id}`" class="flex items-center gap-2 text-footnote text-muted-foreground">
              <Badge variant="secondary">{{ index + 1 }}</Badge>
              <span class="shrink-0">{{ questionTypeDisplayLabel(item.item_type) }}</span>
              <span v-if="!references.has(item.id)" class="min-w-0 truncate" :title="item.stem_preview">{{ item.stem_preview }}</span>
            </label>
            <GradingItemReference v-if="references.has(item.id)" :item="references.get(item.id)!" />
            <StudentAnswer
              v-if="answerByItem.has(item.id) || (canScore && overview.ai_grading)"
              :answer="answerByItem.get(item.id) ?? null"
              :item-type="item.item_type"
              :reference="references.get(item.id)"
              :saved-score="saved[item.id] ?? ''"
              :editable="canScore && !!detail"
              :busy="answerBusy"
              @save="(answer) => setAnswer(item.id, answer)"
              @restore="setAnswer(item.id, null)"
            />
            <div class="flex items-center gap-1.5">
              <Input
                :id="`score-${item.id}`"
                v-model="values[item.id]"
                data-score
                inputmode="decimal"
                autocomplete="off"
                class="h-8 w-20 text-right tabular-nums"
                :disabled="!canScore || !detail"
                :aria-invalid="!isValid(item.id)"
                @focus="($event.target as HTMLInputElement).select()"
                @blur="flush()"
                @keydown="onScoreKeydown($event, index, item.id)"
              />
              <span class="flex-1 text-footnote tabular-nums text-muted-foreground">/ {{ Number(item.max_score) }}</span>
              <Button variant="ghost" size="sm" tabindex="-1" :disabled="!canScore || !detail" @click="setScore(item.id, 0, index)">{{ t('grading.zero') }}</Button>
              <Button variant="outline" size="sm" tabindex="-1" :disabled="!canScore || !detail" @click="setScore(item.id, Number(item.max_score), index)">{{ t('grading.full') }}</Button>
            </div>
            <SuggestionHint
              v-if="visibleSuggestion(item.id)"
              :suggestion="visibleSuggestion(item.id)!"
              :editable="canScore"
              :hide-answer="answerByItem.has(item.id)"
              @accept="(score) => setScore(item.id, score, index)"
            />
          </li>
        </ol>
        <div v-if="canScore && confirmableHere.length" class="border-t border-border/60 px-4 py-3">
          <Button variant="outline" shape="rect" class="w-full" :disabled="aiBusy" @click="confirmSuggestions(currentId)">
            <CheckCheck class="size-4" />{{ t('aiGrading.confirmStudent', { count: confirmableHere.length }) }}
          </Button>
        </div>
        <p v-if="canScore && !isMarkedWork" class="border-t border-border/60 px-4 py-2 text-caption text-muted-foreground">{{ t('grading.keyboardHint') }}</p>
      </section>
    </div>

    <CaptureDialog v-model:open="captureOpen" :session-id="sessionId" :ai-available="!isMarkedWork" @progress="onCaptureProgress" />

    <SheetMoveDialog
      :kind="moveKind"
      :session-id="sessionId"
      :participants="participants"
      :current="current"
      :page-ids="detail?.pages.map((p) => p.id) ?? []"
      @close="moveKind = null"
      @moved="reloadPages"
    />

    <Dialog :open="reassigning != null" @update:open="(v) => { if (!v) reassigning = null }">
      <DialogContent class="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>{{ t('grading.reassign.title') }}</DialogTitle>
          <DialogDescription>{{ t('grading.reassign.hint', { name: current?.display_name ?? '—' }) }}</DialogDescription>
        </DialogHeader>
        <Select v-model="reassignTarget">
          <SelectTrigger class="w-full"><SelectValue :placeholder="t('grading.reassign.placeholder')" /></SelectTrigger>
          <SelectContent>
            <SelectItem v-for="p in reassignOptions" :key="p.attempt_id" :value="String(p.attempt_id)">
              {{ p.display_name ?? '—' }}<template v-if="p.identifier"> · {{ p.identifier }}</template>
            </SelectItem>
          </SelectContent>
        </Select>
        <DialogFooter>
          <Button variant="outline" @click="reassigning = null">{{ t('grading.reassign.cancel') }}</Button>
          <Button :disabled="!reassignTarget" @click="confirmReassign">{{ t('grading.reassign.confirm') }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
