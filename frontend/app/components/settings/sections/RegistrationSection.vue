<script setup lang="ts">
import { toast } from 'vue-sonner'
import { Switch } from '@/components/ui/switch'
import SettingsGroup from '~/components/settings/SettingsGroup.vue'
import SettingsRow from '~/components/settings/SettingsRow.vue'

const REGISTRATION_ENABLED_KEY = 'USER_REGISTRATION_ENABLED'
const REGISTRATION_APPROVAL_KEY = 'USER_REGISTRATION_REQUIRES_APPROVAL'

const { t } = useI18n()
const { $api } = useNuxtApp()
const enabled = ref(false)
const requiresApproval = ref(false)
const saving = ref(false)

const load = async () => {
  try {
    const data = await $api<{ key: string; value: string }[]>('/settings')
    enabled.value = data.find((s) => s.key === REGISTRATION_ENABLED_KEY)?.value === 'true'
    requiresApproval.value = data.find((s) => s.key === REGISTRATION_APPROVAL_KEY)?.value === 'true'
  } catch (error) {
    toast.error(t('settings.toast.fetchFailed'), { description: (error as Error).message })
  }
}

const save = async (key: string, value: boolean) => {
  saving.value = true
  try {
    await $api(`/settings/${key}`, { method: 'PUT', body: { value: value ? 'true' : 'false' } })
    toast.success(t('settings.toast.saveSuccess'))
  } catch (error) {
    toast.error(t('common.saveFailed'), { description: (error as Error).message })
    await load()
  } finally {
    saving.value = false
  }
}

const onToggleEnabled = (value: boolean) => {
  enabled.value = value
  save(REGISTRATION_ENABLED_KEY, value)
}
const onToggleApproval = (value: boolean) => {
  requiresApproval.value = value
  save(REGISTRATION_APPROVAL_KEY, value)
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <SettingsGroup>
      <SettingsRow :label="t('settings.registration.enabledLabel')" :description="t('settings.registration.enabledHint')">
        <Switch :model-value="enabled" :disabled="saving" :aria-label="t('settings.registration.enabledLabel')" @update:model-value="onToggleEnabled" />
      </SettingsRow>
    </SettingsGroup>
    <SettingsGroup>
      <SettingsRow :label="t('settings.registration.approvalLabel')" :description="t('settings.registration.approvalHint')">
        <Switch :model-value="requiresApproval" :disabled="saving || !enabled" :aria-label="t('settings.registration.approvalLabel')" @update:model-value="onToggleApproval" />
      </SettingsRow>
    </SettingsGroup>
  </div>
</template>
