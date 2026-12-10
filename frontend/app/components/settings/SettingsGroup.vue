<script setup lang="ts">
// Inset grouped list: title above the card, footnote below; unrelated settings get their own group.
defineProps<{ title?: string; footer?: string }>()
</script>

<template>
  <section class="space-y-1.5">
    <div v-if="title || $slots.action" class="flex items-end justify-between gap-2 px-3.5">
      <h3 v-if="title" class="text-footnote font-medium text-muted-foreground">{{ title }}</h3>
      <slot name="action" />
    </div>
    <div class="divide-y divide-border-muted overflow-hidden rounded-xl border bg-card">
      <slot />
    </div>
    <p v-if="footer || $slots.footer" class="px-3.5 text-footnote text-muted-foreground">
      <slot name="footer">{{ footer }}</slot>
    </p>
  </section>
</template>
