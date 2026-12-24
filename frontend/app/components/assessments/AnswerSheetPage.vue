<script setup lang="ts">
// 批改页中的一页答卷照片:按给定宽度显示,可旋转查看;页面操作收在“⋯”菜单。
import { computed, ref } from 'vue'
import { ArrowDown, ArrowUp, Ellipsis, RotateCw, Trash2, UserRoundPen } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { submissionPageContentUrl } from '@/lib/submissions'
import type { SubmissionPage } from '@/types/submission'

const props = defineProps<{
  page: SubmissionPage
  index: number
  count: number
  /** 显示宽度,相对容器的百分比。 */
  zoom: number
  editable: boolean
}>()
const emit = defineEmits<{ move: [position: number]; reassign: []; remove: [] }>()

const { t } = useI18n()
/** 旋转只影响当前查看,不改动原图。 */
const rotation = ref(0)
const failed = ref(false)

const ratio = computed(() => (props.page.width && props.page.height ? props.page.width / props.page.height : 3 / 4))
const sideways = computed(() => rotation.value % 180 !== 0)
const frameStyle = computed(() => ({
  width: `${props.zoom}%`,
  aspectRatio: String(sideways.value ? 1 / ratio.value : ratio.value),
}))
// 横放时外框宽度等于图片高度,因此图片宽度要按原始宽高比放大
const imageStyle = computed(() => ({
  width: `${(sideways.value ? ratio.value : 1) * 100}%`,
  transform: `translate(-50%, -50%) rotate(${rotation.value}deg)`,
}))
</script>

<template>
  <figure class="space-y-1.5">
    <figcaption class="sticky left-0 flex items-center gap-1 text-footnote text-muted-foreground">
      <span class="flex-1">{{ t('grading.page.label', { index: index + 1, count }) }}</span>
      <Button variant="ghost" size="icon-sm" :aria-label="t('grading.page.rotate')" :title="t('grading.page.rotate')" @click="rotation = (rotation + 90) % 360">
        <RotateCw class="size-4" />
      </Button>
      <DropdownMenu v-if="editable">
        <DropdownMenuTrigger as-child>
          <Button variant="ghost" size="icon-sm" :aria-label="t('grading.page.more')"><Ellipsis class="size-4" /></Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem :disabled="index === 0" @select="emit('move', index - 1)">
            <ArrowUp />{{ t('grading.page.moveUp') }}
          </DropdownMenuItem>
          <DropdownMenuItem :disabled="index === count - 1" @select="emit('move', index + 1)">
            <ArrowDown />{{ t('grading.page.moveDown') }}
          </DropdownMenuItem>
          <DropdownMenuItem @select="emit('reassign')"><UserRoundPen />{{ t('grading.page.reassign') }}</DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" @select="emit('remove')"><Trash2 />{{ t('grading.page.delete') }}</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </figcaption>
    <div class="relative overflow-hidden rounded-xl border bg-muted" :style="frameStyle">
      <p v-if="failed" class="absolute inset-0 flex items-center justify-center p-4 text-center text-callout text-muted-foreground">
        {{ t('grading.page.loadFailed') }}
      </p>
      <img
        v-else
        :src="submissionPageContentUrl(page.id)"
        :alt="t('grading.page.label', { index: index + 1, count })"
        class="absolute left-1/2 top-1/2 max-w-none"
        :style="imageStyle"
        @error="failed = true"
      >
    </div>
  </figure>
</template>
