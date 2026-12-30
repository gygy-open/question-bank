<script setup lang="ts">
// 整叠收卷的核对页:分份、认人、确认收卷(docs/specs/assessment-grading.md §6.8)。
// 版面改动即时保存(按版本号发现并发);确认前页面不计入收卷,也不识别。
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowDownUp, Ellipsis, Layers, ListOrdered, RotateCcw, Sparkles, Trash2, Upload } from '@lucide/vue'
import { toast } from 'vue-sonner'
import PageHeader from '~/components/PageHeader.vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import RotatableImage from '~/components/assessments/RotatableImage.vue'
import StackConfirmDialog from '~/components/assessments/stack/StackConfirmDialog.vue'
import StackFillDialog from '~/components/assessments/stack/StackFillDialog.vue'
import StackMergeDialog from '~/components/assessments/stack/StackMergeDialog.vue'
import StackNamingDialog from '~/components/assessments/stack/StackNamingDialog.vue'
import StackRoster from '~/components/assessments/stack/StackRoster.vue'
import StackSheetList from '~/components/assessments/stack/StackSheetList.vue'
import StackSheetPages from '~/components/assessments/stack/StackSheetPages.vue'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { createPhotoUpload, groupStackFiles, takePendingStackFiles, type UploadProgress } from '@/composables/useStackUpload'
import { getApiErrorDetail } from '@/lib/apiErrors'
import {
  assignSheet,
  buildSheets,
  captureBatchPageUrl,
  eligibleForOrder,
  fillByOrder,
  movePage,
  needsAttention,
  patchPages,
  restoreOrder,
  sheetStates,
  skipStudent,
  splitEvery,
  suggestedPageSize,
  toggleSplit,
  toLayout,
} from '@/lib/captureStack'
import { hasOpenModal, isListKeyTarget, matchStackKey } from '@/lib/shortcuts'
import { PhotoDecodeError } from '@/lib/submissions'
import { undoToast } from '@/lib/undoToast'
import { formatDateTime } from '@/lib/locale'
import type { CaptureBatch, CaptureBatchDetail, CapturePage } from '@/types/capture'
import type { SessionDetail } from '@/types/assessment'

definePageMeta({ documentLayout: true, keepalive: false })

const POLL_MS = 3000

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const assessments = useAssessments()
const api = useCaptureBatches()
const { canManageOwner, ensureTeams } = useTeachingSpace()
const isMac = import.meta.client && /Mac|iPhone|iPad/.test(navigator.platform)

const sessionId = Number(route.params.id)
const session = ref<SessionDetail | null>(null)
const batches = ref<CaptureBatch[]>([])
const detail = ref<CaptureBatchDetail | null>(null)
const loading = ref(true)
const loadFailed = ref(false)

const finalized = computed(() => session.value?.grading_status === 'finalized')
const canManage = computed(() => !!session.value && canManageOwner(session.value))
const readonly = computed(
  () => !canManage.value || finalized.value || stale.value || detail.value?.status !== 'draft' || !detail.value?.finished,
)

// region 加载

function batchLabel(batch: CaptureBatch): string {
  const name = batch.name ?? t(batch.source === 'mobile' ? 'captureStack.batch.phone' : 'captureStack.batch.photos')
  const pages = batch.status === 'processing' ? batch.source_page_count ?? 0 : batch.pending_pages
  const time = formatDateTime(`${batch.created_at}Z`, { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
  return `${name} · ${t('captureStack.sheet.pages', { count: pages })} · ${time}`
}

async function load() {
  loading.value = true
  loadFailed.value = false
  try {
    await ensureTeams()
    session.value = await assessments.getSession(sessionId)
    if (canManage.value) await refreshBatches(Number(route.query.batch) || null)
  } catch {
    loadFailed.value = true
  } finally {
    loading.value = false
  }
}

async function refreshBatches(preferred: number | null = detail.value?.id ?? null) {
  batches.value = await api.list(sessionId)
  const target = batches.value.find((b) => b.id === preferred) ?? batches.value[0]
  if (!target) {
    detail.value = null
    return
  }
  await open(target.id)
}

async function open(batchId: number) {
  const fresh = await api.get(batchId)
  if (detail.value?.id !== batchId) {
    currentId.value = null
    focusedId.value = null
    filter.value = 'all'
    loadSeen(batchId)
    void router.replace({ query: { ...route.query, batch: String(batchId) } })
  }
  detail.value = fresh
}

async function reload() {
  const id = detail.value?.id
  edits++
  try {
    await refreshBatches(id ?? null)
    stale.value = false
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('captureStack.loadFailed')))
  }
}

