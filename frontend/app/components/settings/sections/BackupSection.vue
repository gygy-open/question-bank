<script setup lang="ts">
import { Download, FolderOpen, MoreHorizontal, RotateCcw, Trash2, Upload } from '@lucide/vue'
import { toast } from 'vue-sonner'
import SettingsGroup from '~/components/settings/SettingsGroup.vue'
import SettingsRow from '~/components/settings/SettingsRow.vue'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuSeparator,
  ContextMenuTrigger,
} from '@/components/ui/context-menu'
import { confirmAction } from '@/composables/useConfirm'
import { getApiErrorCodeMessage } from '@/lib/apiErrors'
import { formatDateTime } from '@/lib/locale'

interface BackupSnapshot {
  name: string
  kind: string
  size_bytes: number
  created_at: string
  restorable: boolean
}

interface BackupOverview {
  db_type: string
  supports_full_backup: boolean
  supports_restore: boolean
  can_open_folder: boolean
  data_dir: string
  backups_dir: string
  db_size_bytes: number
  media_file_count: number
  media_size_bytes: number
  total_size_bytes: number
  snapshots: BackupSnapshot[]
}

interface BackupInspectResult {
  valid: boolean
  compatible: boolean
  incompatible_reason: string | null
  needs_migration: boolean
  app_version: string | null
  db_revision: string | null
  created_at: string | null
  db_size_bytes: number
  media_file_count: number
  media_size_bytes: number
}

const { t } = useI18n()
const { $api } = useNuxtApp()
const { logout } = useAuth()

const loading = ref(true)
const overview = ref<BackupOverview | null>(null)
const exporting = ref(false)
const restoring = ref(false)
const busySnapshot = ref<string | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)

function formatBytes(bytes: number): string {
  if (!bytes || bytes < 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  let value = bytes
  let idx = 0
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024
    idx += 1
  }
  return `${value >= 10 || idx === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[idx]}`
}

function snapshotKindLabel(kind: string): string {
  if (kind === 'pre-upgrade' || kind === 'pre-upgrade-mysql') return t('settings.backup.kinds.preUpgrade')
  if (kind === 'pre-restore') return t('settings.backup.kinds.preRestore')
  if (kind === 'failed') return t('settings.backup.kinds.failed')
  if (kind === 'legacy') return t('settings.backup.kinds.legacy')
  return t('settings.backup.kinds.snapshot')
}

async function refresh() {
  loading.value = true
  try {
    overview.value = await $api<BackupOverview>('/backups/info')
  } catch (e: unknown) {
    toast.error(getApiErrorCodeMessage(e) || t('settings.backup.toast.loadFailed'))
  } finally {
    loading.value = false
  }
}

onMounted(refresh)

async function handleExport() {
  if (exporting.value) return
  exporting.value = true
  try {
    const res = await $api.raw<Blob>('/backups/export', {
      method: 'POST',
      responseType: 'blob',
    })
    const blob = res._data
    if (!blob) throw new Error('empty backup')
    const disposition = res.headers.get('content-disposition') || ''
    const match = disposition.match(/filename="?([^"]+)"?/i)
    const filename = match?.[1] || `QuestionBank-backup.zip`
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    toast.success(t('settings.backup.toast.exportSuccess'))
  } catch (e: unknown) {
    toast.error(getApiErrorCodeMessage(e) || t('settings.backup.toast.exportFailed'))
  } finally {
    exporting.value = false
  }
}

function triggerFilePick() {
  fileInput.value?.click()
}

async function handleFileSelected(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return

  restoring.value = true
  try {
    const inspectForm = new FormData()
    inspectForm.append('file', file)
    const info = await $api<BackupInspectResult>('/backups/inspect', {
      method: 'POST',
      body: inspectForm,
    })

    if (!info.compatible) {
      toast.error(t('settings.backup.toast.incompatible'), {
        description: info.incompatible_reason || undefined,
      })
      return
    }

    const summaryParts = [
      info.app_version ? t('settings.backup.inspect.version', { version: info.app_version }) : null,
      info.created_at ? t('settings.backup.inspect.time', { time: formatDateTime(info.created_at) }) : null,
      t('settings.backup.inspect.media', { count: info.media_file_count, size: formatBytes(info.media_size_bytes) }),
    ].filter(Boolean)

    const ok = await confirmAction({
      title: t('settings.backup.restoreConfirmTitle'),
      description: t('settings.backup.restoreConfirmDescription', { summary: summaryParts.join(' · ') }),
      confirmLabel: t('settings.backup.restoreConfirmAction'),
      destructive: true,
    })
    if (!ok) return

    const restoreForm = new FormData()
    restoreForm.append('file', file)
    await $api('/backups/restore', {
      method: 'POST',
      body: restoreForm,
    })

    toast.success(t('settings.backup.toast.restoreSuccess'), {
      description: t('settings.backup.toast.restoreReloginHint'),
    })
    await logout()
  } catch (e: unknown) {
    toast.error(getApiErrorCodeMessage(e) || t('settings.backup.toast.restoreFailed'))
  } finally {
    restoring.value = false
  }
}

