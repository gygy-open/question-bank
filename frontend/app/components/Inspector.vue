<script setup lang="ts">
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { INSPECTOR_TARGET_ID } from '@/composables/useRightPane'

// Page-owned inspector: a column beside the page content, below the page toolbar (rendered into the layout);
// a sheet on compact widths. `title` names the sheet and the column's accessible label.
defineProps<{ title?: string }>()

const { t } = useI18n()
const pane = useRightPane()

// Pages are kept alive: only the active page may own the column, so unmount the teleport while deactivated.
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
</script>

<template>
  <template v-if="active">
    <Sheet v-if="pane.compact.value" v-model:open="pane.inspectorSheetOpen.value">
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
      <!-- No heading row: the column sits under the page toolbar; its segments say what it shows. -->
      <slot />
    </Teleport>
  </template>
</template>
