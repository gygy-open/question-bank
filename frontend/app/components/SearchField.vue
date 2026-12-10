<script setup lang="ts">
import { Search } from '@lucide/vue'
import { Input } from '@/components/ui/input'

// Capsule search field used in collection toolbars.
defineProps<{ placeholder?: string; label: string }>()
const model = defineModel<string>({ default: '' })
</script>

<template>
  <div class="relative w-full sm:w-64">
    <Search class="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
    <Input
      v-model="model"
      data-page-search
      type="search"
      class="h-8 rounded-full border-transparent bg-muted pl-9 text-callout shadow-none"
      :placeholder="placeholder"
      :aria-label="label"
    />
  </div>
</template>
