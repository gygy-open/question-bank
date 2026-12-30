<script setup lang="ts">
// 批改页中的一页答卷照片:按给定宽度显示,可旋转查看;页面操作收在“⋯”菜单。
import { ref, watch } from 'vue'
import { ArrowDown, ArrowUp, Ellipsis, RotateCw, Trash2, UserRoundPen } from '@lucide/vue'
import RotatableImage from '~/components/assessments/RotatableImage.vue'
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
const emit = defineEmits<{ move: [position: number]; reassign: []; remove: []; rotate: [rotation: number] }>()

const { t } = useI18n()
/** 可编辑时旋转会保存;只读时只影响当前查看。 */
const rotation = ref(props.page.rotation)
watch(() => props.page.rotation, (value) => { rotation.value = value })

function rotate() {
  rotation.value = (rotation.value + 90) % 360
  if (props.editable) emit('rotate', rotation.value)
}
</script>

<template>
  <figure class="space-y-1.5">
    <figcaption class="sticky left-0 flex items-center gap-1 text-footnote text-muted-foreground">
      <span class="flex-1">{{ t('grading.page.label', { index: index + 1, count }) }}</span>
      <Button variant="ghost" size="icon-sm" :aria-label="t('grading.page.rotate')" :title="t('grading.page.rotate')" @click="rotate">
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
    <RotatableImage
      :src="submissionPageContentUrl(page.id)"
      :alt="t('grading.page.label', { index: index + 1, count })"
      :width="page.width"
      :height="page.height"
      :rotation="rotation"
      :zoom="zoom"
    />
  </figure>
</template>
