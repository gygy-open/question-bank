import { computed, ref } from 'vue'
import { useLocalStorage } from '@vueuse/core'

/**
 * Desktop update check.
 *
 * Compares the running app version (from the backend `/system/version`) against
 * the latest published GitHub Release and exposes whether an update is
 * available. State is module-level, so the layout toast and the about page share it.
 *
 * Only the GitHub result is cached in localStorage (6h, keyed by the version it was
 * computed for). The running version is always fetched from the backend, so an
 * upgrade is reflected immediately, and the in-flight flag is never persisted.
 */

interface VersionInfo {
  version: string
  repo: string
  releases_url: string
  platform?: 'windows' | 'macos' | 'unsupported'
  /** 桌面测试版与正式版是并存的两个应用：测试版只应提示预发布版本。 */
  channel?: 'stable' | 'preview'
  desktop_updater_supported?: boolean
}

export type DesktopUpdatePhase = 'idle' | 'downloading' | 'verifying' | 'ready' | 'applying' | 'error'

export interface DesktopUpdateStatus {
  state: DesktopUpdatePhase
  version: string | null
  asset_name: string | null
  downloaded_bytes: number
  total_bytes: number
  percent: number
  speed_bps: number
  sha256_verified: boolean
  /** 失败原因错误码（按 `apiErrors.<code>` 翻译）；`ready` 时有值表示上次安装没有完成。 */
  error_code: string | null
  /** 英文技术细节，仅用于排查。 */
  error_detail: string | null
  release_url: string | null
  platform: 'windows' | 'macos' | 'unsupported'
  active_import_tasks?: number
}

/**
 * 安装阶段的全屏遮罩状态：
 * - `restarting`：Windows 安装器已启动（等待 UAC / 正在安装 / 新版服务启动中）；
 * - `timeout`：服务断开后迟迟没有恢复，提示用户手动重新打开；
 * - `macQuit`：macOS 已打开安装包并退出应用，提示用户拖入覆盖。
 */
export type RestartPhase = 'idle' | 'restarting' | 'timeout' | 'macQuit'

interface UpdateState {
  current: string
  latest: string
  hasUpdate: boolean
  releaseUrl: string
  releaseNotes: string
  publishedAt: string
  checkedAt: number
  checking: boolean
  error: string | null
  desktopUpdaterSupported: boolean
  platform: 'windows' | 'macos' | 'unsupported'
}

interface ParsedVersion {
  core: number[]
  /** `null` means no pre-release suffix (a full release, which outranks any pre-release). */
  prerelease: string[] | null
}

/** Parse `v1.2.3-beta.1` into its numeric core and pre-release identifiers, per semver rules. */
function parseVersion(v: string): ParsedVersion {
  const stripped = v.replace(/^v/, '').split('+')[0] ?? ''
  const [corePart, ...preParts] = stripped.split('-')
  const core = (corePart ?? '').split('.').map((n) => Number.parseInt(n, 10) || 0)
  const prereleaseStr = preParts.join('-')
  const prerelease = prereleaseStr ? prereleaseStr.split('.') : null
  return { core, prerelease }
}

/** Compares two semver-like identifiers the way semver does: numeric fields compare numerically. */
function compareIdentifier(a: string, b: string): number {
  const na = Number.parseInt(a, 10)
  const nb = Number.parseInt(b, 10)
  const aIsNum = !Number.isNaN(na) && String(na) === a
  const bIsNum = !Number.isNaN(nb) && String(nb) === b
  if (aIsNum && bIsNum) return na - nb
  if (aIsNum) return -1 // numeric identifiers sort before alphanumeric ones
  if (bIsNum) return 1
  return a < b ? -1 : a > b ? 1 : 0
}