async function switchBatch(batchId: number) {
  await queue
  await open(batchId)
}

let polling = false
async function poll() {
  const batch = detail.value
  if (!batch || polling || saving.value || upload.value || document.hidden) return
  const waiting = batch.status === 'processing' || !batch.finished
    || batch.naming_status === 'pending' || batch.naming_status === 'processing'
  if (!waiting) return
  polling = true
  const seenEdits = edits
  try {
    const fresh = await api.get(batch.id)
    // 期间有过本地改动时,这份结果可能比界面旧
    if (detail.value?.id !== batch.id || edits !== seenEdits) return
    detail.value = fresh
    batches.value = batches.value.map((b) => (b.id === fresh.id ? fresh : b))
    if (batch.naming_status !== fresh.naming_status && fresh.naming_status === 'completed') {
      toast.success(t('captureStack.naming.done'))
    }
  } catch {
    // 下一轮再试
  } finally {
    polling = false
  }
}

// endregion

// region 上传

const upload = ref<(UploadProgress & { name: string; failed: boolean }) | null>(null)
let resume: (() => Promise<void>) | null = null
const fileInput = ref<HTMLInputElement | null>(null)

function onFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (files.length) void startUpload(files)
}

async function startUpload(files: File[]) {
  const { pdfs, images } = groupStackFiles(files)
  const jobs: Array<() => Promise<number>> = pdfs.map((file) => async () => {
    upload.value = { done: 0, total: 1, name: file.name, failed: false }
    return (await api.createPdf(sessionId, file)).id
  })
  if (images.length) {
    jobs.push(createPhotoUpload(
      images,
      { create: (expected) => api.createImages(sessionId, expected), upload: api.uploadPage },
      (progress) => { upload.value = { ...progress, name: t('captureStack.batch.photos'), failed: false } },
    ))
  }
  let done = 0
  let first: number | null = null
  resume = async () => {
    try {
      for (; done < jobs.length; done++) {
        const id = await jobs[done]!()
        first ??= id
      }
      upload.value = null
      resume = null
      await refreshBatches(first)
    } catch (error) {
      if (upload.value) upload.value.failed = true
      toast.error(error instanceof PhotoDecodeError ? t('capture.decodeFailed') : getApiErrorDetail(error, t('capture.uploadFailed')))
    }
  }
  await resume()
}

async function retryUpload() {
  if (upload.value) upload.value.failed = false
  await resume?.()
}

async function abandonUpload() {
  upload.value = null
  resume = null
  await reload()
}

function onBeforeUnload(event: BeforeUnloadEvent) {
  if (!upload.value) return
  event.preventDefault()
  event.returnValue = ''
}

const missingPages = computed(() => {
  const batch = detail.value
  if (!batch?.expected_pages || batch.finished) return []
  const have = new Set(batch.pages.map((p) => p.source_seq))
  return Array.from({ length: batch.expected_pages }, (_, i) => i).filter((i) => !have.has(i)).map((i) => i + 1)
})

async function finishUpload() {
  const batch = detail.value
  if (!batch) return
  const ok = await confirmAction({
    title: t('captureStack.missing.continueTitle'),
    description: t('captureStack.missing.continueHint', { count: missingPages.value.length }),
    confirmLabel: t('captureStack.missing.continue'),
  })
  if (!ok) return
  await run(() => api.finish(batch.id))
}

// endregion

// region 版面

const pages = computed(() => detail.value?.pages ?? [])
const states = computed(() => (detail.value ? sheetStates(detail.value) : []))
const sheets = computed(() => states.value.map((s) => s.sheet))
const currentId = ref<number | null>(null)
const focusedId = ref<number | null>(null)
const filter = ref<'all' | 'issues'>('all')
const current = computed(() => states.value.find((s) => s.sheet.id === currentId.value) ?? states.value[0] ?? null)
const currentIndex = computed(() => current.value?.index ?? 0)
const nextHead = computed(() => sheets.value[currentIndex.value + 1]?.pages[0] ?? null)
const readName = computed(() => current.value?.sheet.pages.find((p) => p.ai_name)?.ai_name ?? null)

watch(() => current.value?.sheet.id, (id) => {
  if (id == null) return
  markSeen(id)
  focusedId.value = id
})

const seen = ref(new Set<number>())
const seenKey = (batchId: number) => `qb.stack.seen.${batchId}`

function loadSeen(batchId: number) {
  try {
    seen.value = new Set(JSON.parse(localStorage.getItem(seenKey(batchId)) ?? '[]'))
  } catch {
    seen.value = new Set()
  }
}