async function handleDownloadSnapshot(snap: BackupSnapshot) {
  busySnapshot.value = snap.name
  try {
    const res = await $api.raw<Blob>(`/backups/snapshots/${encodeURIComponent(snap.name)}/download`, {
      method: 'GET',
      responseType: 'blob',
    })
    const blob = res._data
    if (!blob) throw new Error('empty snapshot')
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = snap.name
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  } catch (e: unknown) {
    toast.error(getApiErrorCodeMessage(e) || t('settings.backup.toast.downloadFailed'))
  } finally {
    busySnapshot.value = null
  }
}

async function handleRestoreSnapshot(snap: BackupSnapshot) {
  const ok = await confirmAction({
    title: t('settings.backup.snapshotRestoreTitle'),
    description: t('settings.backup.snapshotRestoreDescription', {
      name: snap.name,
      time: formatDateTime(snap.created_at),
    }),
    confirmLabel: t('settings.backup.restoreConfirmAction'),
    destructive: true,
  })
  if (!ok) return

  busySnapshot.value = snap.name
  try {
    await $api(`/backups/snapshots/${encodeURIComponent(snap.name)}/restore`, {
      method: 'POST',
    })
    toast.success(t('settings.backup.toast.restoreSuccess'), {
      description: t('settings.backup.toast.restoreReloginHint'),
    })
    await logout()
  } catch (e: unknown) {
    toast.error(getApiErrorCodeMessage(e) || t('settings.backup.toast.restoreFailed'))
  } finally {
    busySnapshot.value = null
  }
}

async function handleDeleteSnapshot(snap: BackupSnapshot) {
  const ok = await confirmAction({
    title: t('settings.backup.snapshotDeleteTitle', { name: snap.name }),
    confirmLabel: t('common.delete'),
    destructive: true,
  })
  if (!ok) return

  busySnapshot.value = snap.name
  try {
    await $api(`/backups/snapshots/${encodeURIComponent(snap.name)}`, {
      method: 'DELETE',
    })
    toast.success(t('settings.backup.toast.deleteSuccess'))
    await refresh()
  } catch (e: unknown) {
    toast.error(getApiErrorCodeMessage(e) || t('settings.backup.toast.deleteFailed'))
  } finally {
    busySnapshot.value = null
  }
}

async function handleOpenFolder(subdir?: 'backups') {
  try {
    await $api('/backups/open-folder', {
      method: 'POST',
      body: subdir ? { subdir } : {},
    })
  } catch (e: unknown) {
    toast.error(getApiErrorCodeMessage(e) || t('settings.backup.toast.openFolderFailed'))
  }
}
</script>

