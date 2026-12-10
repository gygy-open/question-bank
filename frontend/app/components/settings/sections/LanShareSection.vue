<script setup lang="ts">
import LanShareInfo from '~/components/LanShareInfo.vue'
import SettingsGroup from '~/components/settings/SettingsGroup.vue'
import SettingsRow from '~/components/settings/SettingsRow.vue'

const { t } = useI18n()
const { info, sharing, refresh } = useLanShare()
onMounted(refresh)
</script>

<template>
  <div class="space-y-6">
    <SettingsGroup :footer="t('settings.lanShare.toggleHint')">
      <SettingsRow :label="t('settings.lanShare.status')">
        <span class="flex items-center gap-2 text-callout" :class="sharing ? 'text-success' : 'text-muted-foreground'">
          <span class="size-2 rounded-full" :class="sharing ? 'bg-success' : 'bg-muted-foreground/40'" aria-hidden="true" />
          {{ sharing ? t('settings.lanShare.on') : t('settings.lanShare.off') }}
        </span>
      </SettingsRow>
    </SettingsGroup>
    <SettingsGroup v-if="sharing && info" :title="t('settings.lanShare.addresses')">
      <div class="p-3.5"><LanShareInfo :info="info" /></div>
    </SettingsGroup>
  </div>
</template>
