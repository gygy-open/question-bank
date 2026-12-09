<script setup lang="ts">
// 难度 1–5 用信号格表示；格子高度递增，填充数 = 等级。
const props = defineProps<{ level: number; max?: number }>()
const total = props.max ?? 5
</script>

<template>
  <span class="inline-flex items-end gap-[2px]" role="img" :aria-label="`难度 ${level} / ${total}`">
    <span
      v-for="i in total"
      :key="i"
      class="w-[3px] rounded-[1px]"
      :class="i <= level ? (level >= total ? 'bg-(--warning)' : 'bg-foreground/75') : 'bg-foreground/15'"
      :style="{ height: `${4 + i * 2}px` }"
    />
  </span>
</template>