function markSeen(sheetId: number) {
  if (!detail.value || seen.value.has(sheetId)) return
  seen.value = new Set(seen.value).add(sheetId)
  localStorage.setItem(seenKey(detail.value.id), JSON.stringify([...seen.value]))
}

const saving = ref(0)
let queue: Promise<unknown> = Promise.resolve()
/** 保存失败后,之前排队的版面已经过时,一律丢弃。 */
let failures = 0
/** 版面每次本地改动加一,用于丢弃改动前发出的读取结果。 */
let edits = 0
/** 保存失败且还没读回服务器内容:禁止继续编辑和确认。 */
const stale = ref(false)

/** 乐观更新后按顺序保存;版本冲突时以服务器为准。 */
function save(next: CapturePage[]) {
  const batch = detail.value
  if (!batch || readonly.value) return Promise.resolve()
  const positioned = next.map((page, position) => ({ ...page, position }))
  batch.pages = positioned
  edits++
  saving.value++
  const generation = failures
  queue = queue.then(async () => {
    try {
      if (generation !== failures) return
      batch.revision = (await api.saveLayout(batch.id, batch.revision, positioned)).revision
    } catch (error) {
      failures++
      stale.value = true
      toast.error(getApiErrorDetail(error, t('captureStack.saveFailed')))
      await reload()
    } finally {
      saving.value--
    }
  })
  return queue
}

/** 版面中可撤销的部分,用于判断撤销前是否又改过。 */
const layoutKey = (list: CapturePage[]) => JSON.stringify(toLayout(list))

function change(next: CapturePage[], message: string) {
  const batchId = detail.value?.id
  const previous = pages.value
  void save(next)
  const after = layoutKey(pages.value)
  undoToast(message, async () => {
    // 整份写回旧版面会抹掉之后的修改,因此只在版面没再变过时撤销。
    if (detail.value?.id !== batchId || layoutKey(pages.value) !== after) {
      toast.warning(t('captureStack.toast.undoStale'))
      throw new Error('layout changed')
    }
    await save(previous)
  })
}

const pageSize = ref('')
watch(() => detail.value?.id, () => { pageSize.value = '' })
const suggested = computed(() => (detail.value ? suggestedPageSize(pages.value.length, detail.value.roster) : null))
const size = computed(() => {
  const value = Number(pageSize.value || suggested.value)
  return Number.isInteger(value) && value > 0 ? value : null
})
/** 尚未分开时按每人页数分;已经分开则从当前份起重新分。 */
const resplitSize = computed(() => {
  const counts = sheets.value.map((s) => s.pages.length)
  const common = [...counts].sort((a, b) => counts.filter((c) => c === b).length - counts.filter((c) => c === a).length)[0]
  return size.value ?? common ?? null
})

function splitAll() {
  if (size.value) void save(splitEvery(pages.value, size.value))
}

function resplitFromCurrent() {
  if (!current.value || !resplitSize.value) return
  const index = pages.value.findIndex((p) => p.id === current.value!.sheet.id)
  change(splitEvery(pages.value, resplitSize.value, index), t('captureStack.toast.resplit'))
}

function split(pageId: number) {
  const wasHead = pages.value.find((p) => p.id === pageId)?.starts_sheet
  change(toggleSplit(pages.value, pageId), t(wasHead ? 'captureStack.toast.merged' : 'captureStack.toast.split'))
}

function move(pageId: number, offset: -1 | 1) {
  void save(movePage(pages.value, pageId, offset))
}

function rotate(pageId: number) {
  const page = pages.value.find((p) => p.id === pageId)
  if (page) void save(patchPages(pages.value, [pageId], { rotation: (page.rotation + 90) % 360 }))
}

function toggleExclude(pageId: number) {
  const page = pages.value.find((p) => p.id === pageId)
  if (!page) return
  change(
    patchPages(pages.value, [pageId], { excluded: !page.excluded }),
    t(page.excluded ? 'captureStack.toast.included' : 'captureStack.toast.excluded'),
  )
}

function toggleExcludeSheet() {
  const sheet = current.value?.sheet
  if (!sheet) return
  const excluded = !sheet.pages.every((p) => p.excluded)
  change(
    patchPages(pages.value, sheet.pages.map((p) => p.id), { excluded }),
    t(excluded ? 'captureStack.toast.excluded' : 'captureStack.toast.included'),
  )
}

const blankPages = computed(() => pages.value.filter((p) => p.is_blank && !p.excluded))
function excludeBlank() {
  change(patchPages(pages.value, blankPages.value.map((p) => p.id), { excluded: true }), t('captureStack.toast.excluded'))
}

