<script setup lang="ts">
// 在一页原件上拖动框出一道题。框选范围按比例记录,缩放窗口不受影响。
import { computed, ref } from 'vue'
import { cropBetween, type CropArea, type Point } from '@/lib/homework'

defineProps<{ src: string; alt: string; disabled?: boolean }>()
const area = defineModel<CropArea | null>({ default: null })

const frame = ref<HTMLElement | null>(null)
let start: Point | null = null

const areaStyle = computed(() => area.value && {
  left: `${area.value.x * 100}%`,
  top: `${area.value.y * 100}%`,
  width: `${area.value.width * 100}%`,
  height: `${area.value.height * 100}%`,
})

function pointOf(event: PointerEvent): Point {
  const box = frame.value!.getBoundingClientRect()
  return { x: (event.clientX - box.left) / box.width, y: (event.clientY - box.top) / box.height }
}
function onDown(event: PointerEvent) {
  if (event.button !== 0) return
  frame.value?.setPointerCapture(event.pointerId)
  start = pointOf(event)
  area.value = null
}
function onMove(event: PointerEvent) {
  if (start) area.value = cropBetween(start, pointOf(event))
}
</script>

<template>
  <div
    ref="frame"
    class="relative touch-none overflow-hidden rounded-lg border bg-background select-none"
    :class="disabled ? 'pointer-events-none' : 'cursor-crosshair'"
    @pointerdown="onDown"
    @pointermove="onMove"
    @pointerup="start = null"
    @pointercancel="start = null"
  >
    <img :src="src" :alt="alt" draggable="false" class="block w-full">
    <!-- 用超大阴影压暗框外,突出选中的题 -->
    <div v-if="areaStyle" class="pointer-events-none absolute border-2 border-tint shadow-[0_0_0_9999px_rgb(0_0_0/0.35)]" :style="areaStyle" />
  </div>
</template>