/** Returns >0 if `latest` is newer than `current`, <0 if older, 0 if equal. */
function compareVersions(latest: string, current: string): number {
  const a = parseVersion(latest)
  const b = parseVersion(current)
  const len = Math.max(a.core.length, b.core.length)
  for (let i = 0; i < len; i++) {
    const diff = (a.core[i] ?? 0) - (b.core[i] ?? 0)
    if (diff !== 0) return diff
  }
  // Same core version: no pre-release suffix outranks any pre-release (1.0.0 > 1.0.0-beta.1).
  if (a.prerelease === null && b.prerelease === null) return 0
  if (a.prerelease === null) return 1
  if (b.prerelease === null) return -1
  const preLen = Math.max(a.prerelease.length, b.prerelease.length)
  for (let i = 0; i < preLen; i++) {
    const pa = a.prerelease[i]
    const pb = b.prerelease[i]
    if (pa === undefined) return -1
    if (pb === undefined) return 1
    const diff = compareIdentifier(pa, pb)
    if (diff !== 0) return diff
  }
  return 0
}

/** Returns true when `latest` is strictly newer than `current`. */
function isNewer(latest: string, current: string): boolean {
  return compareVersions(latest, current) > 0
}

interface GithubRelease {
  tag_name: string
  html_url: string
  body?: string
  published_at?: string
  draft: boolean
  prerelease: boolean
}

/**
 * `/releases/latest` silently ignores pre-releases, so a user tracking a pre-release
 * channel would never be told about a newer alpha/beta/rc. When the installed version
 * is itself a pre-release, fall back to the full releases list instead.
 *
 * `prereleaseOnly`: the desktop preview build is a separate side-by-side app, so a
 * stable release is not an update for it (its installer would upgrade the stable app).
 */
async function fetchLatestRelease(
  repo: string,
  includePrerelease: boolean,
  prereleaseOnly = false,
): Promise<GithubRelease | null> {
  const headers = { Accept: 'application/vnd.github+json' }
  if (!includePrerelease) {
    return $fetch<GithubRelease>(`https://api.github.com/repos/${repo}/releases/latest`, { headers })
  }
  const releases = await $fetch<GithubRelease[]>(`https://api.github.com/repos/${repo}/releases`, { headers })
  return releases.find((r) => !r.draft && (!prereleaseOnly || parseVersion(r.tag_name).prerelease !== null)) ?? null
}

const SIX_HOURS = 6 * 60 * 60 * 1000
const CACHE_KEY = 'update-check-v2'
// v1 persisted `current` and `checking`; a stale `checking: true` blocked every later check.
const LEGACY_CACHE_KEY = 'update-check'

interface ReleaseCache {
  /** Installed version the cached GitHub result was fetched for. */
  checkedFor: string
  latest: string
  releaseUrl: string
  releaseNotes?: string
  publishedAt?: string
  checkedAt: number
}

const current = ref('')
const checking = ref(false)
const error = ref<string | null>(null)
const desktopUpdaterSupported = ref(false)
const runtimePlatform = ref<'windows' | 'macos' | 'unsupported'>('unsupported')
let inflight: Promise<void> | null = null

const JUST_UPDATED_KEY = 'desktop-just-updated-version'
// 服务断开（旧进程已被安装器结束）后最多等待新版恢复的时间；首次迁移可能较慢，给足余量。
const RESTART_RECOVER_TIMEOUT = 5 * 60 * 1000

const updaterStatus = ref<DesktopUpdateStatus>({
  state: 'idle',
  version: null,
  asset_name: null,
  downloaded_bytes: 0,
  total_bytes: 0,
  percent: 0,
  speed_bps: 0,
  sha256_verified: false,
  error_code: null,
  error_detail: null,
  release_url: null,
  platform: 'unsupported',
  active_import_tasks: 0,
})
const overlayDismissed = ref(false)
const releaseNotesDialogOpen = ref(false)
const restartPhase = ref<RestartPhase>('idle')
const pendingActiveTasksCount = ref(0)
let pollTimer: ReturnType<typeof setInterval> | null = null
let restartTimer: ReturnType<typeof setInterval> | null = null

