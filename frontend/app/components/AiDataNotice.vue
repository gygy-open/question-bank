<script setup lang="ts">
import { ShieldCheck } from '@lucide/vue'

// Tells the user, before anything is sent, which AI service will receive their content.
defineProps<{
  /** Already-translated sentence describing what is sent and where. */
  message: string
  /** Show the "change" link to the relevant AI settings section. */
  changeLink?: boolean
}>()
const { t } = useI18n()
const { aiSettingsPath } = useSettingsSections()
</script>

<template>
  <p class="flex items-start gap-1.5 text-footnote text-muted-foreground">
    <ShieldCheck class="mt-px size-3.5 shrink-0 text-tint" aria-hidden="true" />
    <span>
      {{ message }}
      <NuxtLink v-if="changeLink" :to="aiSettingsPath" class="text-tint hover:underline">{{ t('aiData.change') }}</NuxtLink>
    </span>
  </p>
</template>
