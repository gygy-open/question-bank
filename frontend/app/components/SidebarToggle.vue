<script setup lang="ts">
import { PanelLeftClose, PanelLeftOpen } from '@lucide/vue'
import { useSidebar } from '@/components/ui/sidebar'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { isMacPlatform } from '@/lib/platform'

// Pinned to the window's top-left so its position never moves when the sidebar
// expands, collapses to the icon rail or becomes a sheet.
const { state, isMobile, openMobile, toggleSidebar } = useSidebar()
const { t } = useI18n()

const expanded = computed(() => (isMobile.value ? openMobile.value : state.value === 'expanded'))
const label = computed(() => (expanded.value ? t('toolbar.hideSidebar') : t('toolbar.showSidebar')))
const shortcut = computed(() => (isMacPlatform() ? '⌃⌘S' : ''))
</script>

<template>
  <Tooltip>
    <TooltipTrigger as-child>
      <button
        type="button"
        data-slot="sidebar-toggle"
        class="fixed top-3 left-2.5 z-40 flex size-7 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-black/5 hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring focus-visible:outline-none dark:hover:bg-white/8"
        :aria-label="label"
        :aria-expanded="expanded"
        @click="toggleSidebar"
      >
        <component :is="expanded ? PanelLeftClose : PanelLeftOpen" class="size-4" />
      </button>
    </TooltipTrigger>
    <TooltipContent side="bottom">
      {{ label }}<span v-if="shortcut" class="ml-1.5 opacity-70">{{ shortcut }}</span>
    </TooltipContent>
  </Tooltip>
</template>
