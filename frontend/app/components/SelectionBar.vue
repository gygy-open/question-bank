<script setup lang="ts">
import { X } from '@lucide/vue'
import { Button } from '@/components/ui/button'

// Floating batch-action capsule; place it last in the scrolling content so it sticks to the bottom
// of the content column instead of pushing the list down.
defineProps<{ count: number }>()
const emit = defineEmits<{ clear: [] }>()
const { t } = useI18n()
</script>

<template>
  <Transition
    enter-active-class="transition duration-250 ease-out"
    enter-from-class="translate-y-3 opacity-0"
    leave-active-class="transition duration-200 ease-out"
    leave-to-class="translate-y-3 opacity-0"
  >
    <div
      v-if="count > 0"
      role="toolbar"
      :aria-label="t('selectionBar.label')"
      class="material sticky bottom-6 z-20 mx-auto flex w-fit max-w-full flex-wrap items-center gap-1.5 rounded-full border border-border/60 py-1.5 pr-1.5 pl-4 shadow-float"
    >
      <span class="mr-1.5 text-callout font-medium tabular-nums">{{ t('selectionBar.selected', { count }) }}</span>
      <slot />
      <Button variant="ghost" size="icon-sm" :aria-label="t('selectionBar.clear')" :title="t('selectionBar.clear')" @click="emit('clear')">
        <X />
      </Button>
    </div>
  </Transition>
</template>