async function restore() {
  const ok = await confirmAction({
    title: t('captureStack.restore.title'),
    description: t('captureStack.restore.hint'),
    confirmLabel: t('captureStack.action.restoreOrder'),
  })
  if (ok) void save(restoreOrder(pages.value))
}

// endregion

// region 认人

const roster = computed(() => detail.value?.roster ?? [])
const rosterPanel = ref<InstanceType<typeof StackRoster> | null>(null)
const fillOpen = ref(false)
const reverse = ref(false)
/** 顺延时沿用上次填名的选择;全班都收过卷时不跳过已收的。 */
const skipCollected = ref(true)
const previousOwner = computed(() => sheets.value[currentIndex.value - 1]?.attemptId ?? null)

function pick(attemptId: number) {
  if (current.value) void save(assignSheet(pages.value, current.value.sheet.id, attemptId))
}

function fill(options: { startAttemptId: number; reverse: boolean; skipCollected: boolean }) {
  reverse.value = options.reverse
  skipCollected.value = options.skipCollected
  change(
    fillByOrder(pages.value, roster.value, { ...options, fromSheet: currentIndex.value }),
    t('captureStack.toast.filled'),
  )
}

function notHandedIn() {
  const skip = skipCollected.value && roster.value.some((e) => eligibleForOrder(e, true))
  change(
    skipStudent(pages.value, roster.value, currentIndex.value, { reverse: reverse.value, skipCollected: skip }),
    t('captureStack.toast.shifted'),
  )
}

function step(offset: number) {
  const target = states.value[currentIndex.value + offset]
  if (target) currentId.value = target.sheet.id
}

function accept() {
  if (current.value?.sheet.attemptId == null) rosterPanel.value?.focus()
  else step(1)
}

function nextIssue() {
  const ordered = [...states.value.slice(currentIndex.value + 1), ...states.value.slice(0, currentIndex.value + 1)]
  const target = ordered.find(needsAttention)
  if (target) currentId.value = target.sheet.id
}

// endregion

// region 确认与收尾

const ready = computed(() => states.value.filter((s) => !s.blockers.length))
const leftover = computed(() => states.value.filter((s) => s.blockers.length && !s.blockers.includes('allExcluded')).length)
const unseen = computed(() => ready.value.filter((s) => !seen.value.has(s.sheet.id)).length)
const allExcluded = computed(() => pages.value.length > 0 && pages.value.every((p) => p.excluded))
const confirmOpen = ref(false)
const confirming = ref(false)

async function confirm(modes: Record<number, 'append' | 'replace'>) {
  const batch = detail.value
  if (!batch || confirming.value) return
  confirming.value = true
  try {
    const generation = failures
    await queue
    // 确认框打开后有修改没保存上:让老师看过最新内容再确认
    if (generation !== failures) {
      confirmOpen.value = false
      return
    }
    const existing: Record<number, number[]> = {}
    const byId = new Map(batch.roster.map((e) => [e.attempt_id, e]))
    for (const state of ready.value) existing[state.sheet.attemptId!] = byId.get(state.sheet.attemptId!)?.page_ids ?? []
    const result = await api.confirm(batch.id, {
      revision: detail.value!.revision,
      page_ids: ready.value.flatMap((s) => s.sheet.pages.map((p) => p.id)),
      modes,
      existing,
    })
    confirmOpen.value = false
    currentId.value = null
    toast.success(t('captureStack.toast.confirmed', { count: result.confirmed }), {
      action: { label: t('captureStack.goGrading'), onClick: () => router.push(`/assessments/sessions/${sessionId}/grading`) },
    })
  } catch (error) {
    confirmOpen.value = false
    toast.error(getApiErrorDetail(error, t('captureStack.confirm.failed')))
  } finally {
    confirming.value = false
    await reload()
  }
}

async function run(action: () => Promise<unknown>) {
  try {
    const generation = failures
    await queue
    if (generation === failures) await action()
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('captureStack.saveFailed')))
  }
  await reload()
}

async function completeBatch() {
  const batch = detail.value
  if (batch) await run(() => api.complete(batch.id, batch.revision))
}

async function discard() {
  const batch = detail.value
  if (!batch) return
  const ok = await confirmAction({
    title: t('captureStack.discard.title'),
    description: t('captureStack.discard.hint', { count: batch.pending_pages }),
    confirmLabel: t('captureStack.action.discard'),
    destructive: true,
  })
  if (ok) await run(() => api.discard(batch.id))
}

