<script setup lang="ts">
// 按给定宽度显示一张可旋转的照片;旋转只是显示方式,原图不变。
import { computed, ref, watch } from 'vue'

const props = withDefaults(defineProps<{
  src: string
  alt: string
  width: number | null
  height: number | null
  rotation?: number
  /** 显示宽度,相对容器的百分比。 */
  zoom?: number
  lazy?: boolean
}>(), { rotation: 0, zoom: 100, lazy: false })

const { t } = useI18n()
const failed = ref(false)
watch(() => props.src, () => { failed.value = false })

const ratio = computed(() => (props.width && props.height ? props.width / props.height : 3 / 4))
const sideways = computed(() => props.rotation % 180 !== 0)
const frameStyle = computed(() => ({
  width: `${props.zoom}%`,
  aspectRatio: String(sideways.value ? 1 / ratio.value : ratio.value),
}))
// 横放时外框宽度等于图片高度,因此图片宽度要按原始宽高比放大
const imageStyle = computed(() => ({
  width: `${(sideways.value ? ratio.value : 1) * 100}%`,
  transform: `translate(-50%, -50%) rotate(${props.rotation}deg)`,
}))
</script>

<template>
  <div class="relative overflow-hidden rounded-xl border bg-muted" :style="frameStyle">
    <p v-if="failed" class="absolute inset-0 flex items-center justify-center p-2 text-center text-footnote text-muted-foreground">
      {{ t('grading.page.loadFailed') }}
    </p>
    <img
      v-else
      :src="src"
      :alt="alt"
      :loading="lazy ? 'lazy' : 'eager'"
      class="absolute left-1/2 top-1/2 max-w-none"
      :style="imageStyle"
      @error="failed = true"
    >
  </div>
</template>
