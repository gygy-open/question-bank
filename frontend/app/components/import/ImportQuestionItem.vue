<script setup lang="ts">
import { AlertTriangle, ChevronDown, Copy, Pencil, Trash2 } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import QuestionSummary from '@/components/QuestionSummary.vue'
import QuestionDetails from '@/components/QuestionDetails.vue'
import type { ImportDraft } from '@/lib/questionModel'
import type { KnowledgePoint } from '@/types'

// One recognized question in the import review (not yet saved).
const props = withDefaults(defineProps<{
  item: ImportDraft
  index?: number
  allKnowledgePoints?: KnowledgePoint[]
  selected?: boolean
  selectable?: boolean
  hideDelete?: boolean
  hideDuplicate?: boolean
}>(), { index: 0, allKnowledgePoints: () => [], selected: false, selectable: false, hideDelete: false, hideDuplicate: false })

const emit = defineEmits<{ edit: []; delete: []; duplicate: []; select: [value: boolean] }>()

const { t } = useI18n()
const expanded = ref(false)
const included = computed(() => props.item.selected !== false)
const checked = computed({ get: () => props.selected, set: (v) => emit('select', !!v) })
</script>

<template>
  <div class="rounded-xl border border-border-muted bg-background px-4 py-3 transition-opacity" :class="!included && 'opacity-60'">
    <div class="flex gap-3">
      <Checkbox v-if="selectable" v-model="checked" class="mt-1" :aria-label="t('importReview.includeQuestion', { number: index + 1 })" />
      <span class="mt-0.5 w-6 shrink-0 text-callout font-medium tabular-nums text-muted-foreground">{{ index + 1 }}.</span>
      <div class="min-w-0 flex-1 space-y-2">
        <div v-if="item.warnings?.length" class="space-y-1 rounded-lg bg-warning-soft px-3 py-2 text-footnote text-warning-soft-foreground">
          <p v-for="(w, wi) in item.warnings" :key="wi" class="flex items-center gap-1.5">
            <AlertTriangle class="size-3.5 shrink-0" />{{ w }}
          </p>
        </div>
        <QuestionSummary :item="item" :all-knowledge-points="allKnowledgePoints" />
        <QuestionDetails v-if="expanded" :item="item" class="border-t border-border-muted pt-3" />
      </div>
      <div class="flex shrink-0 items-start gap-0.5">
        <Button variant="ghost" size="icon-sm" :title="t('common.edit')" :aria-label="t('common.edit')" @click="emit('edit')"><Pencil /></Button>
        <Button v-if="!hideDuplicate" variant="ghost" size="icon-sm" :title="t('common.copy')" :aria-label="t('common.copy')" @click="emit('duplicate')"><Copy /></Button>
        <Button
          variant="ghost"
          size="icon-sm"
          class="text-muted-foreground"
          :title="expanded ? t('questionItem.collapse') : t('questionItem.expand')"
          :aria-label="expanded ? t('questionItem.collapse') : t('questionItem.expand')"
          :aria-expanded="expanded"
          @click="expanded = !expanded"
        >
          <ChevronDown class="transition-transform" :class="expanded && 'rotate-180'" />
        </Button>
        <Button
          v-if="!hideDelete"
          variant="ghost"
          size="icon-sm"
          class="text-muted-foreground hover:bg-destructive-soft hover:text-destructive-soft-foreground"
          :title="t('common.delete')"
          :aria-label="t('common.delete')"
          @click="emit('delete')"
        >
          <Trash2 />
        </Button>
      </div>
    </div>
  </div>
</template>
