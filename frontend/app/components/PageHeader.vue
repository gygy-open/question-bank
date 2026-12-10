<script setup lang="ts">
import { ChevronRight, PanelRight, Search } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import AiPanelToggle from '~/components/chat/AiPanelToggle.vue'
import { Kbd } from '@/components/ui/kbd'
import { useSidebar } from '@/components/ui/sidebar'
import { altModKey, modKey } from '@/lib/platform'

export interface ToolbarCrumb {
  label: string
  to?: string
}

// Unified toolbar: location on the left (breadcrumb + title), page actions on the right.
const props = defineProps<{
  title: string
  description?: string
  /** Ancestors of the current page, outermost first; the title is always the last crumb. */
  breadcrumbs?: ToolbarCrumb[]
}>()

const { t } = useI18n()
const { isMobile } = useSidebar()
const paletteOpen = useState('command-palette-open', () => false)
const searchShortcut = computed(() => modKey('K'))
const inspectorShortcut = computed(() => altModKey('I'))
const pane = useRightPane()
</script>

<template>
  <header
    data-slot="toolbar"
    class="material sticky top-0 z-20 flex h-13 shrink-0 items-center gap-3 border-b border-border/60 pr-3"
    :class="isMobile ? 'pl-12' : 'pl-4'"
  >
    <div class="flex min-w-0 flex-1 items-center gap-3">
      <div class="min-w-0">
        <nav v-if="props.breadcrumbs?.length" :aria-label="t('toolbar.breadcrumb')" class="flex min-w-0 items-center gap-1 text-headline">
          <template v-for="crumb in props.breadcrumbs" :key="`${crumb.label}-${crumb.to}`">
            <NuxtLink
              v-if="crumb.to"
              :to="crumb.to"
              class="shrink-0 truncate font-normal text-muted-foreground transition-colors hover:text-foreground"
            >{{ crumb.label }}</NuxtLink>
            <span v-else class="shrink-0 truncate font-normal text-muted-foreground">{{ crumb.label }}</span>
            <ChevronRight class="size-4 shrink-0 text-muted-foreground/60" aria-hidden="true" />
          </template>
          <h1 class="truncate text-headline" aria-current="page">{{ props.title }}</h1>
        </nav>
        <h1 v-else class="truncate text-headline">{{ props.title }}</h1>
        <p v-if="props.description" class="truncate text-footnote text-muted-foreground">{{ props.description }}</p>
      </div>
      <slot name="leading" />
    </div>

    <div class="flex shrink-0 items-center gap-1.5">
      <button
        type="button"
        class="hidden h-8 items-center gap-2 rounded-full bg-muted px-3 text-callout text-muted-foreground transition-colors hover:bg-accent hover:text-foreground md:flex"
        :aria-label="t('toolbar.search')"
        @click="paletteOpen = true"
      >
        <Search class="size-4" />
        <span class="hidden xl:inline">{{ t('toolbar.search') }}</span>
        <Kbd class="hidden lg:inline-flex">{{ searchShortcut }}</Kbd>
      </button>
      <slot name="actions" />
      <Button
        v-if="pane.hasInspector.value"
        variant="ghost"
        size="icon-sm"
        :class="pane.mode.value === 'inspector' ? 'bg-accent' : ''"
        :aria-pressed="pane.mode.value === 'inspector'"
        :aria-label="t('rightPane.toggleInspector')"
        :title="`${t('rightPane.toggleInspector')} (${inspectorShortcut})`"
        @click="pane.toggleInspector()"
      >
        <PanelRight />
      </Button>
      <AiPanelToggle />
    </div>
  </header>
</template>
