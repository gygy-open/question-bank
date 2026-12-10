<script setup lang="ts">
import { useColorMode } from '@vueuse/core'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import SettingsGroup from '~/components/settings/SettingsGroup.vue'
import SettingsRow from '~/components/settings/SettingsRow.vue'
import { Switch } from '@/components/ui/switch'

const { t, locale, locales, setLocale } = useI18n()
const { store: colorMode } = useColorMode()
const { preference: reduceEffects } = useReduceEffects()

const language = computed({
  get: () => locale.value,
  set: (code: string) => { setLocale(code as typeof locale.value) },
})
</script>

<template>
  <div class="space-y-6">
    <SettingsGroup :footer="t('settings.appearance.themeHint')">
      <SettingsRow :label="t('settings.appearance.theme')">
        <Tabs v-model="colorMode">
          <TabsList>
            <TabsTrigger value="light">{{ t('settings.appearance.light') }}</TabsTrigger>
            <TabsTrigger value="dark">{{ t('settings.appearance.dark') }}</TabsTrigger>
            <TabsTrigger value="auto">{{ t('settings.appearance.system') }}</TabsTrigger>
          </TabsList>
        </Tabs>
      </SettingsRow>
    </SettingsGroup>
    <SettingsGroup :footer="t('settings.appearance.reduceEffectsHint')">
      <SettingsRow :label="t('settings.appearance.reduceEffects')">
        <Switch v-model="reduceEffects" :aria-label="t('settings.appearance.reduceEffects')" />
      </SettingsRow>
    </SettingsGroup>
    <SettingsGroup>
      <SettingsRow :label="t('language.label')">
        <Select v-model="language">
          <SelectTrigger size="sm" class="w-40" :aria-label="t('language.label')"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem v-for="l in locales" :key="l.code" :value="l.code">{{ l.name }}</SelectItem>
          </SelectContent>
        </Select>
      </SettingsRow>
    </SettingsGroup>
  </div>
</template>
