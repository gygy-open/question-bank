<script setup lang="ts">
// Difficulty 1–5 as rising signal bars; the top level uses the warning color.
const props = withDefaults(defineProps<{ level: number; max?: number }>(), { max: 5 })
const { t } = useI18n()
</script>

<template>
  <span
    class="inline-flex items-end gap-[2px]"
    role="img"
    :aria-label="t('questionItem.difficultyValue', { level: props.level })"
    :title="t('questionItem.difficultyValue', { level: props.level })"
  >
    <span
      v-for="i in props.max"
      :key="i"
      class="w-[3px] rounded-[1px]"
      :class="i <= props.level ? (props.level >= props.max ? 'bg-warning' : 'bg-foreground/75') : 'bg-foreground/15'"
      :style="{ height: `${4 + i * 2}px` }"
    />
  </span>
</template>
