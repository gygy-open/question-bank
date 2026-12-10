<script setup lang="ts">
import { Settings } from '@lucide/vue'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import SettingsGroup from '~/components/settings/SettingsGroup.vue'

interface SystemSetting {
  key: string
  value: string
  description: string
}

// Keys with a dedicated section (AI models, prompts, registration, MCP) are hidden here.
const DEDICATED_KEYS = ['AI_TEXT_MODEL_ID', 'AI_VISION_MODEL_ID', 'AI_EMBEDDING_MODEL_ID', 'USER_REGISTRATION_ENABLED', 'USER_REGISTRATION_REQUIRES_APPROVAL']
const isDedicated = (key: string) => DEDICATED_KEYS.includes(key) || key.endsWith('_PROMPT') || key.startsWith('mcp.')

const { t, te } = useI18n()
const { $api } = useNuxtApp()
const settings = ref<SystemSetting[]>([])
const loading = ref(false)
const savingKey = ref<string | null>(null)

const labelOf = (s: SystemSetting) => (te(`settings.keys.${s.key}`) ? t(`settings.keys.${s.key}`) : s.description || s.key)
const isSecret = (key: string) => /KEY|SECRET|TOKEN|PASSWORD/i.test(key)

const load = async () => {
  loading.value = true
  try {
    const data = await $api<SystemSetting[]>('/settings')
    settings.value = data.filter((s) => !isDedicated(s.key)).map((s) => ({ ...s, value: s.value ?? '' }))
  } catch (error) {
    toast.error(t('settings.toast.fetchFailed'), { description: (error as Error).message })
  } finally {
    loading.value = false
  }
}

const save = async (setting: SystemSetting) => {
  savingKey.value = setting.key
  try {
    await $api(`/settings/${setting.key}`, { method: 'PUT', body: { value: setting.value, description: setting.description } })
    toast.success(t('settings.toast.saveSuccess'), { description: t('settings.toast.settingUpdated', { key: labelOf(setting) }) })
  } catch (error) {
    toast.error(t('common.saveFailed'), { description: (error as Error).message })
  } finally {
    savingKey.value = null
  }
}

onMounted(load)
</script>

<template>
  <div v-if="loading" class="flex justify-center py-8"><Spinner class="size-6 text-muted-foreground" /></div>
  <div v-else-if="settings.length" class="space-y-6">
    <SettingsGroup v-for="setting in settings" :key="setting.key" :title="labelOf(setting)">
      <div class="space-y-3 p-3.5">
        <Textarea
          v-if="setting.value.length > 100"
          v-model="setting.value"
          :aria-label="labelOf(setting)"
          :placeholder="t('settings.general.valuePlaceholder')"
          class="min-h-40 font-mono text-callout"
        />
        <Input
          v-else
          v-model="setting.value"
          :aria-label="labelOf(setting)"
          :type="isSecret(setting.key) ? 'password' : 'text'"
          :placeholder="t('settings.general.valuePlaceholder')"
        />
        <div class="flex items-center justify-between gap-3">
          <code class="truncate font-id text-footnote text-muted-foreground" :title="setting.key">{{ setting.key }}</code>
          <Button size="sm" :disabled="savingKey === setting.key" @click="save(setting)">
            <Spinner v-if="savingKey === setting.key" class="mr-1.5 size-4" />{{ t('settings.general.save') }}
          </Button>
        </div>
      </div>
      <template v-if="setting.description && labelOf(setting) !== setting.description" #footer>{{ setting.description }}</template>
    </SettingsGroup>
  </div>
  <div v-else class="flex flex-col items-center justify-center rounded-xl border border-dashed p-12 text-center">
    <Settings class="mb-4 size-8 text-muted-foreground/50" />
    <h3 class="text-headline">{{ t('settings.general.emptyTitle') }}</h3>
    <p class="mt-1 text-callout text-muted-foreground">{{ t('settings.general.emptyDescription') }}</p>
  </div>
</template>
