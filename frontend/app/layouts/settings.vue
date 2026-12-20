<script setup lang="ts">
import { useWindowSize } from '@vueuse/core'
import { SidebarInset, SidebarProvider } from '~/components/ui/sidebar'
import SettingsSidebar from '~/components/settings/SettingsSidebar.vue'
import SidebarToggle from '~/components/SidebarToggle.vue'
import CommandPalette from '~/components/CommandPalette.vue'
import ChatSidePanel from '~/components/chat/ChatSidePanel.vue'
import DesktopUpdateOverlay from '~/components/DesktopUpdateOverlay.vue'

// Settings center: same shell as the app, with the settings categories in place of the main sidebar.
const { width } = useWindowSize()
const rightPane = useRightPane()
const autoCollapseSidebar = computed(() => width.value < 1280 || (width.value < 1440 && rightPane.isOpen.value))
useGlobalShortcuts()
</script>

<template>
  <SidebarProvider :auto-collapse="autoCollapseSidebar">
    <SidebarToggle />
    <CommandPalette />
    <DesktopUpdateOverlay />
    <SettingsSidebar />
    <SidebarInset class="min-w-0">
      <slot />
    </SidebarInset>
    <ChatSidePanel />
  </SidebarProvider>
</template>
