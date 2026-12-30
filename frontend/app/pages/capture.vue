<script setup lang="ts">
// 手机收卷页:扫码进入,免登录,只凭 URL 片段里的收卷凭证操作一份作业 / 考试。
// 先选学生再拍照,页面归属在拍之前就已确定;照片逐张排队上传,失败可单张重试。
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { Camera, Check, ChevronLeft, ChevronRight, Image as ImageIcon, Layers, RotateCw, Trash2 } from '@lucide/vue'
import { toast } from 'vue-sonner'
import CaptureStackUpload from '~/components/assessments/CaptureStackUpload.vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Spinner } from '@/components/ui/spinner'
import StatusGlyph from '~/components/StatusGlyph.vue'
import { generateNodeId } from '@/lib/compositionDocument'
import { getApiErrorDetail, getApiErrorStatus } from '@/lib/apiErrors'
import { collectState, nextUncollected, PhotoDecodeError, preparePhoto, type CollectState } from '@/lib/submissions'
import type { StatusKind } from '@/lib/status'
import type { CaptureParticipant, CaptureView } from '@/types/submission'

definePageMeta({ layout: 'empty', keepalive: false })

/** 本机拍摄的一张照片;预览只在内存中,刷新页面后仅剩服务器上的页面 id。 */
interface Shot {
  uploadId: string
  attemptId: number
  photo: Blob
  preview: string
  status: 'queued' | 'uploading' | 'failed' | 'done'
  pageId: number | null
}

