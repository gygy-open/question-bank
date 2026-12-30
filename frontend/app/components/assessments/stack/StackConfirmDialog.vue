<script setup lang="ts">
// 确认收卷:列出首尾对照防止整体错位;已有照片的学生必须选择追加还是换掉,不设默认值。
import { computed, ref, watch } from 'vue'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Spinner } from '@/components/ui/spinner'
import { captureBatchPageUrl, includedPages, type SheetState } from '@/lib/captureStack'
import type { RosterEntry } from '@/types/capture'

type Mode = 'append' | 'replace'

const props = defineProps<{
  ready: SheetState[]
  leftover: number
  unseen: number
  roster: RosterEntry[]
  maxPages: number
  busy: boolean
}>()
const emit = defineEmits<{ confirm: [modes: Record<number, Mode>] }>()
const open = defineModel<boolean>('open', { default: false })

const { t } = useI18n()
const byId = computed(() => new Map(props.roster.map((e) => [e.attempt_id, e])))
const pageCount = computed(() => props.ready.reduce((sum, s) => sum + includedPages(s.sheet).length, 0))
const ends = computed(() => (props.ready.length > 1 ? [props.ready[0]!, props.ready.at(-1)!] : props.ready))
const existing = computed(() =>
  props.ready.flatMap((state) => {
    const entry = byId.value.get(state.sheet.attemptId!)
    return entry?.page_ids.length ? [{ entry, added: includedPages(state.sheet).length }] : []
  }),
)

const overall = ref<Mode | ''>('')
const perStudent = ref<Record<number, Mode>>({})
const detailed = ref(false)
watch(open, (value) => {
  if (!value) return
  overall.value = ''
  perStudent.value = {}
  detailed.value = false
})

const modeOf = (attemptId: number): Mode | '' => perStudent.value[attemptId] ?? overall.value
const tooMany = computed(() =>
  existing.value.filter(({ entry, added }) => modeOf(entry.attempt_id) === 'append' && entry.page_ids.length + added > props.maxPages),
)
const complete = computed(() => existing.value.every(({ entry }) => modeOf(entry.attempt_id)) && !tooMany.value.length)

function setOverall(value: unknown) {
  overall.value = value as Mode
  perStudent.value = {}
}

function submit() {
  const modes: Record<number, Mode> = {}
  for (const { entry } of existing.value) modes[entry.attempt_id] = modeOf(entry.attempt_id) as Mode
  emit('confirm', modes)
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[90svh] overflow-y-auto sm:max-w-lg">
      <DialogHeader>
        <DialogTitle>{{ t('captureStack.confirm.title', { sheets: ready.length, pages: pageCount }) }}</DialogTitle>
        <DialogDescription>
          <span v-if="leftover">{{ t('captureStack.confirm.leftover', { count: leftover }) }} </span>
          <span v-if="unseen">{{ t('captureStack.confirm.unseen', { count: unseen }) }}</span>
          <span v-if="!leftover && !unseen">{{ t('captureStack.confirm.allChecked') }}</span>
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-2">
        <p class="text-footnote text-muted-foreground">{{ t('captureStack.confirm.checkEnds') }}</p>
        <div class="grid grid-cols-2 gap-3">
          <figure v-for="state in ends" :key="state.sheet.id" class="space-y-1">
            <img
              :src="captureBatchPageUrl(includedPages(state.sheet)[0]!.id, true)"
              alt=""
              class="h-32 w-full rounded-lg border bg-muted object-contain"
            >
            <figcaption class="truncate text-center text-callout">
              {{ t('captureStack.sheet.number', { n: state.index + 1 }) }} → {{ byId.get(state.sheet.attemptId!)?.display_name ?? '—' }}
            </figcaption>
          </figure>
        </div>
      </div>

      <div v-if="existing.length" class="space-y-2">
        <p id="stack-existing" class="text-callout font-medium">{{ t('captureStack.confirm.existing', { count: existing.length }) }}</p>
        <RadioGroup :model-value="overall" aria-labelledby="stack-existing" @update:model-value="setOverall">
          <label class="flex items-start gap-2 text-callout">
            <RadioGroupItem value="append" class="mt-0.5" />{{ t('captureStack.confirm.append') }}
          </label>
          <label class="flex items-start gap-2 text-callout">
            <RadioGroupItem value="replace" class="mt-0.5" />
            <span>{{ t('captureStack.confirm.replace') }}<span class="block text-footnote text-muted-foreground">{{ t('captureStack.confirm.replaceHint') }}</span></span>
          </label>
        </RadioGroup>
        <Button variant="ghost" size="sm" :aria-expanded="detailed" @click="detailed = !detailed">{{ t('captureStack.confirm.perStudent') }}</Button>
        <ul v-if="detailed" class="space-y-1">
          <li v-for="{ entry } in existing" :key="entry.attempt_id" class="flex items-center gap-2 text-callout">
            <span class="min-w-0 flex-1 truncate">
              {{ entry.display_name }}
              <span class="text-footnote text-muted-foreground">{{ t('captureStack.confirm.had', { count: entry.page_ids.length }) }}</span>
            </span>
            <Button
              size="sm"
              :variant="modeOf(entry.attempt_id) === 'append' ? 'secondary' : 'ghost'"
              :aria-pressed="modeOf(entry.attempt_id) === 'append'"
              @click="perStudent[entry.attempt_id] = 'append'"
            >
              {{ t('captureStack.confirm.appendShort') }}
            </Button>
            <Button
              size="sm"
              :variant="modeOf(entry.attempt_id) === 'replace' ? 'secondary' : 'ghost'"
              :aria-pressed="modeOf(entry.attempt_id) === 'replace'"
              @click="perStudent[entry.attempt_id] = 'replace'"
            >
              {{ t('captureStack.confirm.replaceShort') }}
            </Button>
          </li>
        </ul>
        <p v-if="tooMany.length" class="text-footnote text-destructive" role="alert">
          {{ t('captureStack.confirm.tooMany', { name: tooMany[0]!.entry.display_name ?? '—', limit: maxPages }) }}
        </p>
      </div>

      <DialogFooter>
        <Button variant="outline" @click="open = false">{{ t('captureStack.confirm.back') }}</Button>
        <Button :disabled="busy || !complete || !ready.length" @click="submit">
          <Spinner v-if="busy" class="size-4" />{{ t('captureStack.confirm.submit') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
