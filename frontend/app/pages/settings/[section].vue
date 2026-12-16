<script setup lang="ts">
import type { Component } from 'vue'
import PageHeader from '~/components/PageHeader.vue'
import AiDataNotice from '~/components/AiDataNotice.vue'
import AccountSection from '~/components/settings/sections/AccountSection.vue'
import AppearanceSection from '~/components/settings/sections/AppearanceSection.vue'
import GeneralSection from '~/components/settings/sections/GeneralSection.vue'
import RegistrationSection from '~/components/settings/sections/RegistrationSection.vue'
import LanShareSection from '~/components/settings/sections/LanShareSection.vue'

definePageMeta({ layout: 'settings' })

const SECTION_COMPONENTS: Record<string, Component> = {
  'account': AccountSection,
  'appearance': AppearanceSection,
  'my-ai': defineAsyncComponent(() => import('~/components/MyAiSettings.vue')),
  'mcp': defineAsyncComponent(() => import('~/components/mcp/McpSettings.vue')),
  'subjects': defineAsyncComponent(() => import('~/components/settings/sections/SubjectsSection.vue')),
  'prompts': defineAsyncComponent(() => import('~/components/AiPromptsConfig.vue')),
  'teams': defineAsyncComponent(() => import('~/components/settings/sections/TeamsSection.vue')),
  'general': GeneralSection,
  'global-ai': defineAsyncComponent(() => import('~/components/AiSettings.vue')),
  'registration': RegistrationSection,
  'users': defineAsyncComponent(() => import('~/components/manager/UserManager.vue')),
  'activity-logs': defineAsyncComponent(() => import('~/components/settings/sections/ActivityLogsSection.vue')),
  'backup': defineAsyncComponent(() => import('~/components/settings/sections/BackupSection.vue')),
  'lan-share': LanShareSection,
  'about': defineAsyncComponent(() => import('~/components/settings/sections/AboutSection.vue')),
}

const { t } = useI18n()
const route = useRoute()
const { sections } = useSettingsSections()

const sectionKey = computed(() => String(route.params.section ?? ''))
const section = computed(() => sections.value.find((s) => s.key === sectionKey.value) ?? null)

// Unknown or not-permitted sections fall back to the first visible one.
watch(section, (current) => {
  if (!current && route.path.startsWith('/settings/')) {
    navigateTo(`/settings/${sections.value[0]?.key ?? 'account'}`, { replace: true })
  }
}, { immediate: true })
</script>

<template>
  <template v-if="section">
    <PageHeader :title="t(section.labelKey)" :description="t(section.descriptionKey)">
      <template v-if="section.group === 'subject'" #actions>
        <SubjectSelector variant="inline" />
      </template>
    </PageHeader>
    <div class="flex flex-1 flex-col px-6 py-6">
      <div class="mx-auto w-full" :class="section.wide ? 'max-w-5xl' : 'max-w-[560px]'">
        <AiDataNotice v-if="section.key === 'global-ai' || section.key === 'my-ai'" class="mb-4" :message="t('aiData.providers')" />
        <component :is="SECTION_COMPONENTS[section.key]" />
      </div>
    </div>
  </template>
</template>
