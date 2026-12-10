<script setup lang="ts">
import { X } from '@lucide/vue'

export interface FilterChip {
  key: string
  label: string
}

// Active filters as removable chips; leading slot holds always-visible filter controls.
defineProps<{ chips: FilterChip[] }>()
const emit = defineEmits<{ remove: [key: string]; clear: [] }>()
const { t } = useI18n()
</script>

<template>
  <div v-if="chips.length || $slots.default" class="flex flex-wrap items-center gap-2">
    <slot />
    <TransitionGroup
      enter-active-class="transition duration-200 ease-out"
      enter-from-class="scale-95 opacity-0"
      leave-active-class="transition duration-150 ease-out"
      leave-to-class="scale-95 opacity-0"
    >
      <span
        v-for="chip in chips"
        :key="chip.key"
        class="inline-flex h-7 items-center gap-1 rounded-full bg-tint-soft pr-1 pl-3 text-callout text-tint-soft-foreground"
      >
        {{ chip.label }}
        <button
          type="button"
          class="flex size-5 items-center justify-center rounded-full transition-colors hover:bg-tint/15 focus-visible:ring-3 focus-visible:ring-ring focus-visible:outline-none"
          :aria-label="t('filterBar.remove', { label: chip.label })"
          @click="emit('remove', chip.key)"
        >
          <X class="size-3" />
        </button>
      </span>
    </TransitionGroup>
    <button
      v-if="chips.length > 1"
      type="button"
      class="text-callout text-muted-foreground transition-colors hover:text-foreground"
      @click="emit('clear')"
    >
      {{ t('filterBar.clearAll') }}
    </button>
  </div>
</template>
