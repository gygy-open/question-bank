<script setup lang="ts">
import { ArrowDownUp } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { compositionSections } from '@/lib/compositionSections'
import { inspectGroupByTypeImpact } from '@/lib/compositionGroupByType'
import type { EditorDocument } from '@/lib/compositionDocument'

// Headings of the paper; clicking scrolls the canvas to that section.
const props = defineProps<{ document: EditorDocument }>()
const emit = defineEmits<{ groupByType: [] }>()
const { t } = useI18n()
const outline = computed(() => compositionSections(props.document))
const hasQuestions = computed(() => inspectGroupByTypeImpact(props.document).hasQuestions)

const reveal = (nodeId: string) => {
  globalThis.document.querySelector(`[data-uid="${CSS.escape(nodeId)}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
</script>

<template>
  <div class="space-y-2">
    <div class="flex items-center justify-between gap-2">
      <div class="text-sm font-medium">{{ t('compositionPanels.outline.title') }}</div>
      <TooltipProvider :delay-duration="300">
        <Tooltip>
          <TooltipTrigger as-child>
            <Button
              variant="outline"
              size="sm"
              class="h-7 px-2.5 text-xs"
              :disabled="!hasQuestions"
              @click="emit('groupByType')"
            >
              <ArrowDownUp class="size-3.5" />
              {{ t('compositionEditor.groupByType.button') }}
            </Button>
          </TooltipTrigger>
          <TooltipContent>{{ t('compositionEditor.groupByType.tooltip') }}</TooltipContent>
        </Tooltip>
      </TooltipProvider>
    </div>
    <p v-if="!outline.entries.length" class="text-xs text-muted-foreground">{{ t('compositionPanels.outline.empty') }}</p>
    <ul v-else class="-mx-2 space-y-0.5">
      <li v-for="entry in outline.entries" :key="entry.nodeId">
        <button
          type="button"
          class="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted/60"
          :style="{ paddingLeft: `${(entry.level - 1) * 12}px` }"
          @click="reveal(entry.nodeId)"
        >
          <span class="min-w-0 flex-1 truncate">{{ entry.title || t('compositionPanels.outline.untitled') }}</span>
          <span class="shrink-0 text-xs tabular-nums text-muted-foreground">{{ t('compositionPanels.outline.questionCount', { count: entry.questionCount }) }}</span>
        </button>
      </li>
    </ul>
  </div>
</template>
