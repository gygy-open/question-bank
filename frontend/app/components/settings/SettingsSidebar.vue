<script setup lang="ts">
import { ArrowLeft, Search } from '@lucide/vue'
import {
  Sidebar, SidebarContent, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader,
  SidebarMenu, SidebarMenuButton, SidebarMenuItem, SidebarRail,
} from '@/components/ui/sidebar'
import { SETTINGS_GROUPS } from '@/lib/settingsSections'

const { t } = useI18n()
const route = useRoute()
const { sections, returnTo } = useSettingsSections()
const query = ref('')

const groups = computed(() => {
  const q = query.value.trim().toLowerCase()
  return SETTINGS_GROUPS
    .map((g) => ({
      ...g,
      items: sections.value.filter((s) => s.group === g.key && (!q || t(s.labelKey).toLowerCase().includes(q))),
    }))
    .filter((g) => g.items.length)
})
</script>

<template>
  <Sidebar collapsible="icon">
    <SidebarHeader class="gap-2 p-0 px-2 pb-2">
      <div class="flex h-13 items-center gap-1.5 pl-9 group-data-[collapsible=icon]:pl-0">
        <NuxtLink
          :to="returnTo"
          class="flex size-7 shrink-0 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-black/5 hover:text-foreground dark:hover:bg-white/8 group-data-[collapsible=icon]:mx-auto"
          :aria-label="t('settings.back')"
          :title="t('settings.back')"
        >
          <ArrowLeft class="size-4" />
        </NuxtLink>
        <span class="truncate text-headline group-data-[collapsible=icon]:hidden">{{ t('toolbar.settings') }}</span>
      </div>
      <div class="relative group-data-[collapsible=icon]:hidden">
        <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
        <input
          v-model="query"
          type="search"
          data-page-search
          class="h-8 w-full rounded-full bg-black/5 pr-3 pl-8 text-callout outline-none placeholder:text-muted-foreground focus-visible:ring-3 focus-visible:ring-ring dark:bg-white/8"
          :placeholder="t('settings.search')"
          :aria-label="t('settings.search')"
        >
      </div>
    </SidebarHeader>
    <SidebarContent class="qb-scroll gap-5 pb-3">
      <SidebarGroup v-for="group in groups" :key="group.key" class="py-0">
        <SidebarGroupLabel>{{ t(group.labelKey) }}</SidebarGroupLabel>
        <SidebarGroupContent>
          <SidebarMenu>
            <SidebarMenuItem v-for="item in group.items" :key="item.key">
              <SidebarMenuButton as-child :is-active="route.params.section === item.key" :tooltip="t(item.labelKey)">
                <NuxtLink :to="`/settings/${item.key}`">
                  <span class="flex size-[22px] shrink-0 items-center justify-center rounded-md text-white" :style="{ background: item.tile }">
                    <component :is="item.icon" class="size-[13px]" :stroke-width="2.2" />
                  </span>
                  <span>{{ t(item.labelKey) }}</span>
                </NuxtLink>
              </SidebarMenuButton>
            </SidebarMenuItem>
          </SidebarMenu>
        </SidebarGroupContent>
      </SidebarGroup>
      <p v-if="!groups.length" class="px-4 text-footnote text-muted-foreground">{{ t('settings.searchEmpty') }}</p>
    </SidebarContent>
    <SidebarRail />
  </Sidebar>
</template>
