<script setup lang="ts">
import { Spinner } from '@/components/ui/spinner'
import { getApiErrorCodeMessage } from '@/lib/apiErrors'
import { formatDateTime } from '@/lib/locale'
import { ArchiveRestore, Database, HardDrive, Server, Check, Upload } from '@lucide/vue'
import { toast } from 'vue-sonner'
import type { SetupStatus } from '@/types'

definePageMeta({
  layout: 'empty',
})

const { t } = useI18n()
const { $api } = useNuxtApp()
const router = useRouter()

type DbType = 'sqlite' | 'mysql' | 'restore'

interface SetupBackupInspect {
  valid: boolean
  compatible: boolean
  incompatible_reason: string | null
  app_version: string | null
  created_at: string | null
  media_file_count: number
  media_size_bytes: number
}

const step = ref<1 | 2>(1)
const dbType = ref<DbType>('sqlite')
const backupFile = ref<File | null>(null)
const backupInfo = ref<SetupBackupInspect | null>(null)
const inspectingBackup = ref(false)
const backupInput = ref<HTMLInputElement | null>(null)

const mysql = reactive({
  host: 'localhost',
  port: 3306,
  user: '',
  password: '',
  database: 'question_bank',
})

const admin = reactive({
  username: 'admin',
  password: '',
  confirm: '',
})

const testing = ref(false)
const testPassed = ref(false)
const submitting = ref(false)
// 首次探测完成前不渲染步骤，避免 Docker 场景下第 1 步一闪而过
const ready = ref(false)
// 数据库在进入本页前已就绪（Docker / 环境变量 DB_URL，或上次只完成了第 1 步）
const dbPreconfigured = ref(false)

onMounted(async () => {
  try {
    const res = await $api<SetupStatus>('/setup/status')
    if (res.db_configured && res.admin_initialized) {
      router.replace('/login')
      return
    }
    if (res.db_configured) {
      dbPreconfigured.value = true
      step.value = 2
    }
  } catch {
    // 忽略，保持在安装页
  } finally {
    ready.value = true
  }
})

function dbPayload() {
  return dbType.value === 'sqlite'
    ? { db_type: 'sqlite' as const }
    : { db_type: 'mysql' as const, mysql: { ...mysql } }
}

// 切换数据库类型时重置连接测试状态
watch(dbType, () => {
  testPassed.value = false
  if (dbType.value !== 'restore') {
    backupFile.value = null
    backupInfo.value = null
  }
})

async function handleBackupSelected(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  inspectingBackup.value = true
  backupFile.value = null
  backupInfo.value = null
  try {
    const form = new FormData()
    form.append('file', file)
    const info = await $api<SetupBackupInspect>('/setup/inspect-backup', {
      method: 'POST',
      body: form,
    })
    if (!info.compatible) {
      toast.error(t('setup.restore.incompatible'), {
        description: info.incompatible_reason || undefined,
      })
      return
    }
    backupFile.value = file
    backupInfo.value = info
  } catch (e: any) {
    toast.error(getApiErrorCodeMessage(e) || e?.data?.detail || t('setup.restore.inspectFailed'))
  } finally {
    inspectingBackup.value = false
  }
}

async function restoreFromBackup() {
  if (!backupFile.value) return
  submitting.value = true
  try {
    const form = new FormData()
    form.append('file', backupFile.value)
    await $api('/setup/restore-backup', {
      method: 'POST',
      body: form,
    })
    toast.success(t('setup.restore.done'))
    router.replace('/login')
  } catch (e: any) {
    toast.error(getApiErrorCodeMessage(e) || e?.data?.detail || t('setup.restore.failed'))
  } finally {
    submitting.value = false
  }
}

async function testConnection() {
  testing.value = true
  testPassed.value = false
  try {
    await $api('/setup/test-db', { method: 'POST', body: dbPayload() })
    testPassed.value = true
    toast.success(t('setup.toast.dbConnected'))
  } catch (e: any) {
    toast.error(getApiErrorCodeMessage(e) || e?.data?.detail || t('setup.toast.connectFailed'))
  } finally {
    testing.value = false
  }
}

async function configureDatabase() {
  if (dbType.value === 'mysql' && !testPassed.value) {
    toast.error(t('setup.toast.testMysqlFirst'))
    return
  }
  submitting.value = true
  try {
    await $api('/setup/database', { method: 'POST', body: dbPayload() })
    toast.success(t('setup.toast.dbReady'))
    step.value = 2
  } catch (e: any) {
    toast.error(getApiErrorCodeMessage(e) || e?.data?.detail || t('setup.toast.dbInitFailed'))
  } finally {
    submitting.value = false
  }
}