<template>
  <div class="space-y-6">
    <div v-if="loading && !overview" class="flex justify-center py-10">
      <Spinner class="size-5 text-muted-foreground" />
    </div>

    <template v-else-if="overview">
      <!-- 完整备份与换设备（SQLite 桌面/个人模式） -->
      <SettingsGroup
        v-if="overview.supports_full_backup"
        :title="t('settings.backup.fullBackupTitle')"
        :footer="t('settings.backup.fullBackupFooter')"
      >
        <SettingsRow
          :label="t('settings.backup.dataSizeLabel')"
          :description="t('settings.backup.dataSizeDetail', {
            db: formatBytes(overview.db_size_bytes),
            media: formatBytes(overview.media_size_bytes),
            count: overview.media_file_count,
          })"
        >
          <span class="text-callout font-medium text-foreground">
            {{ formatBytes(overview.total_size_bytes) }}
          </span>
        </SettingsRow>
        <SettingsRow
          :label="t('settings.backup.exportLabel')"
          :description="t('settings.backup.exportDescription')"
        >
          <Button :disabled="exporting || restoring" @click="handleExport">
            <Spinner v-if="exporting" class="mr-2 size-4" />
            <Download v-else class="mr-2 size-4" />
            {{ exporting ? t('settings.backup.exporting') : t('settings.backup.exportButton') }}
          </Button>
        </SettingsRow>
        <SettingsRow
          :label="t('settings.backup.restoreLabel')"
          :description="t('settings.backup.restoreDescription')"
        >
          <input
            ref="fileInput"
            type="file"
            accept=".zip,application/zip"
            class="hidden"
            @change="handleFileSelected"
          />
          <Button variant="outline" :disabled="exporting || restoring" @click="triggerFilePick">
            <Spinner v-if="restoring" class="mr-2 size-4" />
            <Upload v-else class="mr-2 size-4" />
            {{ restoring ? t('settings.backup.restoring') : t('settings.backup.restoreButton') }}
          </Button>
        </SettingsRow>
      </SettingsGroup>

      <!-- 服务器 / MySQL 模式提示 -->
      <SettingsGroup
        v-else
        :title="t('settings.backup.serverModeTitle')"
        :footer="t('settings.backup.serverModeFooter')"
      >
        <SettingsRow
          :label="t('settings.backup.dbTypeLabel')"
          :description="t('settings.backup.serverModeDescription')"
        >
          <span class="text-callout font-medium uppercase text-muted-foreground">{{ overview.db_type }}</span>
        </SettingsRow>
      </SettingsGroup>

      <!-- 升级前自动备份快照 -->
      <SettingsGroup
        :title="t('settings.backup.snapshotsTitle')"
        :footer="t('settings.backup.snapshotsFooter')"
      >
        <template v-if="overview.can_open_folder" #action>
          <Button variant="ghost" size="sm" class="h-7 px-2 text-footnote" @click="handleOpenFolder('backups')">
            <FolderOpen class="mr-1.5 size-3.5" />
            {{ t('settings.backup.openFolder') }}
          </Button>
        </template>

        <div
          v-if="overview.snapshots.length === 0"
          class="px-3.5 py-6 text-center text-callout text-muted-foreground"
        >
          {{ t('settings.backup.noSnapshots') }}
        </div>

        <ContextMenu v-for="snap in overview.snapshots" :key="snap.name">
          <ContextMenuTrigger as-child>
            <div class="group flex min-h-12 items-center gap-3 px-3.5 py-2.5">
              <div class="min-w-0 flex-1">
                <div class="truncate text-body font-medium">{{ snap.name }}</div>
                <p class="text-footnote text-muted-foreground">
                  {{ snapshotKindLabel(snap.kind) }} · {{ formatBytes(snap.size_bytes) }} · {{ formatDateTime(snap.created_at) }}
                </p>
              </div>
              <div class="flex shrink-0 items-center">
                <Spinner v-if="busySnapshot === snap.name" class="size-4 text-muted-foreground" />
                <DropdownMenu v-else>
                  <DropdownMenuTrigger as-child>
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      :aria-label="t('settings.backup.snapshotActions')"
                      class="opacity-70 transition-opacity group-hover:opacity-100 focus-visible:opacity-100"
                    >
                      <MoreHorizontal class="size-4" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem @click="handleDownloadSnapshot(snap)">
                      <Download class="mr-2 size-4" />
                      {{ t('settings.backup.downloadSnapshot') }}
                    </DropdownMenuItem>
                    <DropdownMenuItem v-if="snap.restorable" @click="handleRestoreSnapshot(snap)">
                      <RotateCcw class="mr-2 size-4" />
                      {{ t('settings.backup.restoreSnapshot') }}
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem class="text-destructive focus:text-destructive" @click="handleDeleteSnapshot(snap)">
                      <Trash2 class="mr-2 size-4" />
                      {{ t('common.delete') }}
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </div>
            </div>
          </ContextMenuTrigger>
          <ContextMenuContent>
            <ContextMenuItem @click="handleDownloadSnapshot(snap)">
              <Download class="mr-2 size-4" />
              {{ t('settings.backup.downloadSnapshot') }}
            </ContextMenuItem>
            <ContextMenuItem v-if="snap.restorable" @click="handleRestoreSnapshot(snap)">
              <RotateCcw class="mr-2 size-4" />
              {{ t('settings.backup.restoreSnapshot') }}
            </ContextMenuItem>
            <ContextMenuSeparator />
            <ContextMenuItem class="text-destructive focus:text-destructive" @click="handleDeleteSnapshot(snap)">
              <Trash2 class="mr-2 size-4" />
              {{ t('common.delete') }}
            </ContextMenuItem>
          </ContextMenuContent>
        </ContextMenu>
      </SettingsGroup>
    </template>
  </div>
</template>
