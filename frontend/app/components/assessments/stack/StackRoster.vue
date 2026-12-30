<script setup lang="ts">
// 核对页右栏:给当前这一份选学生。
import { computed, ref, watch } from 'vue'
import { Check, Circle, Minus } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { SheetState } from '@/lib/captureStack'
import type { RosterEntry } from '@/types/capture'

const props = defineProps<{
  roster: RosterEntry[]
  states: SheetState[]
  current: SheetState | null
  disabled: boolean
  /** AI 读到的姓名,供老师核对。 */
  readName: string | null
}>()
const emit = defineEmits<{ pick: [attemptId: number]; notHandedIn: [] }>()

const { t } = useI18n()
const query = ref('')
const root = ref<HTMLElement | null>(null)
watch(() => props.current?.sheet.id, () => { query.value = '' })

const assigned = computed(() => {
  const map = new Map<number, number>()
  for (const state of props.states) if (state.sheet.attemptId != null) map.set(state.sheet.attemptId, state.index + 1)
  return map
})
const currentOwner = computed(() => props.current?.sheet.attemptId ?? null)
const ownerName = computed(() => props.roster.find((e) => e.attempt_id === currentOwner.value)?.display_name ?? null)
const showGroups = computed(() => new Set(props.roster.map((e) => e.group_label)).size > 1)
const matches = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return props.roster
  return props.roster.filter((e) => e.display_name?.toLowerCase().includes(q) || e.identifier?.toLowerCase().includes(q))
})

function meta(entry: RosterEntry): string {
  if (entry.attempt_id === currentOwner.value) return t('captureStack.roster.current')
  const sheet = assigned.value.get(entry.attempt_id)
  if (sheet) return t('captureStack.sheet.number', { n: sheet })
  if (entry.attendance_status !== 'present') return t(`assessmentSession.attendance.${entry.attendance_status}`)
  if (entry.page_ids.length) return t('captureStack.roster.collected')
  return entry.identifier ?? ''
}

function pickFirst(event: KeyboardEvent) {
  // 空搜索框里回车(连按或按住)不能把名单第一人填进去
  if (event.isComposing || event.repeat || !query.value.trim()) return
  const first = matches.value[0]
  if (!first) return
  emit('pick', first.attempt_id)
  ;(event.target as HTMLInputElement).blur()
}

function focus() {
  const input = root.value?.querySelector('input')
  input?.focus()
  input?.select()
}
defineExpose({ focus })
</script>

<template>
  <aside ref="root" class="flex min-h-0 flex-col" :aria-label="t('captureStack.roster.title')">
    <div class="shrink-0 space-y-2 p-3">
      <p class="text-footnote text-muted-foreground">{{ t('captureStack.roster.title') }}</p>
      <p class="truncate text-title" aria-live="polite">{{ ownerName ?? t('captureStack.issue.unassigned') }}</p>
      <p v-if="readName" class="text-footnote text-muted-foreground">{{ t('captureStack.roster.read', { name: readName }) }}</p>
      <Input
        v-model="query"
        :disabled="disabled || !current"
        :placeholder="t('captureStack.roster.search')"
        :aria-label="t('captureStack.roster.search')"
        @keydown.enter.prevent="pickFirst"
        @keydown.esc="($event.target as HTMLInputElement).blur()"
      />
    </div>
    <ul class="qb-scroll min-h-0 flex-1 overflow-y-auto px-2">
      <li v-for="entry in matches" :key="entry.attempt_id">
        <button
          type="button"
          class="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
          :class="entry.attempt_id === currentOwner ? 'bg-selection' : ''"
          :disabled="disabled || !current"
          @click="emit('pick', entry.attempt_id)"
        >
          <Minus v-if="entry.attendance_status !== 'present'" class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
          <Check v-else-if="assigned.has(entry.attempt_id)" class="size-3.5 shrink-0 text-success" aria-hidden="true" />
          <Circle v-else class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
          <span class="min-w-0 flex-1 truncate text-callout">
            {{ entry.display_name ?? '—' }}
            <span v-if="showGroups && entry.group_label" class="text-caption text-muted-foreground">{{ entry.group_label }}</span>
          </span>
          <span class="shrink-0 text-caption text-muted-foreground">{{ meta(entry) }}</span>
        </button>
      </li>
      <li v-if="!matches.length" class="px-2 py-4 text-center text-footnote text-muted-foreground">{{ t('captureStack.roster.noMatch') }}</li>
    </ul>
    <div v-if="ownerName && !disabled" class="shrink-0 border-t border-border/60 p-3">
      <Button variant="outline" shape="rect" size="sm" class="h-auto w-full whitespace-normal py-2" @click="emit('notHandedIn')">
        {{ t('captureStack.roster.notHandedIn', { name: ownerName }) }}
      </Button>
    </div>
  </aside>
</template>