async function createAdmin() {
  if (admin.username.trim().length < 1) {
    toast.error(t('setup.toast.usernameRequired'))
    return
  }
  if (admin.password.length < 6) {
    toast.error(t('setup.toast.passwordMin', { min: 6 }))
    return
  }
  if (admin.password !== admin.confirm) {
    toast.error(t('setup.toast.passwordMismatch'))
    return
  }
  submitting.value = true
  try {
    await $api('/setup/admin', {
      method: 'POST',
      body: {
        username: admin.username.trim(),
        password: admin.password,
      },
    })
    toast.success(t('setup.toast.done'))
    router.replace('/login')
  } catch (e: any) {
    toast.error(getApiErrorCodeMessage(e) || e?.data?.detail || t('setup.toast.initFailed'))
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="flex min-h-screen w-full items-center justify-center bg-muted/40 px-4 py-8">
    <Card class="w-full sm:w-[520px]">
      <CardHeader class="space-y-1">
        <div class="flex justify-center mb-2">
          <img src="/logo.svg" alt="Logo" class="h-14 w-auto" />
        </div>
        <CardTitle class="text-2xl text-center">{{ t('setup.title') }}</CardTitle>
        <CardDescription class="text-center">
          {{ dbPreconfigured ? t('setup.descriptionDbReady') : t('setup.description') }}
        </CardDescription>

        <!-- 步骤指示 -->
        <div class="flex items-center justify-center gap-2 pt-4">
          <div class="flex items-center gap-2">
            <span
              class="flex h-7 w-7 items-center justify-center rounded-full text-sm"
              :class="step >= 1 ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground'"
            >
              <Check v-if="step > 1" class="h-4 w-4" />
              <template v-else>1</template>
            </span>
            <span class="text-sm" :class="step >= 1 ? 'font-medium' : 'text-muted-foreground'">{{ t('setup.steps.database') }}</span>
          </div>
          <Separator class="w-8 shrink-0 data-[orientation=horizontal]:w-8" />
          <div class="flex items-center gap-2">
            <span
              class="flex h-7 w-7 items-center justify-center rounded-full text-sm"
              :class="step >= 2 ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground'"
            >2</span>
            <span class="text-sm" :class="step >= 2 ? 'font-medium' : 'text-muted-foreground'">{{ t('setup.steps.admin') }}</span>
          </div>
        </div>
      </CardHeader>

      <CardContent>
        <div v-if="!ready" class="flex justify-center py-8">
          <Spinner class="h-6 w-6 text-muted-foreground" />
        </div>

        <!-- 步骤 1：数据库 -->
        <div v-else-if="step === 1" class="grid gap-4">
          <div class="grid grid-cols-2 gap-3">
            <button
              type="button"
              class="flex flex-col items-start gap-1 rounded-lg border p-4 text-left transition-colors"
              :class="dbType === 'sqlite' ? 'border-primary ring-1 ring-primary' : 'hover:bg-muted/50'"
              @click="dbType = 'sqlite'"
            >
              <HardDrive class="h-5 w-5" />
              <span class="font-medium">SQLite</span>
              <span class="text-xs text-muted-foreground">{{ t('setup.sqliteHint') }}</span>
            </button>
            <button
              type="button"
              class="flex flex-col items-start gap-1 rounded-lg border p-4 text-left transition-colors"
              :class="dbType === 'mysql' ? 'border-primary ring-1 ring-primary' : 'hover:bg-muted/50'"
              @click="dbType = 'mysql'"
            >
              <Server class="h-5 w-5" />
              <span class="font-medium">MySQL</span>
              <span class="text-xs text-muted-foreground">{{ t('setup.mysqlHint') }}</span>
            </button>
          </div>

          <button
            type="button"
            class="flex items-start gap-3 rounded-lg border p-4 text-left transition-colors"
            :class="dbType === 'restore' ? 'border-primary ring-1 ring-primary' : 'hover:bg-muted/50'"
            @click="dbType = 'restore'"
          >
            <ArchiveRestore class="mt-0.5 h-5 w-5 shrink-0" />
            <div class="grid gap-0.5">
              <span class="font-medium">{{ t('setup.restore.optionTitle') }}</span>
              <span class="text-xs text-muted-foreground">{{ t('setup.restore.optionHint') }}</span>
            </div>
          </button>

          <!-- 从备份包恢复 -->
          <div v-if="dbType === 'restore'" class="grid gap-3 rounded-lg border p-4">
            <input
              ref="backupInput"
              type="file"
              accept=".zip,application/zip"
              class="hidden"
              @change="handleBackupSelected"
            />
            <Button type="button" variant="outline" :disabled="inspectingBackup || submitting" @click="backupInput?.click()">
              <Spinner v-if="inspectingBackup" class="mr-2 h-4 w-4" />
              <Upload v-else class="mr-2 h-4 w-4" />
              {{ backupFile ? t('setup.restore.reselect') : t('setup.restore.selectFile') }}
            </Button>
            <div v-if="backupFile && backupInfo" class="rounded-md bg-muted/50 px-3 py-2.5 text-xs text-muted-foreground space-y-1">
              <div class="font-medium text-foreground truncate">{{ backupFile.name }}</div>
              <div>
                <span v-if="backupInfo.app_version">{{ t('settings.backup.inspect.version', { version: backupInfo.app_version }) }} · </span>
                <span v-if="backupInfo.created_at">{{ formatDateTime(backupInfo.created_at) }} · </span>
                <span>{{ t('setup.restore.mediaCount', { count: backupInfo.media_file_count }) }}</span>
              </div>
              <div>{{ t('setup.restore.keepAccountHint') }}</div>
            </div>
          </div>

          <!-- MySQL 连接信息 -->
          <div v-if="dbType === 'mysql'" class="grid gap-3 rounded-lg border p-4">
            <div class="grid grid-cols-3 gap-3">
              <div class="col-span-2 grid gap-1.5">
                <Label>{{ t('setup.mysql.host') }}</Label>
                <Input v-model="mysql.host" placeholder="localhost" />
              </div>
              <div class="grid gap-1.5">
                <Label>{{ t('setup.mysql.port') }}</Label>
                <Input v-model.number="mysql.port" type="number" placeholder="3306" />
              </div>
            </div>
            <div class="grid gap-1.5">
              <Label>{{ t('setup.mysql.database') }}</Label>
              <Input v-model="mysql.database" placeholder="question_bank" />
            </div>
            <div class="grid grid-cols-2 gap-3">
              <div class="grid gap-1.5">
                <Label>{{ t('setup.mysql.user') }}</Label>
                <Input v-model="mysql.user" placeholder="question_bank" />
              </div>
              <div class="grid gap-1.5">
                <Label>{{ t('setup.mysql.password') }}</Label>
                <Input v-model="mysql.password" type="password" placeholder="******" />
              </div>
            </div>
            <Button type="button" variant="outline" :disabled="testing" @click="testConnection">
              <Spinner v-if="testing" class="mr-2 h-4 w-4" />
              <Check v-else-if="testPassed" class="mr-2 h-4 w-4 text-success" />
              <Database v-else class="mr-2 h-4 w-4" />
              {{ t('setup.mysql.test') }}
            </Button>
          </div>

          <Button
            v-if="dbType === 'restore'"
            shape="rect"
            type="button"
            class="w-full"
            :disabled="submitting || inspectingBackup || !backupFile"
            @click="restoreFromBackup"
          >
            <Spinner v-if="submitting" class="mr-2 h-4 w-4" />
            {{ t('setup.restore.submit') }}
          </Button>
          <Button v-else shape="rect" type="button" class="w-full" :disabled="submitting" @click="configureDatabase">
            <Spinner v-if="submitting" class="mr-2 h-4 w-4" />
            {{ dbType === 'sqlite' ? t('setup.startNow') : t('setup.next') }}
          </Button>
        </div>

        <!-- 步骤 2：管理员账号 -->
        <div v-else class="grid gap-4">
          <div class="grid gap-1.5">
            <Label>{{ t('setup.admin.username') }}</Label>
            <Input v-model="admin.username" placeholder="admin" />
          </div>
          <div class="grid gap-1.5">
            <Label>{{ t('setup.admin.password') }}</Label>
            <Input v-model="admin.password" type="password" :placeholder="t('setup.admin.passwordPlaceholder', { min: 6 })" />
          </div>
          <div class="grid gap-1.5">
            <Label>{{ t('setup.admin.confirm') }}</Label>
            <Input v-model="admin.confirm" type="password" :placeholder="t('setup.admin.confirmPlaceholder')" />
          </div>
          <Button shape="rect" type="button" class="w-full" :disabled="submitting" @click="createAdmin">
            <Spinner v-if="submitting" class="mr-2 h-4 w-4" />
            {{ t('setup.finish') }}
          </Button>
        </div>
      </CardContent>
    </Card>
  </div>
</template>
