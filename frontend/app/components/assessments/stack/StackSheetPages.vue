<script setup lang="ts">
// 核对页中栏:当前这一份的全部页面,以及下一份的首页(对照分得对不对)。
import { computed } from 'vue'
import { ArrowLeft, ArrowRight, Ellipsis, Eye, EyeOff, Maximize2, Merge, RotateCw, Scissors } from '@lucide/vue'
import RotatableImage from '~/components/assessments/RotatableImage.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { captureBatchPageUrl } from '@/lib/captureStack'
import type { CapturePage } from '@/types/capture'

const props = defineProps<{
  pages: CapturePage[]
  nextHead: CapturePage | null
  focusedId: number | null
  /** 全部待处理页里第一页的 id;它总是分隔页,不能合并。 */
  firstId: number | null
  readonly: boolean
}>()
const emit = defineEmits<{
  focus: [pageId: number]
  zoom: [page: CapturePage]
  split: [pageId: number]
  move: [pageId: number, offset: -1 | 1]
  rotate: [pageId: number]
  exclude: [pageId: number]
}>()

const { t } = useI18n()
const headId = computed(() => props.pages[0]?.id ?? null)
</script>

<template>
  <ul class="flex flex-wrap items-start gap-3">
    <li
      v-for="(page, index) in pages"
      :key="page.id"
      class="space-y-1 rounded-xl p-1"
      :class="[index === 0 ? 'w-80 max-w-full' : 'w-40', page.id === focusedId ? 'ring-2 ring-ring' : '']"
    >
      <div class="flex items-center gap-1 text-footnote text-muted-foreground">
        <button type="button" class="flex-1 truncate text-left" @click="emit('focus', page.id)">
          {{ t('captureStack.page.number', { n: page.position + 1 }) }}
        </button>
        <Button variant="ghost" size="icon-sm" :aria-label="t('captureStack.page.zoom')" @click="emit('zoom', page)">
          <Maximize2 class="size-3.5" />
        </Button>
        <DropdownMenu v-if="!readonly">
          <DropdownMenuTrigger as-child>
            <Button variant="ghost" size="icon-sm" :aria-label="t('captureStack.page.more')"><Ellipsis class="size-4" /></Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem v-if="page.id !== firstId" @select="emit('split', page.id)">
              <Merge v-if="page.id === headId" /><Scissors v-else />
              {{ t(page.id === headId ? 'captureStack.action.merge' : 'captureStack.action.split') }}
            </DropdownMenuItem>
            <DropdownMenuItem @select="emit('move', page.id, -1)"><ArrowLeft />{{ t('captureStack.page.moveBack') }}</DropdownMenuItem>
            <DropdownMenuItem @select="emit('move', page.id, 1)"><ArrowRight />{{ t('captureStack.page.moveForward') }}</DropdownMenuItem>
            <DropdownMenuItem @select="emit('rotate', page.id)"><RotateCw />{{ t('captureStack.page.rotate') }}</DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem @select="emit('exclude', page.id)">
              <Eye v-if="page.excluded" /><EyeOff v-else />
              {{ t(page.excluded ? 'captureStack.page.include' : 'captureStack.page.exclude') }}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
      <button
        type="button"
        class="block w-full text-left"
        :class="page.excluded ? 'opacity-40' : ''"
        @click="emit('focus', page.id)"
        @dblclick="emit('zoom', page)"
      >
        <RotatableImage
          v-if="page.has_image"
          :src="captureBatchPageUrl(page.id, index > 0)"
          :alt="t('captureStack.page.number', { n: page.position + 1 })"
          :width="page.width"
          :height="page.height"
          :rotation="page.rotation"
          lazy
        />
        <span v-else class="flex aspect-3/4 items-center justify-center rounded-xl border border-dashed p-2 text-center text-footnote text-destructive">
          {{ t('captureStack.page.unreadable', { n: page.source_seq + 1 }) }}
        </span>
      </button>
      <div class="flex flex-wrap gap-1">
        <Badge v-if="page.excluded" variant="secondary">{{ t('captureStack.page.excluded') }}</Badge>
        <Badge v-if="page.is_blank" variant="secondary">{{ t('captureStack.issue.blank') }}</Badge>
      </div>
    </li>
    <li v-if="nextHead" class="w-32 space-y-1 border-l border-dashed border-border pl-3">
      <p class="text-footnote text-muted-foreground">{{ t('captureStack.page.nextSheet') }}</p>
      <RotatableImage
        v-if="nextHead.has_image"
        :src="captureBatchPageUrl(nextHead.id, true)"
        :alt="t('captureStack.page.nextSheet')"
        :width="nextHead.width"
        :height="nextHead.height"
        :rotation="nextHead.rotation"
        lazy
      />
    </li>
  </ul>
</template>
