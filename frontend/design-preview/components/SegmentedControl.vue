<script setup lang="ts" generic="T extends string">
import type { Component } from 'vue'

defineProps<{
  options: { value: T; label?: string; icon?: Component; ariaLabel?: string }[]
  size?: 'sm' | 'md'
}>()
const model = defineModel<T>({ required: true })
</script>

<template>
  <div role="radiogroup" class="hig-capsule inline-flex items-center bg-muted p-0.5">
    <button
      v-for="o in options"
      :key="o.value"
      type="button"
      role="radio"
      :aria-checked="model === o.value"
      :aria-label="o.ariaLabel || o.label"
      class="hig-capsule hig-capsule-inner flex items-center justify-center gap-1.5 font-medium transition-all hig-callout focus-visible:outline-2 focus-visible:outline-ring"
      :class="[
        size === 'sm' ? 'h-6 px-2' : 'h-7 px-3',
        model === o.value ? 'bg-background text-foreground shadow-sm dark:bg-accent' : 'text-muted-foreground hover:text-foreground',
      ]"
      @click="model = o.value"
    >
      <component :is="o.icon" v-if="o.icon" class="size-4" />
      <span v-if="o.label">{{ o.label }}</span>
    </button>
  </div>
</template>
