<script setup lang="ts">
// 状态用“图形 + 颜色”双重编码：色觉障碍用户仅凭形状也能区分。
export type StatusKind = 'todo' | 'progress' | 'done' | 'attention' | 'failed'

const props = withDefaults(defineProps<{ kind: StatusKind; size?: number; label?: string }>(), { size: 16 })

const color: Record<StatusKind, string> = {
  todo: 'text-muted-foreground',
  progress: 'text-(--info)',
  done: 'text-(--success)',
  attention: 'text-(--warning)',
  failed: 'text-destructive',
}
</script>

<template>
  <svg
    :width="props.size"
    :height="props.size"
    viewBox="0 0 16 16"
    fill="none"
    :class="color[kind]"
    :role="label ? 'img' : undefined"
    :aria-label="label"
    :aria-hidden="label ? undefined : 'true'"
    class="shrink-0"
  >
    <!-- 待处理：空心圆 -->
    <circle v-if="kind === 'todo'" cx="8" cy="8" r="6" stroke="currentColor" stroke-width="1.5" stroke-dasharray="2.4 2" />
    <!-- 进行中：半填充圆 -->
    <template v-else-if="kind === 'progress'">
      <circle cx="8" cy="8" r="6" stroke="currentColor" stroke-width="1.5" />
      <path d="M8 4a4 4 0 0 1 0 8z" fill="currentColor" />
    </template>
    <!-- 完成：实心圆 + 对勾 -->
    <template v-else-if="kind === 'done'">
      <circle cx="8" cy="8" r="7" fill="currentColor" />
      <path d="M5 8.2l2 2 4-4.2" stroke="white" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />
    </template>
    <!-- 需要关注：三角 + 感叹号 -->
    <template v-else-if="kind === 'attention'">
      <path d="M8 1.8l6.6 11.6H1.4z" fill="currentColor" stroke="currentColor" stroke-width="1" stroke-linejoin="round" />
      <path d="M8 6v3.4" stroke="white" stroke-width="1.6" stroke-linecap="round" />
      <circle cx="8" cy="11.4" r=".9" fill="white" />
    </template>
    <!-- 失败：实心八边形 + 叉 -->
    <template v-else>
      <path d="M5.1 1.5h5.8l4.1 4.1v5.8l-4.1 4.1H5.1L1 11.4V5.6z" fill="currentColor" />
      <path d="M5.8 5.8l4.4 4.4M10.2 5.8l-4.4 4.4" stroke="white" stroke-width="1.6" stroke-linecap="round" />
    </template>
  </svg>
</template>
