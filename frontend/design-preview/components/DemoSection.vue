<script setup lang="ts">
defineProps<{ title: string; description?: string; principle?: string }>()
</script>

<template>
  <section class="mt-14 first:mt-0">
    <div class="mb-5 flex items-baseline gap-3">
      <h2 class="hig-title">{{ title }}</h2>
      <span v-if="principle" class="rounded-full bg-(--tint-soft) px-2 py-0.5 hig-caption font-medium text-(--tint)">{{ principle }}</span>
    </div>
    <p v-if="description" class="-mt-3 mb-5 max-w-2xl hig-callout text-muted-foreground">{{ description }}</p>
    <slot />
  </section>
</template>
