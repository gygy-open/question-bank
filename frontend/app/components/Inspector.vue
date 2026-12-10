<script setup lang="ts">
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { useSidebar } from '@/components/ui/sidebar'
import { INSPECTOR_TARGET_ID } from '@/composables/useRightPane'

// Page-provided inspector content, rendered in the shared right pane (a sheet on compact widths).
defineProps<{ title?: string }>()

const { t } = useI18n()
const pane = useRightPane()
const { isMobile } = useSidebar()

// Pages are kept alive: only the active page may own the pane, so unmount the teleport while deactivated.
const active = ref(false)
const activate = () => {
  if (active.value) return
  active.value = true
  pane.registerInspector()
}
const deactivate = () => {
  if (!active.value) return
  active.value = false
  pane.unregisterInspector()
}
onMounted(activate)
onActivated(activate)
onDeactivated(deactivate)
onBeforeUnmount(deactivate)

const sheetOpen = computed({
  get: () => pane.mode.value === 'inspector',
  set: (v: boolean) => (v ? pane.openInspector() : pane.close()),
})
</script>

<template>
  <template v-if="active">
    <Sheet v-if="isMobile" v-model:open="sheetOpen">
      <SheetContent side="right" class="w-full gap-0 p-0 sm:max-w-sm">
        <SheetTitle class="flex h-13 shrink-0 items-center border-b border-border/60 px-4 text-headline">
          {{ title || t('rightPane.inspector') }}
        </SheetTitle>
        <div class="min-h-0 flex-1 overflow-y-auto">
          <slot />
        </div>
      </SheetContent>
    </Sheet>
    <Teleport v-else defer :to="`#${INSPECTOR_TARGET_ID}`">
      <slot />
    </Teleport>
  </template>
</template>
