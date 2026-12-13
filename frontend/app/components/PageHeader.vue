<script setup lang="ts">
import { ChevronRight, Search } from '@lucide/vue'
import AiPanelToggle from '~/components/chat/AiPanelToggle.vue'
import { Kbd } from '@/components/ui/kbd'
import { useSidebar } from '@/components/ui/sidebar'
import { modKey } from '@/lib/platform'
import { PAGE_TOOLBAR_KEY, TOOLBAR_TARGET_ID } from '@/composables/useRightPane'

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
  /** Rename in place (like a document title in the macOS title bar): click → field, ↩ / blur saves, Esc cancels. */
  titleEditable?: boolean
}>()
const emit = defineEmits<{ rename: [title: string] }>()

const { t } = useI18n()
const { isMobile } = useSidebar()
const paletteOpen = useState('command-palette-open', () => false)
const searchShortcut = computed(() => modKey('K'))

// In the default layout the toolbar is rendered into the layout's toolbar row so it also spans the inspector.
// Pages are kept alive: only the active page may own that row.
const inLayoutRow = inject(PAGE_TOOLBAR_KEY, false)
const owner = useState<number | null>('page-toolbar-owner', () => null)
const uid = getCurrentInstance()!.uid
const activate = () => { owner.value = uid }
const deactivate = () => { if (owner.value === uid) owner.value = null }
onMounted(activate)
onActivated(activate)
onDeactivated(deactivate)
onBeforeUnmount(deactivate)
const shown = computed(() => !inLayoutRow || owner.value === uid)

const renaming = ref(false)
const draft = ref('')
const renameInput = ref<HTMLInputElement | null>(null)
function startRename() {
  draft.value = props.title
  renaming.value = true
  nextTick(() => renameInput.value?.select())
}
function commitRename() {
  if (!renaming.value) return
  renaming.value = false
  const next = draft.value.trim()
  // An empty name keeps the old one.
  if (next && next !== props.title) emit('rename', next)
}
</script>

<template>
  <Teleport defer :to="`#${TOOLBAR_TARGET_ID}`" :disabled="!inLayoutRow">
  <header
    v-if="shown"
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
          <h1 class="min-w-0 truncate text-headline" aria-current="page"><input
                v-if="titleEditable && renaming"
                ref="renameInput"
                v-model="draft"
                class="w-64 max-w-full rounded-md bg-muted px-1.5 py-0.5 text-headline outline-none ring-2 ring-ring/40"
                :aria-label="t('toolbar.rename')"
                maxlength="200"
                @keydown.enter.prevent="commitRename"
                @keydown.escape.prevent="renaming = false"
                @blur="commitRename"
              ><button
                v-else-if="titleEditable"
                type="button"
                class="max-w-full truncate rounded-md px-1.5 py-0.5 text-left transition-colors hover:bg-muted"
                :title="t('toolbar.rename')"
                @click="startRename"
              >{{ props.title }}</button><template v-else>{{ props.title }}</template></h1>
        </nav>
        <h1 v-else class="truncate text-headline"><input
                v-if="titleEditable && renaming"
                ref="renameInput"
                v-model="draft"
                class="w-64 max-w-full rounded-md bg-muted px-1.5 py-0.5 text-headline outline-none ring-2 ring-ring/40"
                :aria-label="t('toolbar.rename')"
                maxlength="200"
                @keydown.enter.prevent="commitRename"
                @keydown.escape.prevent="renaming = false"
                @blur="commitRename"
              ><button
                v-else-if="titleEditable"
                type="button"
                class="max-w-full truncate rounded-md px-1.5 py-0.5 text-left transition-colors hover:bg-muted"
                :title="t('toolbar.rename')"
                @click="startRename"
              >{{ props.title }}</button><template v-else>{{ props.title }}</template></h1>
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
      <AiPanelToggle />
    </div>
  </header>
  </Teleport>
</template>