const { t } = useI18n()
const route = useRoute()
const token = computed(() => route.hash.replace(/^#/, ''))
const api = useCapture(() => token.value)

const view = ref<CaptureView | null>(null)
const loadState = ref<'loading' | 'ready' | 'invalid' | 'failed'>('loading')
const currentId = ref<number | null>(null)
const shots = ref<Shot[]>([])
const preparing = ref(false)
const submitting = ref(false)
const stacking = ref(false)

function closeStack() {
  stacking.value = false
  void load(true)
}

const participants = computed(() => view.value?.participants ?? [])
const current = computed(() => participants.value.find((p) => p.attempt_id === currentId.value) ?? null)
const doneCount = computed(() => participants.value.filter((p) => collectState(p) === 'done').length)
const partialCount = computed(() => participants.value.filter((p) => collectState(p) === 'partial').length)
const allDone = computed(() => doneCount.value > 0 && nextUncollected(participants.value, -1) == null)
/** 除当前学生外是否还有没拍完的;没有时不显示“下一位”。 */
const hasNext = computed(() => currentId.value != null && nextUncollected(participants.value, currentId.value) != null)
const showGroups = computed(() => new Set(participants.value.map((p) => p.group_label)).size > 1)

const currentShots = computed(() => shots.value.filter((s) => s.attemptId === currentId.value))
const unsentCount = computed(() => currentShots.value.filter((s) => s.status !== 'done').length)
/** 服务器上已有、但本次没有预览图的页面(刷新前拍的,或在电脑 / 另一台手机上传的)。 */
const earlierOwnPages = computed(() => {
  const known = new Set(shots.value.map((s) => s.pageId))
  return (current.value?.own_page_ids ?? []).filter((id) => !known.has(id))
})
const otherPageCount = computed(() => Math.max(0, (current.value?.page_count ?? 0) - (current.value?.own_page_ids.length ?? 0)))
const pageTotal = computed(() => (current.value?.page_count ?? 0) + unsentCount.value)
const atLimit = computed(() => pageTotal.value >= (view.value?.max_pages ?? 0))

const GLYPHS: Record<CollectState, StatusKind> = { none: 'todo', partial: 'progress', done: 'done' }

async function load(silent = false) {
  if (!token.value) {
    loadState.value = 'invalid'
    return
  }
  if (!silent) loadState.value = 'loading'
  try {
    view.value = await api.getView()
    loadState.value = 'ready'
  } catch (error) {
    if (!handleTicketError(error) && !silent) loadState.value = 'failed'
  }
}

/** 提示放在屏幕上方:默认位置在底部,会盖住拍照和完成按钮。 */
function notify(kind: 'error' | 'warning', message: string) {
  toast[kind](message, { position: 'top-center' })
}

/** 凭证失效时整页提示重新扫码;返回是否已处理。 */
function handleTicketError(error: unknown): boolean {
  if (getApiErrorStatus(error) !== 401) return false
  loadState.value = 'invalid'
  return true
}

function open(participant: CaptureParticipant) {
  currentId.value = participant.attempt_id
  window.scrollTo({ top: 0 })
}

function backToList() {
  currentId.value = null
  void load(true)
}

// region 拍照与上传

async function onFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  // 清空后才能连续两次选中同一张照片
  input.value = ''
  const attemptId = currentId.value
  if (attemptId == null || files.length === 0) return
  const room = (view.value?.max_pages ?? 0) - pageTotal.value
  if (files.length > room) notify('warning', t('capture.limitReached', { count: view.value?.max_pages ?? 0 }))
  preparing.value = true
  try {
    for (const file of files.slice(0, Math.max(0, room))) {
      try {
        const photo = await preparePhoto(file)
        shots.value.push({
          uploadId: generateNodeId(),
          attemptId,
          photo,
          preview: URL.createObjectURL(photo),
          status: 'queued',
          pageId: null,
        })
        void pump()
      } catch (error) {
        notify('error', t(error instanceof PhotoDecodeError ? 'capture.decodeFailed' : 'capture.prepareFailed'))
      }
    }
  } finally {
    preparing.value = false
  }
}

let pumping = false
/** 逐张上传以保持页序;某张失败后继续后面的,由用户决定何时重试。 */
async function pump() {
  if (pumping) return
  pumping = true
  try {
    let shot: Shot | undefined
    while ((shot = shots.value.find((s) => s.status === 'queued'))) {
      shot.status = 'uploading'
      try {
        const page = await api.uploadPage(shot.attemptId, shot.photo, shot.uploadId)
        shot.pageId = page.id
        shot.status = 'done'
        const owner = participants.value.find((p) => p.attempt_id === shot!.attemptId)
        if (owner && !owner.own_page_ids.includes(page.id)) {
          owner.own_page_ids.push(page.id)
          owner.page_count += 1
        }
      } catch (error) {
        shot.status = 'failed'
        if (handleTicketError(error)) return
        notify('error', getApiErrorDetail(error, t('capture.uploadFailed')))
      }
    }
  } finally {
    pumping = false
  }
}

function retry(shot: Shot) {
  shot.status = 'queued'
  void pump()
}

function dropShot(shot: Shot) {
  URL.revokeObjectURL(shot.preview)
  shots.value = shots.value.filter((s) => s.uploadId !== shot.uploadId)
}

async function removePage(pageId: number, shot?: Shot) {
  const owner = current.value
  try {
    await api.deletePage(pageId)
  } catch (error) {
    if (handleTicketError(error)) return
    // 页面已在电脑上被删除时,本机也一并移除
    if (getApiErrorStatus(error) !== 404) {
      notify('error', getApiErrorDetail(error, t('capture.deleteFailed')))
      return
    }
  }
  if (shot) dropShot(shot)
  if (owner?.own_page_ids.includes(pageId)) {
    owner.own_page_ids = owner.own_page_ids.filter((id) => id !== pageId)
    owner.page_count = Math.max(0, owner.page_count - 1)
    if (owner.page_count === 0) owner.submitted_at = null
  }
}

function removeShot(shot: Shot) {
  if (shot.pageId != null) {
    void removePage(shot.pageId, shot)
    return
  }
  // 上传超时但服务器其实已收到时,重新读取名单可让那一页显示出来,避免留下看不见的重复页
  const mayExist = shot.status === 'failed'
  dropShot(shot)
  if (mayExist) void load(true)
}

// endregion

/** 完成当前学生。goNext 为假时回到名单,供老师中途停下;两者都会标记为“已拍”。 */
async function finishCurrent(goNext: boolean) {
  const participant = current.value
  if (!participant || submitting.value) return
  submitting.value = true
  try {
    const result = await api.submit(participant.attempt_id)
    participant.submitted_at = result.submitted_at
    for (const shot of shots.value.filter((s) => s.attemptId === participant.attempt_id)) dropShot(shot)
    const next = nextUncollected(participants.value, participant.attempt_id)
    if (next && goNext) {
      open(next)
      return
    }
    backToList()
  } catch (error) {
    if (!handleTicketError(error)) notify('error', getApiErrorDetail(error, t('capture.submitFailed')))
  } finally {
    submitting.value = false
  }
}

function onBeforeUnload(event: BeforeUnloadEvent) {
  if (!shots.value.some((s) => s.status !== 'done')) return
  event.preventDefault()
  event.returnValue = ''
}

onMounted(() => {
  window.addEventListener('beforeunload', onBeforeUnload)
  void load()
})
onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', onBeforeUnload)
  shots.value.forEach((s) => URL.revokeObjectURL(s.preview))
})
</script>