const mergeOpen = ref(false)
async function merge(body: { other_batch_id: number | null; other_revision: number | null; back_reversed: boolean }) {
  const batch = detail.value
  if (batch) await run(() => api.merge(batch.id, { revision: batch.revision, ...body }))
}

const namingOpen = ref(false)
const naming = computed(() => detail.value?.naming_status ?? null)
async function startNaming() {
  const batch = detail.value
  if (batch) await run(() => api.startNaming(batch.id))
}
async function stopNaming() {
  const batch = detail.value
  if (batch) await run(() => api.stopNaming(batch.id))
}

// endregion

// region 放大与键盘

const zoomed = ref<CapturePage | null>(null)

function movePageFocus(offset: number) {
  const list = current.value?.sheet.pages ?? []
  const index = list.findIndex((p) => p.id === focusedId.value)
  const target = list[Math.min(Math.max(index + offset, 0), list.length - 1)]
  if (target) focusedId.value = target.id
}

function onKeydown(event: KeyboardEvent) {
  if (event.isComposing || !current.value || hasOpenModal() || !isListKeyTarget(event.target)) return
  const action = matchStackKey(event, isMac)
  if (!action) return
  event.preventDefault()
  const page = current.value.sheet.pages.find((p) => p.id === focusedId.value) ?? current.value.sheet.head
  switch (action) {
    case 'nextSheet': return step(1)
    case 'prevSheet': return step(-1)
    case 'nextPage': return movePageFocus(1)
    case 'prevPage': return movePageFocus(-1)
    case 'accept': return accept()
    case 'zoom': zoomed.value = page; return
    case 'nextIssue': return nextIssue()
  }
  if (readonly.value) return
  switch (action) {
    case 'pick': return rosterPanel.value?.focus()
    case 'rotate': return rotate(page.id)
    case 'split': if (page.id !== pages.value[0]?.id) split(page.id); return
    case 'excludePage': return toggleExclude(page.id)
    case 'excludeSheet': return toggleExcludeSheet()
    case 'confirm': if (ready.value.length) confirmOpen.value = true
  }
}

// endregion

let timer: ReturnType<typeof setInterval> | null = null
onMounted(async () => {
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('beforeunload', onBeforeUnload)
  timer = setInterval(() => void poll(), POLL_MS)
  const files = takePendingStackFiles()
  await load()
  if (files.length && canManage.value) await startUpload(files)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('beforeunload', onBeforeUnload)
  if (timer) clearInterval(timer)
})
</script>