function stopStatusPolling() {
  if (pollTimer !== null) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

function stopRestartPolling() {
  if (restartTimer !== null) {
    clearInterval(restartTimer)
    restartTimer = null
  }
}

function useReleaseCache() {
  if (typeof localStorage !== 'undefined') localStorage.removeItem(LEGACY_CACHE_KEY)
  return useLocalStorage<ReleaseCache>(CACHE_KEY, {
    checkedFor: '',
    latest: '',
    releaseUrl: '',
    releaseNotes: '',
    publishedAt: '',
    checkedAt: 0,
  })
}

export function useUpdateCheck() {
  const cache = useReleaseCache()
  const { $api } = useNuxtApp()

  const state = computed<UpdateState>(() => ({
    current: current.value,
    latest: cache.value.latest,
    hasUpdate: current.value !== '' && cache.value.latest !== '' && isNewer(cache.value.latest, current.value),
    releaseUrl: cache.value.releaseUrl,
    releaseNotes: cache.value.releaseNotes ?? '',
    publishedAt: cache.value.publishedAt ?? '',
    checkedAt: cache.value.checkedAt,
    checking: checking.value,
    error: error.value,
    desktopUpdaterSupported: desktopUpdaterSupported.value,
    platform: runtimePlatform.value,
  }))

  async function run(force: boolean): Promise<void> {
    checking.value = true
    error.value = null
    try {
      const info = await $api<VersionInfo>('/system/version')
      current.value = info.version
      desktopUpdaterSupported.value = Boolean(info.desktop_updater_supported)
      runtimePlatform.value = info.platform ?? 'unsupported'

      const fresh = cache.value.checkedFor === info.version && Date.now() - cache.value.checkedAt < SIX_HOURS
      if (!force && fresh) return

      // Pre-release installs also consider pre-releases (see fetchLatestRelease);
      // the desktop preview app only considers pre-releases.
      const isCurrentPrerelease = parseVersion(info.version).prerelease !== null
      const release = await fetchLatestRelease(info.repo, isCurrentPrerelease, info.channel === 'preview')
      cache.value = {
        checkedFor: info.version,
        latest: release?.tag_name?.replace(/^v/, '') ?? '',
        releaseUrl: release?.html_url || info.releases_url,
        releaseNotes: release?.body?.trim() ?? '',
        publishedAt: release?.published_at ?? '',
        checkedAt: Date.now(),
      }
    } catch (e: unknown) {
      error.value = e instanceof Error ? e.message : 'update check failed'
    } finally {
      checking.value = false
    }
  }

  /** Refreshes the running version, and the GitHub result when stale or `force`d. */
  async function check(force = false): Promise<void> {
    if (inflight) {
      await inflight
      if (!force) return
    }
    inflight = run(force).finally(() => {
      inflight = null
    })
    await inflight
  }

  /** 拉取桌面后端当前的更新下载/校验状态，支持刷新页面后无缝续接进度。 */
  async function fetchUpdaterStatus(): Promise<DesktopUpdateStatus | null> {
    if (!desktopUpdaterSupported.value) return null
    try {
      const status = await $api<DesktopUpdateStatus>('/system/update/status')
      updaterStatus.value = status
      if (status.state === 'downloading' || status.state === 'verifying') {
        ensureStatusPolling()
      } else {
        stopStatusPolling()
      }
      return status
    } catch {
      return null
    }
  }

  function ensureStatusPolling() {
    if (pollTimer !== null) return
    pollTimer = setInterval(() => {
      void fetchUpdaterStatus()
    }, 1000)
  }

  /** 点击「立即更新」后触发后端流式下载与 SHA-256 校验。 */
  async function startDownload(version?: string): Promise<void> {
    if (!desktopUpdaterSupported.value) return
    overlayDismissed.value = false
    const target = version || state.value.latest || undefined
    const status = await $api<DesktopUpdateStatus>('/system/update/download', {
      method: 'POST',
      body: { version: target },
    })
    updaterStatus.value = status
    if (status.state === 'downloading' || status.state === 'verifying') {
      ensureStatusPolling()
    }
  }

  /** 取消进行中的下载并隐藏进度卡片。 */
  async function cancelDownload(): Promise<void> {
    stopStatusPolling()
    try {
      const status = await $api<DesktopUpdateStatus>('/system/update/cancel', { method: 'POST' })
      updaterStatus.value = status
    } catch {
      updaterStatus.value = { ...updaterStatus.value, state: 'idle' }
    }
  }

  /**
   * 安装器启动后的重启等待（仅 Windows 静默安装）。
   *
   * 不再用固定的 20 秒超时：用户在 UAC 弹窗上停留多久都可以。
   * - 服务仍在且后端报告 `ready`：安装器已退出但没完成（取消 UAC / 安装失败），退出遮罩，
   *   进度卡片会显示 `error_code` 并允许再次安装；
   * - 服务断开：旧进程已被安装器结束，持续探活；
   * - 版本号变化：新版已就绪，刷新页面；
   * - 断开后超过 RESTART_RECOVER_TIMEOUT 仍未恢复：切到 `timeout`，提示手动重新打开。
   */
  function startRestartPolling(previousVersion: string) {
    stopRestartPolling()
    let disconnectedAt: number | null = null

    restartTimer = setInterval(async () => {
      try {
        const info = await $api<VersionInfo>('/system/version')
        if (info.version && info.version !== previousVersion) {
          stopRestartPolling()
          if (typeof sessionStorage !== 'undefined') {
            sessionStorage.setItem(JUST_UPDATED_KEY, info.version)
          }
          window.location.reload()
          return
        }
        // 仍是旧版本且服务在线：看看安装器是否已经（未完成地）退出。
        const status = await $api<DesktopUpdateStatus>('/system/update/status')
        if (status.state !== 'applying') {
          stopRestartPolling()
          restartPhase.value = 'idle'
          overlayDismissed.value = false
          updaterStatus.value = status
        }
      } catch {
        // 旧进程已被安装器结束、新进程启动中：继续等待，直到超时。
        disconnectedAt ??= Date.now()
        if (Date.now() - disconnectedAt > RESTART_RECOVER_TIMEOUT) {
          stopRestartPolling()
          restartPhase.value = 'timeout'
        }
      }
    }, 1000)
  }

  /** 执行安装更新：处理活跃导入任务 409 拦截，并进入对应的重启/退出等待状态。 */
  async function applyUpdate(force = false): Promise<{
    accepted: boolean
    mode?: 'auto_restart' | 'open_installer'
    quitting?: boolean
    blockedByImports?: boolean
  }> {
    pendingActiveTasksCount.value = 0
    try {
      const res = await $api<{ accepted: boolean; mode: 'auto_restart' | 'open_installer'; quitting: boolean }>(
        '/system/update/apply',
        {
          method: 'POST',
          body: { force },
        },
      )
      if (res.accepted && res.mode === 'auto_restart') {
        restartPhase.value = 'restarting'
        stopStatusPolling()
        startRestartPolling(current.value)
      } else if (res.accepted && res.mode === 'open_installer' && res.quitting) {
        restartPhase.value = 'macQuit'
        stopStatusPolling()
      }
      return res
    } catch (e: unknown) {
      const data = (e as { data?: { code?: string; params?: { count?: number } } })?.data
      if (data?.code === 'update.active_import_tasks') {
        pendingActiveTasksCount.value = data.params?.count ?? 1
        return { accepted: false, blockedByImports: true }
      }
      throw e
    }
  }

  function consumeJustUpdatedVersion(): string | null {
    if (typeof sessionStorage === 'undefined') return null
    const ver = sessionStorage.getItem(JUST_UPDATED_KEY)
    if (ver) sessionStorage.removeItem(JUST_UPDATED_KEY)
    return ver
  }

  function dismissOverlay() {
    overlayDismissed.value = true
  }

  function reopenOverlay() {
    overlayDismissed.value = false
  }

  function openReleaseNotesDialog() {
    releaseNotesDialogOpen.value = true
  }

  function closeReleaseNotesDialog() {
    releaseNotesDialogOpen.value = false
  }

  return {
    state,
    check,
    updaterStatus,
    overlayDismissed,
    releaseNotesDialogOpen,
    restartPhase,
    pendingActiveTasksCount,
    fetchUpdaterStatus,
    startDownload,
    cancelDownload,
    applyUpdate,
    consumeJustUpdatedVersion,
    dismissOverlay,
    reopenOverlay,
    openReleaseNotesDialog,
    closeReleaseNotesDialog,
  }
}
