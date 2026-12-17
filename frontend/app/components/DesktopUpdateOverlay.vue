<script setup lang="ts">
import { computed } from 'vue'
import { useLocalStorage } from '@vueuse/core'
import { Archive, CheckCircle2, Download, ExternalLink, Loader2, RefreshCw, Sparkles, X, AlertCircle } from '@lucide/vue'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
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

const { t, locale } = useI18n()
const { user } = useAuth()
const isSuperuser = computed(() => !!user.value?.is_superuser)
const ignoredVersion = useLocalStorage('ignored-update-version', '')

const {
  state,
  updaterStatus,
  overlayDismissed,
  releaseNotesDialogOpen,
  restartPhase,
  pendingActiveTasksCount,
  startDownload,
  cancelDownload,
  applyUpdate,
  dismissOverlay,
  closeReleaseNotesDialog,
} = useUpdateCheck()

/** 安全渲染 GitHub Release Notes 的常见 Markdown 语法（先全量 HTML 转义，杜绝 XSS）。 */
function escapeHtml(raw: string): string {
  return raw
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
}

function formatInlineMarkdown(line: string): string {
  return escapeHtml(line)
    .replace(/`([^`]+)`/g, '<code class="rounded bg-muted px-1 py-0.5 text-[11px] font-mono">$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong class="font-semibold text-foreground">$1</strong>')
    .replace(
      /\[([^\]]+)\]\((https:\/\/[^)\s]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer" class="text-primary underline underline-offset-2">$1</a>',
    )
}

const renderedReleaseNotes = computed(() => {
  const raw = state.value.releaseNotes.trim()
  if (!raw) return ''
  const lines = raw.split(/\r?\n/)
  const html: string[] = []
  let inList = false

  const closeList = () => {
    if (inList) {
      html.push('</ul>')
      inList = false
    }
  }

  for (const line of lines) {
    const trimmed = line.trim()
    if (!trimmed) {
      closeList()
      continue
    }
    const headingMatch = trimmed.match(/^(#{1,3})\s+(.+)$/)
    if (headingMatch) {
      closeList()
      const level = headingMatch[1]?.length ?? 2
      const text = formatInlineMarkdown(headingMatch[2] ?? '')
      const cls = level === 1 ? 'text-sm font-bold text-foreground mt-3 mb-1.5' : 'text-xs font-semibold text-foreground mt-3 mb-1'
      html.push(`<h4 class="${cls}">${text}</h4>`)
      continue
    }
    const listMatch = trimmed.match(/^[-*•]\s+(.+)$/)
    if (listMatch) {
      if (!inList) {
        html.push('<ul class="list-disc space-y-1 pl-4 text-xs leading-relaxed text-muted-foreground">')
        inList = true
      }
      html.push(`<li>${formatInlineMarkdown(listMatch[1] ?? '')}</li>`)
      continue
    }
    closeList()
    html.push(`<p class="text-xs leading-relaxed text-muted-foreground my-1">${formatInlineMarkdown(trimmed)}</p>`)
  }
  closeList()
  return html.join('')
})

const publishedDateText = computed(() => {
  if (!state.value.publishedAt) return ''
  const date = new Date(state.value.publishedAt)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat(locale.value || 'zh-CN', { dateStyle: 'medium' }).format(date)
})

async function handleDialogPrimaryAction() {
  closeReleaseNotesDialog()
  if (state.value.desktopUpdaterSupported) {
    if (updaterStatus.value.state === 'ready') {
      await handleApply(false)
    } else {
      await handleRetry()
    }
  } else {
    openManualRelease()
  }
}

function handleIgnoreFromDialog() {
  if (state.value.latest) {
    ignoredVersion.value = state.value.latest
  }
  closeReleaseNotesDialog()
}

const showCard = computed(() => {
  if (!state.value.desktopUpdaterSupported || restartPhase.value !== 'idle' || overlayDismissed.value) return false
  return ['downloading', 'verifying', 'ready', 'error'].includes(updaterStatus.value.state)
})

/** 后端失败原因都是错误码，按 apiErrors.<code> 翻译成当前界面语言。 */
const errorCodeText = computed(() => {
  const code = updaterStatus.value.error_code
  return code ? t(`apiErrors.${code}`) : ''
})

/** API 错误经 api 插件处理后 data.detail 已是当前语言文案；没有时退回原始异常信息。 */
function apiErrorMessage(e: unknown): string {
  const detail = (e as { data?: { detail?: unknown } })?.data?.detail
  if (typeof detail === 'string' && detail) return detail
  return e instanceof Error ? e.message : String(e)
}

const targetVersion = computed(() => updaterStatus.value.version || state.value.latest || '')

const speedText = computed(() => {
  const bps = updaterStatus.value.speed_bps
  if (!bps || bps <= 0) return ''
  if (bps >= 1024 * 1024) return `${(bps / (1024 * 1024)).toFixed(1)} MB/s`
  return `${Math.round(bps / 1024)} KB/s`
})

const activeTasksDialogOpen = computed({
  get: () => pendingActiveTasksCount.value > 0,
  set: (val: boolean) => {
    if (!val) pendingActiveTasksCount.value = 0
  },
})

async function handleApply(force = false) {
  try {
    const res = await applyUpdate(force)
    // macOS 无托盘可退出时（理论上不会发生）只提示已打开安装包。
    if (res.accepted && res.mode === 'open_installer' && !res.quitting) {
      toast.success(t('layout.update.macosInstallerOpened'))
    }
  } catch (e: unknown) {
    toast.error(t('layout.update.applyFailed'), { description: apiErrorMessage(e) })
  }
}

async function handleRetry() {
  try {
    await startDownload(targetVersion.value)
  } catch (e: unknown) {
    toast.error(t('layout.update.downloadFailed'), { description: apiErrorMessage(e) })
  }
}

function reloadPage() {
  window.location.reload()
}

function openManualRelease() {
  const url = updaterStatus.value.release_url || state.value.releaseUrl
  if (url) window.open(url, '_blank', 'noopener,noreferrer')
}
</script>

<template>
  <!-- GitHub Release Notes 更新说明弹窗 -->
  <Dialog v-model:open="releaseNotesDialogOpen">
    <DialogContent class="sm:max-w-lg">
      <DialogHeader>
        <DialogTitle class="flex items-center gap-2">
          <Sparkles class="size-4 text-primary" />
          <span>{{ t('layout.update.releaseNotesTitle', { version: targetVersion }) }}</span>
        </DialogTitle>
        <DialogDescription class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
          <span>{{ t('layout.update.versionDiff', { current: state.current, latest: targetVersion }) }}</span>
          <span v-if="publishedDateText">· {{ publishedDateText }}</span>
        </DialogDescription>
      </DialogHeader>

      <div class="qb-scroll max-h-72 overflow-y-auto rounded-lg border bg-muted/30 p-3.5">
        <div v-if="renderedReleaseNotes" v-html="renderedReleaseNotes" />
        <p v-else class="text-xs text-muted-foreground">
          {{ t('layout.update.noReleaseNotes') }}
        </p>
      </div>

      <DialogFooter class="flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div class="flex items-center gap-2">
          <Button variant="ghost" size="sm" class="text-xs text-muted-foreground" @click="handleIgnoreFromDialog">
            {{ t('layout.update.ignore') }}
          </Button>
          <Button v-if="isSuperuser" variant="outline" size="sm" class="text-xs" as-child @click="closeReleaseNotesDialog">
            <NuxtLink to="/settings/backup">
              <Archive class="mr-1.5 size-3.5" />
              {{ t('about.backupFirst') }}
            </NuxtLink>
          </Button>
        </div>

        <div class="flex items-center justify-end gap-2">
          <Button variant="ghost" size="sm" class="text-xs" @click="closeReleaseNotesDialog">
            {{ t('layout.update.later') }}
          </Button>
          <Button v-if="isSuperuser" size="sm" class="text-xs" @click="handleDialogPrimaryAction">
            <Download v-if="state.desktopUpdaterSupported" class="mr-1.5 size-3.5" />
            <ExternalLink v-else class="mr-1.5 size-3.5" />
            {{
              state.desktopUpdaterSupported
                ? (updaterStatus.state === 'ready'
                    ? (state.platform === 'macos' ? t('layout.update.openInstaller') : t('layout.update.restartAndInstall'))
                    : t('layout.update.downloadAndUpdate'))
                : t('layout.update.download')
            }}
          </Button>
        </div>
      </DialogFooter>
    </DialogContent>
  </Dialog>

  <!-- 右下角非阻塞更新进度 / 就绪浮卡 -->
  <Transition
    enter-active-class="transition duration-200 ease-out"
    enter-from-class="translate-y-3 opacity-0"
    enter-to-class="translate-y-0 opacity-100"
    leave-active-class="transition duration-150 ease-in"
    leave-from-class="translate-y-0 opacity-100"
    leave-to-class="translate-y-3 opacity-0"
  >
    <div
      v-if="showCard"
      class="fixed right-4 bottom-4 z-50 w-88 max-w-[calc(100vw-2rem)] rounded-xl border bg-background/95 p-4 shadow-lg backdrop-blur"
    >
      <div class="flex items-start justify-between gap-2">
        <div class="flex items-center gap-2 text-sm font-semibold">
          <Download v-if="updaterStatus.state === 'downloading'" class="size-4 text-primary" />
          <Loader2 v-else-if="updaterStatus.state === 'verifying'" class="size-4 animate-spin text-primary" />
          <CheckCircle2 v-else-if="updaterStatus.state === 'ready'" class="size-4 text-emerald-600 dark:text-emerald-400" />
          <AlertCircle v-else class="size-4 text-destructive" />

          <span v-if="updaterStatus.state === 'downloading'">
            {{ t('layout.update.downloadingTitle', { version: targetVersion }) }}
          </span>
          <span v-else-if="updaterStatus.state === 'verifying'">
            {{ t('layout.update.verifyingTitle') }}
          </span>
          <span v-else-if="updaterStatus.state === 'ready'">
            {{ t('layout.update.readyTitle', { version: targetVersion }) }}
          </span>
          <span v-else>
            {{ t('layout.update.errorTitle') }}
          </span>
        </div>

        <button
          v-if="updaterStatus.state !== 'verifying'"
          type="button"
          class="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          :aria-label="t('common.close')"
          @click="dismissOverlay"
        >
          <X class="size-3.5" />
        </button>
      </div>

      <!-- 下载进度条 -->
      <div v-if="updaterStatus.state === 'downloading'" class="mt-3 space-y-2">
        <div class="h-2 w-full overflow-hidden rounded-full bg-secondary">
          <div
            class="h-full rounded-full bg-primary transition-all duration-300"
            :style="{ width: `${Math.max(4, updaterStatus.percent)}%` }"
          />
        </div>
        <div class="flex items-center justify-between text-xs text-muted-foreground">
          <span>{{ Math.round(updaterStatus.percent) }}%<template v-if="speedText"> · {{ speedText }}</template></span>
          <Button variant="ghost" size="sm" class="h-6 px-2 text-xs" @click="cancelDownload">
            {{ t('common.cancel') }}
          </Button>
        </div>
      </div>

      <!-- 校验中 -->
      <p v-else-if="updaterStatus.state === 'verifying'" class="mt-2 text-xs text-muted-foreground">
        {{ t('layout.update.verifyingDesc') }}
      </p>

      <!-- 已下载并校验完成 -->
      <div v-else-if="updaterStatus.state === 'ready'" class="mt-2 space-y-3">
        <p class="text-xs leading-relaxed text-muted-foreground">
          {{ state.platform === 'macos' ? t('layout.update.readyDescMacos') : t('layout.update.readyDescWindows') }}
        </p>
        <!-- 上一次安装没有完成（如取消了 UAC 授权）时的提示，安装包仍在，可直接再次安装 -->
        <p v-if="errorCodeText" class="text-xs leading-relaxed text-warning-soft-foreground">
          {{ errorCodeText }}
        </p>
        <div class="flex flex-wrap items-center gap-2">
          <Button size="sm" class="h-8 text-xs" @click="handleApply(false)">
            <RefreshCw class="mr-1.5 size-3.5" />
            {{ state.platform === 'macos' ? t('layout.update.openInstaller') : t('layout.update.restartAndInstall') }}
          </Button>
          <Button variant="outline" size="sm" class="h-8 text-xs" as-child>
            <NuxtLink to="/settings/backup">
              <Archive class="mr-1.5 size-3.5" />
              {{ t('about.backupFirst') }}
            </NuxtLink>
          </Button>
        </div>
      </div>

      <!-- 失败兜底 -->
      <div v-else-if="updaterStatus.state === 'error'" class="mt-2 space-y-3">
        <p class="text-xs leading-relaxed text-destructive">
          {{ errorCodeText || t('layout.update.downloadFailed') }}
        </p>
        <div class="flex items-center gap-2">
          <Button size="sm" class="h-8 text-xs" @click="handleRetry">
            {{ t('layout.update.retry') }}
          </Button>
          <Button variant="outline" size="sm" class="h-8 text-xs" @click="openManualRelease">
            <ExternalLink class="mr-1.5 size-3.5" />
            {{ t('layout.update.manualDownload') }}
          </Button>
        </div>
      </div>
    </div>
  </Transition>

  <!-- 进行中的 AI 导入任务二次确认 -->
  <AlertDialog v-model:open="activeTasksDialogOpen">
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{{ t('layout.update.activeImportsTitle') }}</AlertDialogTitle>
        <AlertDialogDescription>
          {{ t('layout.update.activeImportsDesc', { count: pendingActiveTasksCount }) }}
        </AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel>{{ t('layout.update.later') }}</AlertDialogCancel>
        <AlertDialogAction @click="handleApply(true)">
          {{ t('layout.update.forceInstall') }}
        </AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>

  <!-- 安装阶段全屏遮罩：Windows 静默安装重启 / 重启超时 / macOS 已打开安装包并退出 -->
  <div
    v-if="restartPhase !== 'idle'"
    class="fixed inset-0 z-[100] flex items-center justify-center bg-background/90 backdrop-blur-sm"
  >
    <div class="flex max-w-sm flex-col items-center gap-4 rounded-2xl border bg-card p-8 text-center shadow-xl">
      <div class="rounded-2xl bg-background p-3 shadow-sm ring-1 ring-border">
        <img src="/logo.svg" :alt="t('app.name')" class="size-12" />
      </div>

      <template v-if="restartPhase === 'restarting'">
        <div class="flex items-center gap-2 text-base font-semibold">
          <Loader2 class="size-4 animate-spin text-primary" />
          <span>{{ t('layout.update.restartingTitle', { version: targetVersion }) }}</span>
        </div>
        <p class="text-xs leading-relaxed text-muted-foreground">
          {{ t('layout.update.restartingDesc') }}
        </p>
      </template>

      <template v-else-if="restartPhase === 'timeout'">
        <div class="flex items-center gap-2 text-base font-semibold">
          <AlertCircle class="size-4 text-warning" />
          <span>{{ t('layout.update.restartTimeoutTitle') }}</span>
        </div>
        <p class="text-xs leading-relaxed text-muted-foreground">
          {{ t('layout.update.restartTimeoutDesc') }}
        </p>
        <Button size="sm" class="text-xs" @click="reloadPage">
          <RefreshCw class="mr-1.5 size-3.5" />
          {{ t('layout.update.reload') }}
        </Button>
      </template>

      <template v-else-if="restartPhase === 'macQuit'">
        <div class="flex items-center gap-2 text-base font-semibold">
          <CheckCircle2 class="size-4 text-primary" />
          <span>{{ t('layout.update.macQuitTitle', { version: targetVersion }) }}</span>
        </div>
        <p class="text-xs leading-relaxed text-muted-foreground">
          {{ t('layout.update.macQuitDesc') }}
        </p>
      </template>
    </div>
  </div>
</template>
