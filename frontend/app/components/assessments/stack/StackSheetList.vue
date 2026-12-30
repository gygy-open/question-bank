<script setup lang="ts">
// 核对页左栏:按“份”列出,可只看要处理的。
import { computed, nextTick, watch } from 'vue'
import { ChevronDown } from '@lucide/vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import { Button } from '@/components/ui/button'
import { captureBatchPageUrl, includedPages, needsAttention, type SheetState } from '@/lib/captureStack'
import type { StatusKind } from '@/lib/status'
import type { RosterEntry } from '@/types/capture'

const props = defineProps<{
  states: SheetState[]
  roster: RosterEntry[]
  currentId: number | null
  seen: Set<number>
  /** AI 认过名字后,没认出的份标为“待确认”。 */
  named: boolean
}>()
const emit = defineEmits<{ select: [sheetId: number]; nextIssue: [] }>()
const filter = defineModel<'all' | 'issues'>('filter', { default: 'all' })

const { t } = useI18n()
const names = computed(() => new Map(props.roster.map((e) => [e.attempt_id, e.display_name])))
const issues = computed(() => props.states.filter(needsAttention))
const visible = computed(() => (filter.value === 'issues' ? issues.value : props.states))

function name(state: SheetState): string {
  if (!includedPages(state.sheet).length) return t('captureStack.sheet.notCollected')
  return (state.sheet.attemptId != null && names.value.get(state.sheet.attemptId))
    || t(props.named ? 'captureStack.issue.toConfirm' : 'captureStack.issue.unassigned')
}

function glyph(state: SheetState): StatusKind {
  if (needsAttention(state)) return 'attention'
  return props.seen.has(state.sheet.id) ? 'done' : 'todo'
}

function problem(state: SheetState): string {
  const key = state.blockers.find((b) => b !== 'allExcluded' && b !== 'unassigned') ?? state.warnings.find((w) => w !== 'existing')
  return key ? t(`captureStack.issue.${key}`) : ''
}

function label(state: SheetState): string {
  return [
    t('captureStack.sheet.number', { n: state.index + 1 }),
    name(state),
    t('captureStack.sheet.pages', { count: state.sheet.pages.length }),
    problem(state),
  ].filter(Boolean).join(', ')
}

watch(() => props.currentId, async (id) => {
  await nextTick()
  document.getElementById(`stack-sheet-${id}`)?.scrollIntoView({ block: 'nearest' })
})
</script>

<template>
  <nav class="flex min-h-0 flex-col" :aria-label="t('captureStack.sheetList')">
    <div class="flex shrink-0 gap-1 p-2">
      <Button size="sm" :variant="filter === 'all' ? 'secondary' : 'ghost'" :aria-pressed="filter === 'all'" @click="filter = 'all'">
        {{ t('captureStack.filter.all', { count: states.length }) }}
      </Button>
      <Button size="sm" :variant="filter === 'issues' ? 'secondary' : 'ghost'" :aria-pressed="filter === 'issues'" @click="filter = 'issues'">
        {{ t('captureStack.filter.issues', { count: issues.length }) }}
      </Button>
    </div>
    <ul class="qb-scroll min-h-0 flex-1 overflow-y-auto px-2 pb-2">
      <li v-for="state in visible" :key="state.sheet.id">
        <button
          :id="`stack-sheet-${state.sheet.id}`"
          type="button"
          data-list-row
          class="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          :class="state.sheet.id === currentId ? 'bg-selection' : ''"
          :aria-current="state.sheet.id === currentId ? 'true' : undefined"
          :aria-label="label(state)"
          @click="emit('select', state.sheet.id)"
        >
          <StatusGlyph :kind="glyph(state)" :size="14" />
          <img
            v-if="state.sheet.head.has_image"
            :src="captureBatchPageUrl(state.sheet.head.id, true)"
            alt=""
            loading="lazy"
            class="h-10 w-8 shrink-0 rounded border bg-muted object-cover object-top"
          >
          <span class="min-w-0 flex-1">
            <span class="block truncate text-callout">{{ state.index + 1 }}　{{ name(state) }}</span>
            <span class="block truncate text-caption text-muted-foreground">
              {{ t('captureStack.sheet.pages', { count: state.sheet.pages.length }) }}
              <template v-if="problem(state)">· {{ problem(state) }}</template>
            </span>
          </span>
        </button>
      </li>
    </ul>
    <div class="shrink-0 border-t border-border/60 p-2">
      <Button variant="ghost" size="sm" class="w-full" :disabled="!issues.length" @click="emit('nextIssue')">
        <ChevronDown class="size-4" />{{ t('captureStack.nextIssue') }}
      </Button>
    </div>
  </nav>
</template>
