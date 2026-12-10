<script setup lang="ts">
// One row: label and description on the left, the control on the right.
defineProps<{ label: string; description?: string; for?: string }>()
</script>

<template>
  <div class="flex min-h-11 items-center gap-3 px-3.5 py-2.5">
    <div class="min-w-0 flex-1">
      <label v-if="$props.for" :for="$props.for" class="block text-body">{{ label }}</label>
      <div v-else class="text-body">{{ label }}</div>
      <p v-if="description || $slots.description" class="text-footnote text-muted-foreground">
        <slot name="description">{{ description }}</slot>
      </p>
    </div>
    <div v-if="$slots.default" class="flex shrink-0 items-center gap-2">
      <slot />
    </div>
  </div>
</template>