<template>
  <div class="flex flex-1 flex-col lg:min-h-0">
    <PageHeader
      :title="t('captureStack.title')"
      :breadcrumbs="[{ label: session?.name ?? t('assessmentSession.defaultTitle'), to: `/assessments/sessions/${sessionId}` }]"
    >
      <template #leading>
        <Select v-if="batches.length > 1" :model-value="String(detail?.id ?? '')" @update:model-value="(v) => switchBatch(Number(v))">
          <SelectTrigger size="sm" class="max-w-72" :aria-label="t('captureStack.batch.choose')"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem v-for="batch in batches" :key="batch.id" :value="String(batch.id)">{{ batchLabel(batch) }}</SelectItem>
          </SelectContent>
        </Select>
        <span v-if="states.length" class="hidden shrink-0 text-footnote text-muted-foreground xl:inline">
          {{ t('captureStack.seen', { done: states.filter((s) => seen.has(s.sheet.id)).length, total: states.length }) }}
        </span>
      </template>
      <template #actions>
        <Button v-if="!readonly && states.length" variant="outline" size="sm" :aria-label="t('captureStack.action.fill')" :title="t('captureStack.action.fill')" @click="fillOpen = true">
          <ListOrdered class="size-4" /><span class="hidden lg:inline">{{ t('captureStack.action.fill') }}</span>
        </Button>
        <Button v-if="!readonly && naming !== 'pending' && naming !== 'processing'" variant="outline" size="sm" :aria-label="t('captureStack.action.naming')" :title="t('captureStack.action.naming')" @click="namingOpen = true">
          <Sparkles class="size-4" /><span class="hidden lg:inline">{{ t('captureStack.action.naming') }}</span>
        </Button>
        <DropdownMenu v-if="canManage">
          <DropdownMenuTrigger as-child>
            <Button variant="ghost" size="icon-sm" :aria-label="t('captureStack.action.more')"><Ellipsis class="size-4" /></Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem :disabled="finalized || !!upload" @select="fileInput?.click()"><Upload />{{ t('captureStack.action.upload') }}</DropdownMenuItem>
            <template v-if="!readonly">
              <DropdownMenuItem @select="mergeOpen = true"><Layers />{{ t('captureStack.action.merge2') }}</DropdownMenuItem>
              <DropdownMenuItem @select="restore"><RotateCcw />{{ t('captureStack.action.restoreOrder') }}</DropdownMenuItem>
              <DropdownMenuItem :disabled="!blankPages.length" @select="excludeBlank">
                <ArrowDownUp />{{ t('captureStack.action.excludeBlank', { count: blankPages.length }) }}
              </DropdownMenuItem>
            </template>
            <template v-if="detail">
              <DropdownMenuSeparator />
              <DropdownMenuItem variant="destructive" @select="discard"><Trash2 />{{ t('captureStack.action.discard') }}</DropdownMenuItem>
            </template>
          </DropdownMenuContent>
        </DropdownMenu>
        <Button v-if="!readonly && states.length" size="sm" :disabled="!ready.length || !!saving" @click="confirmOpen = true">
          {{ t('captureStack.action.confirm', { count: ready.length }) }}
        </Button>
      </template>
    </PageHeader>
    <input ref="fileInput" type="file" accept="image/*,application/pdf,.pdf" multiple class="hidden" @change="onFiles">

    <p v-if="detail && !upload" class="border-b border-border/60 bg-info-soft px-4 py-1.5 text-footnote text-info-soft-foreground">
      {{ t(finalized ? 'captureStack.finalized' : 'captureStack.notCollectedYet') }}
    </p>
    <div v-if="stale" class="flex flex-wrap items-center gap-2 bg-warning-soft px-4 py-1.5 text-footnote text-warning-soft-foreground" role="alert">
      <span class="flex-1">{{ t('captureStack.stale') }}</span>
      <Button variant="outline" size="sm" @click="reload">{{ t('assessmentSession.retry') }}</Button>
    </div>
    <div
      v-if="detail && naming && naming !== 'completed' && !upload"
      class="flex flex-wrap items-center gap-2 border-b border-border/60 px-4 py-1.5 text-footnote"
      role="status"
    >
      <Spinner v-if="naming === 'pending' || naming === 'processing'" class="size-3.5" />
      <StatusGlyph v-else kind="attention" :size="14" />
      <span class="flex-1">
        {{ naming === 'paused' ? t(`captureStack.naming.paused.${detail.naming_paused_reason ?? 'unavailable'}`) : t(`captureStack.naming.status.${naming}`) }}
      </span>
      <Button v-if="naming !== 'failed'" variant="ghost" size="sm" @click="stopNaming">{{ t('captureStack.naming.stop') }}</Button>
    </div>

    <div v-if="loading" class="flex flex-1 items-center justify-center"><Spinner class="size-6" /></div>
    <div v-else-if="loadFailed || !session" class="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
      <StatusGlyph kind="attention" :size="24" />
      <p class="text-callout text-muted-foreground">{{ t('captureStack.loadFailed') }}</p>
      <Button variant="outline" size="sm" @click="load">{{ t('assessmentSession.retry') }}</Button>
    </div>
    <p v-else-if="!canManage" class="p-8 text-center text-callout text-muted-foreground">{{ t('captureStack.noPermission') }}</p>

    <!-- 上传中 -->
    <div v-else-if="upload" class="mx-auto flex w-full max-w-md flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
      <p class="text-headline">{{ upload.failed ? t('capture.uploadFailed') : t('captureStack.uploading', { done: upload.done, total: upload.total }) }}</p>
      <p class="max-w-full truncate text-footnote text-muted-foreground">{{ upload.name }}</p>
      <Progress :model-value="(upload.done / upload.total) * 100" />
      <div v-if="upload.failed" class="flex gap-2">
        <Button variant="outline" size="sm" @click="abandonUpload">{{ t('captureStack.cancel') }}</Button>
        <Button size="sm" @click="retryUpload">{{ t('assessmentSession.retry') }}</Button>
      </div>
      <p v-else class="text-footnote text-muted-foreground">{{ t('captureStack.keepOpen') }}</p>
    </div>

    <div v-else-if="!detail" class="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
      <p class="text-headline">{{ t('captureStack.empty.title') }}</p>
      <p class="max-w-sm text-callout text-muted-foreground">{{ t('captureStack.empty.hint') }}</p>
      <div class="flex flex-wrap justify-center gap-2">
        <Button :disabled="finalized" @click="fileInput?.click()"><Upload class="size-4" />{{ t('captureStack.action.upload') }}</Button>
        <Button as-child variant="outline">
          <NuxtLink :to="`/assessments/sessions/${sessionId}/grading`">{{ t('captureStack.goGrading') }}</NuxtLink>
        </Button>
      </div>
    </div>

    <div v-else-if="detail.status === 'failed'" class="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
      <StatusGlyph kind="failed" :size="24" />
      <p class="text-headline">{{ t(`captureStack.failed.${detail.error_code ?? 'damaged'}`) }}</p>
      <p class="text-footnote text-muted-foreground">{{ detail.name }}</p>
      <Button variant="outline" @click="discard">{{ t('captureStack.action.discard') }}</Button>
    </div>

    <!-- 拆页中 / 页数未齐 -->
    <div v-else-if="detail.status === 'processing' || !detail.finished" class="qb-scroll flex-1 space-y-4 overflow-auto p-4">
      <div v-if="detail.status === 'processing'" class="mx-auto max-w-md space-y-2 text-center" role="status">
        <p class="text-headline">{{ t('captureStack.splitting', { done: detail.source_done_pages, total: detail.source_page_count ?? '…' }) }}</p>
        <Progress :model-value="detail.source_page_count ? (detail.source_done_pages / detail.source_page_count) * 100 : 0" />
        <p class="text-footnote text-muted-foreground">{{ t('captureStack.splittingHint') }}</p>
      </div>
      <div v-else class="mx-auto max-w-md space-y-3 text-center">
        <p class="text-headline">{{ t('captureStack.missing.title', { count: missingPages.length }) }}</p>
        <p class="text-callout text-muted-foreground">
          {{ t('captureStack.missing.hint', { pages: missingPages.slice(0, 12).join(', ') + (missingPages.length > 12 ? '…' : '') }) }}
        </p>
        <div class="flex flex-wrap justify-center gap-2">
          <Button variant="outline" size="sm" @click="reload">{{ t('captureStack.missing.refresh') }}</Button>
          <Button size="sm" :disabled="!detail.pages.length || finalized" @click="finishUpload">{{ t('captureStack.missing.continue') }}</Button>
        </div>
      </div>
      <ul class="flex flex-wrap justify-center gap-2">
        <li v-for="page in detail.pages" :key="page.id" class="w-20">
          <img v-if="page.has_image" :src="captureBatchPageUrl(page.id, true)" alt="" loading="lazy" class="h-28 w-full rounded border bg-muted object-contain">
        </li>
      </ul>
    </div>

    <!-- 尚未分开 -->
    <div v-else-if="!states.length" class="qb-scroll flex-1 space-y-4 overflow-auto p-4">
      <p v-if="!pages.length" class="text-center text-callout text-muted-foreground">{{ t('captureStack.noPages') }}</p>
      <div v-else-if="!readonly" class="mx-auto max-w-xl space-y-3 rounded-2xl border p-4">
        <p class="text-headline">{{ t('captureStack.unsplit.title', { count: pages.length }) }}</p>
        <div class="flex flex-wrap items-center gap-2 text-callout">
          <label for="stack-size">{{ t('captureStack.unsplit.perStudent') }}</label>
          <Input id="stack-size" v-model="pageSize" inputmode="numeric" class="h-8 w-16 text-center" :placeholder="suggested ? String(suggested) : ''" />
          <span class="flex-1 text-footnote text-muted-foreground">
            {{ size ? t('captureStack.unsplit.result', { sheets: Math.ceil(pages.length / size) }) : '' }}
          </span>
          <Button size="sm" :disabled="!size" @click="splitAll">{{ t('captureStack.unsplit.split') }}</Button>
        </div>
        <p class="text-footnote text-muted-foreground">{{ t('captureStack.unsplit.hint') }}</p>
        <div class="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" @click="mergeOpen = true">{{ t('captureStack.unsplit.duplex') }}</Button>
          <Button variant="outline" size="sm" @click="namingOpen = true">{{ t('captureStack.unsplit.naming') }}</Button>
        </div>
      </div>
      <StackSheetPages
        :pages="pages"
        :next-head="null"
        :focused-id="focusedId"
        :first-id="pages[0]?.id ?? null"
        :readonly="readonly"
        @focus="focusedId = $event"
        @zoom="zoomed = $event"
        @split="split"
        @move="move"
        @rotate="rotate"
        @exclude="toggleExclude"
      />
    </div>

    <!-- 核对 -->
    <div v-else class="flex flex-1 flex-col lg:min-h-0 lg:flex-row lg:overflow-hidden">
      <StackSheetList
        v-model:filter="filter"
        class="max-h-48 shrink-0 border-b border-border/60 lg:max-h-none lg:w-64 lg:border-b-0 lg:border-r"
        :states="states"
        :roster="roster"
        :current-id="current?.sheet.id ?? null"
        :seen="seen"
        :named="naming === 'completed'"
        @select="currentId = $event"
        @next-issue="nextIssue"
      />
      <section v-if="current" class="flex min-w-0 flex-1 flex-col lg:min-h-0" :aria-label="t('captureStack.sheet.number', { n: current.index + 1 })">
        <div class="flex shrink-0 flex-wrap items-center gap-2 border-b border-border/60 px-4 py-2">
          <p class="flex-1 text-headline">
            {{ t('captureStack.sheet.number', { n: current.index + 1 }) }} · {{ t('captureStack.sheet.pages', { count: current.sheet.pages.length }) }}
          </p>
          <template v-if="!readonly">
            <Button v-if="current.index > 0" variant="outline" size="sm" @click="split(current.sheet.id)">{{ t('captureStack.action.merge') }}</Button>
            <Button v-if="resplitSize && current.index < states.length - 1" variant="outline" size="sm" @click="resplitFromCurrent">
              {{ t('captureStack.action.resplit', { count: resplitSize }) }}
            </Button>
            <Button variant="ghost" size="sm" @click="toggleExcludeSheet">
              {{ t(current.sheet.pages.every((p) => p.excluded) ? 'captureStack.action.includeSheet' : 'captureStack.action.excludeSheet') }}
            </Button>
          </template>
        </div>
        <ul v-if="current.blockers.length || current.warnings.length" class="space-y-1 border-b border-border/60 bg-warning-soft px-4 py-2 text-footnote text-warning-soft-foreground" role="status">
          <li v-for="key in [...current.blockers, ...current.warnings]" :key="key">{{ t(`captureStack.problem.${key}`, { limit: detail.max_pages }) }}</li>
        </ul>
        <div class="qb-scroll min-h-0 flex-1 overflow-auto p-4">
          <StackSheetPages
            :pages="current.sheet.pages"
            :next-head="nextHead"
            :focused-id="focusedId"
            :first-id="pages[0]?.id ?? null"
            :readonly="readonly"
            @focus="focusedId = $event"
            @zoom="zoomed = $event"
            @split="split"
            @move="move"
            @rotate="rotate"
            @exclude="toggleExclude"
          />
        </div>
        <p class="hidden shrink-0 border-t border-border/60 px-4 py-1.5 text-caption text-muted-foreground lg:block">{{ t('captureStack.keyboardHint') }}</p>
      </section>
      <StackRoster
        ref="rosterPanel"
        class="max-h-96 shrink-0 border-t border-border/60 lg:max-h-none lg:w-72 lg:border-l lg:border-t-0"
        :roster="roster"
        :states="states"
        :current="current"
        :disabled="readonly"
        :read-name="readName"
        @pick="pick"
        @not-handed-in="notHandedIn"
      />
    </div>

    <div v-if="detail && !readonly && allExcluded" class="flex items-center justify-center gap-3 border-t border-border/60 p-3 text-callout">
      {{ t('captureStack.allExcluded') }}
      <Button size="sm" @click="completeBatch">{{ t('captureStack.action.complete') }}</Button>
    </div>

    <StackFillDialog v-model:open="fillOpen" :roster="roster" :from-sheet="currentIndex + 1" :previous-owner="previousOwner" @fill="fill" />
    <StackConfirmDialog
      v-model:open="confirmOpen"
      :ready="ready"
      :leftover="leftover"
      :unseen="unseen"
      :roster="roster"
      :max-pages="detail?.max_pages ?? 12"
      :busy="confirming"
      @confirm="confirm"
    />
    <StackMergeDialog v-if="detail" v-model:open="mergeOpen" :batch="detail" :others="batches" :label="batchLabel" @merge="merge" />
    <StackNamingDialog v-if="detail" v-model:open="namingOpen" :batch-id="detail.id" @start="startNaming" />
    <Dialog :open="zoomed != null" @update:open="(v) => { if (!v) zoomed = null }">
      <DialogContent class="max-h-[95svh] overflow-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{{ zoomed ? t('captureStack.page.number', { n: zoomed.position + 1 }) : '' }}</DialogTitle>
        </DialogHeader>
        <RotatableImage
          v-if="zoomed?.has_image"
          :src="captureBatchPageUrl(zoomed.id)"
          :alt="t('captureStack.page.number', { n: zoomed.position + 1 })"
          :width="zoomed.width"
          :height="zoomed.height"
          :rotation="pages.find((p) => p.id === zoomed?.id)?.rotation ?? zoomed.rotation"
        />
      </DialogContent>
    </Dialog>
  </div>
</template>