<template>
  <main class="mx-auto flex min-h-svh w-full max-w-lg flex-col bg-background">
    <div v-if="loadState === 'loading'" class="flex flex-1 items-center justify-center">
      <Spinner class="size-6" />
    </div>

    <div v-else-if="loadState !== 'ready' || !view" class="flex flex-1 flex-col items-center justify-center gap-3 px-8 text-center">
      <StatusGlyph kind="attention" :size="28" />
      <h1 class="text-title">{{ t(loadState === 'invalid' ? 'capture.invalidTitle' : 'capture.loadFailedTitle') }}</h1>
      <p class="text-callout text-muted-foreground">
        {{ t(loadState === 'invalid' ? 'capture.invalidHint' : 'capture.loadFailedHint') }}
      </p>
      <Button v-if="loadState === 'failed'" variant="outline" @click="load()">{{ t('capture.retry') }}</Button>
    </div>

    <!-- 整叠上传 -->
    <CaptureStackUpload v-else-if="stacking" :api="api" @back="closeStack" />

    <!-- 名单 -->
    <template v-else-if="!current">
      <header class="sticky top-0 z-10 border-b bg-background px-4 py-3 pr-28">
        <h1 class="truncate text-headline">{{ view.session_name }}</h1>
        <p class="text-footnote text-muted-foreground">{{ t('capture.progress', { done: doneCount, total: participants.length }) }}</p>
      </header>
      <p v-if="view.finalized" class="m-4 rounded-xl bg-warning-soft px-4 py-3 text-callout text-warning-soft-foreground">
        {{ t('capture.finalized') }}
      </p>
      <template v-else>
        <p v-if="partialCount" class="mx-4 mt-3 rounded-xl bg-warning-soft px-4 py-3 text-callout text-warning-soft-foreground">
          {{ t('capture.partialHint', { count: partialCount }) }}
        </p>
        <p v-else-if="allDone" class="mx-4 mt-3 rounded-xl bg-success-soft px-4 py-3 text-callout text-success-soft-foreground">{{ t('capture.allDone') }}</p>
        <p v-else-if="doneCount" class="px-4 pt-3 text-footnote text-muted-foreground">{{ t('capture.pauseHint') }}</p>
        <div class="px-4 pt-3">
          <Button variant="outline" shape="rect" size="lg" class="h-12 w-full" @click="stacking = true">
            <Layers class="size-5" />{{ t('capture.stack.entry') }}
          </Button>
        </div>
      </template>
      <ul class="divide-y">
        <li v-for="p in participants" :key="p.attempt_id">
          <button
            type="button"
            class="flex min-h-14 w-full items-center gap-3 px-4 py-2 text-left active:bg-muted disabled:opacity-50"
            :disabled="view.finalized"
            @click="open(p)"
          >
            <StatusGlyph :kind="GLYPHS[collectState(p)]" :size="18" />
            <span class="min-w-0 flex-1">
              <span class="block truncate text-body">
                {{ p.display_name ?? '—' }}
                <span v-if="p.identifier_hint" class="text-muted-foreground">({{ p.identifier_hint }})</span>
              </span>
              <span v-if="showGroups" class="block truncate text-footnote text-muted-foreground">
                {{ p.group_label ?? t('assessmentSession.groups.ungrouped') }}
              </span>
            </span>
            <Badge v-if="p.attendance_status !== 'present'" variant="secondary">
              {{ t(`assessmentSession.attendance.${p.attendance_status}`) }}
            </Badge>
            <span class="text-footnote text-muted-foreground">
              {{ collectState(p) === 'none' ? t('capture.state.none') : t(`capture.state.${collectState(p)}`, { count: p.page_count }) }}
            </span>
            <ChevronRight class="size-4 text-muted-foreground" aria-hidden="true" />
          </button>
        </li>
      </ul>
    </template>

    <!-- 拍照 -->
    <template v-else>
      <header class="sticky top-0 z-10 flex items-center gap-2 border-b bg-background py-2 pl-2 pr-28">
        <Button variant="ghost" size="icon" class="size-11 shrink-0" :aria-label="t('capture.backToList')" @click="backToList">
          <ChevronLeft class="size-5" />
        </Button>
        <!-- 始终显示正在拍谁,避免拍错人 -->
        <div class="min-w-0">
          <h1 class="truncate text-title">
            {{ current.display_name ?? '—' }}
            <span v-if="current.identifier_hint" class="text-muted-foreground">({{ current.identifier_hint }})</span>
          </h1>
          <p class="truncate text-footnote text-muted-foreground">
            {{ showGroups ? `${current.group_label ?? t('assessmentSession.groups.ungrouped')} · ` : '' }}{{ t('capture.pageCount', { count: pageTotal }) }}
          </p>
        </div>
      </header>

      <div class="flex-1 space-y-3 p-4">
        <p v-if="pageTotal === 0" class="py-10 text-center text-callout text-muted-foreground">{{ t('capture.emptyHint') }}</p>
        <p v-if="otherPageCount > 0" class="text-footnote text-muted-foreground">
          {{ t('capture.otherPages', { count: otherPageCount }) }}
        </p>
        <div v-for="pageId in earlierOwnPages" :key="pageId" class="flex items-center gap-3 rounded-xl border px-3 py-2">
          <Check class="size-4 text-success" aria-hidden="true" />
          <span class="flex-1 text-callout">{{ t('capture.earlierPage') }}</span>
          <Button variant="ghost" size="icon" class="size-11" :aria-label="t('capture.delete')" @click="removePage(pageId)">
            <Trash2 class="size-4" />
          </Button>
        </div>
        <ul class="grid grid-cols-2 gap-3">
          <li v-for="(shot, index) in currentShots" :key="shot.uploadId" class="overflow-hidden rounded-xl border">
            <img :src="shot.preview" :alt="t('capture.photoAlt', { index: index + 1 })" class="aspect-3/4 w-full bg-muted object-contain">
            <div class="flex items-center gap-1 px-2 py-1">
              <span class="flex min-w-0 flex-1 items-center gap-1.5 text-footnote" :class="shot.status === 'failed' ? 'text-destructive' : 'text-muted-foreground'">
                <Spinner v-if="shot.status === 'queued' || shot.status === 'uploading'" class="size-3.5" />
                <StatusGlyph v-else :kind="shot.status === 'failed' ? 'failed' : 'done'" :size="14" />
                <span class="truncate">{{ t(`capture.upload.${shot.status}`) }}</span>
              </span>
              <Button v-if="shot.status === 'failed'" variant="ghost" size="icon" class="size-10" :aria-label="t('capture.retry')" @click="retry(shot)">
                <RotateCw class="size-4" />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                class="size-10"
                :disabled="shot.status === 'uploading'"
                :aria-label="t('capture.delete')"
                @click="removeShot(shot)"
              >
                <Trash2 class="size-4" />
              </Button>
            </div>
          </li>
        </ul>
      </div>

      <footer class="sticky bottom-0 space-y-2 border-t bg-background p-4 pb-[max(1rem,env(safe-area-inset-bottom))]">
        <div class="flex gap-2">
          <!-- 局域网多为 HTTP,浏览器不提供网页取景接口,因此用文件输入调起系统相机 -->
          <Button as="label" shape="rect" size="lg" class="h-12 flex-1" :class="atLimit || preparing ? 'pointer-events-none opacity-50' : ''">
            <Spinner v-if="preparing" class="size-5" />
            <Camera v-else class="size-5" />
            {{ t(pageTotal === 0 ? 'capture.shoot' : 'capture.shootNext') }}
            <input type="file" accept="image/*" capture="environment" class="sr-only" :disabled="atLimit || preparing" @change="onFiles">
          </Button>
          <Button as="label" variant="outline" shape="rect" size="lg" class="h-12" :class="atLimit || preparing ? 'pointer-events-none opacity-50' : ''">
            <ImageIcon class="size-5" />
            {{ t('capture.album') }}
            <input type="file" accept="image/*" multiple class="sr-only" :disabled="atLimit || preparing" @change="onFiles">
          </Button>
        </div>
        <p v-if="unsentCount > 0" class="flex h-12 items-center justify-center text-callout text-muted-foreground" aria-live="polite">
          {{ t('capture.waitUpload') }}
        </p>
        <!-- 中途停下也要有明确出口:只点左上角返回会让这名学生停在“未完成” -->
        <div v-else class="flex flex-wrap gap-2">
          <Button
            :variant="hasNext ? 'outline' : 'secondary'"
            shape="rect"
            size="lg"
            class="h-12 flex-auto px-3"
            :disabled="pageTotal === 0 || preparing || submitting"
            @click="finishCurrent(false)"
          >
            <Spinner v-if="submitting && !hasNext" class="size-5" />{{ t('capture.finishBack') }}
          </Button>
          <Button
            v-if="hasNext"
            variant="secondary"
            shape="rect"
            size="lg"
            class="h-12 flex-auto px-3"
            :disabled="pageTotal === 0 || preparing || submitting"
            @click="finishCurrent(true)"
          >
            <Spinner v-if="submitting" class="size-5" />{{ t('capture.finishNext') }}
          </Button>
        </div>
      </footer>
    </template>
  </main>
</template>
