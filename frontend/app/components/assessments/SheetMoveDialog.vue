<script setup lang="ts">
// 批改页:把当前学生的整份照片改给别人(可互换或追加),或在整体错位一人时顺移。
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { getApiErrorDetail } from '@/lib/apiErrors'
import type { ShiftPreview } from '@/types/capture'
import type { SubmissionParticipant } from '@/types/submission'

const props = defineProps<{
  kind: 'reassign' | 'shift' | null
  sessionId: number
  participants: SubmissionParticipant[]
  current: SubmissionParticipant | null
  /** 当前学生的页面 id。 */
  pageIds: number[]
}>()
const emit = defineEmits<{ close: []; moved: [] }>()

const { t } = useI18n()
const api = useCaptureBatches()
const submissions = useSubmissions()
const busy = ref(false)

const target = ref('')
const mode = ref<'swap' | 'append'>('swap')
const targets = computed(() => props.participants.filter((p) => p.attempt_id !== props.current?.attempt_id))
const chosen = computed(() => targets.value.find((p) => String(p.attempt_id) === target.value) ?? null)

const direction = ref<'forward' | 'backward'>('forward')
const preview = ref<ShiftPreview | null>(null)
// 接口按执行顺序返回(往后顺移从链尾开始),显示时按名单顺序。
const previewMoves = computed(() => {
  const moves = preview.value?.moves ?? []
  return direction.value === 'forward' ? [...moves].reverse() : moves
})

watch(() => props.kind, () => {
  target.value = ''
  mode.value = 'swap'
  direction.value = 'forward'
  preview.value = null
})
watch(direction, () => { preview.value = null })

async function run(action: () => Promise<unknown>) {
  busy.value = true
  try {
    await action()
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('grading.sheet.failed')))
    preview.value = null
  } finally {
    busy.value = false
  }
}

function finish() {
  toast.success(t('grading.sheet.done'))
  emit('close')
  emit('moved')
}

function reassign() {
  const from = props.current
  const to = chosen.value
  if (!from || !to) return
  void run(async () => {
    const expectedTo = to.page_count ? (await submissions.getSubmission(to.attempt_id)).pages.map((p) => p.id) : []
    await api.reassignSheet(props.sessionId, {
      from_attempt_id: from.attempt_id,
      to_attempt_id: to.attempt_id,
      mode: to.page_count ? mode.value : 'move',
      expected_from: props.pageIds,
      expected_to: expectedTo,
    })
    finish()
  })
}

function shift() {
  const from = props.current
  if (!from) return
  const token = preview.value?.token
  void run(async () => {
    const result = await api.shift(props.sessionId, { attempt_id: from.attempt_id, direction: direction.value, token })
    if (result.applied) finish()
    else preview.value = result
  })
}
</script>

<template>
  <Dialog :open="kind != null" @update:open="(v) => { if (!v) emit('close') }">
    <DialogContent v-if="kind === 'reassign'" class="sm:max-w-sm">
      <DialogHeader>
        <DialogTitle>{{ t('grading.sheet.title') }}</DialogTitle>
        <DialogDescription>{{ t('grading.sheet.hint', { name: current?.display_name ?? '—', count: pageIds.length }) }}</DialogDescription>
      </DialogHeader>
      <Select v-model="target">
        <SelectTrigger class="w-full" :aria-label="t('grading.sheet.target')"><SelectValue :placeholder="t('grading.sheet.target')" /></SelectTrigger>
        <SelectContent>
          <SelectItem v-for="p in targets" :key="p.attempt_id" :value="String(p.attempt_id)">
            {{ p.display_name ?? '—' }}<template v-if="p.identifier"> · {{ p.identifier }}</template>
          </SelectItem>
        </SelectContent>
      </Select>
      <template v-if="chosen?.page_count">
        <p class="text-callout">{{ t('grading.sheet.occupied', { name: chosen.display_name ?? '—', count: chosen.page_count }) }}</p>
        <RadioGroup v-model="mode">
          <label class="flex items-center gap-2 text-callout"><RadioGroupItem value="swap" />{{ t('grading.sheet.swap') }}</label>
          <label class="flex items-center gap-2 text-callout"><RadioGroupItem value="append" />{{ t('grading.sheet.append') }}</label>
        </RadioGroup>
      </template>
      <DialogFooter>
        <Button variant="outline" @click="emit('close')">{{ t('grading.reassign.cancel') }}</Button>
        <Button :disabled="!chosen || busy" @click="reassign"><Spinner v-if="busy" class="size-4" />{{ t('grading.sheet.move') }}</Button>
      </DialogFooter>
    </DialogContent>

    <DialogContent v-else-if="kind === 'shift'" class="max-h-[90svh] overflow-y-auto sm:max-w-sm">
      <DialogHeader>
        <DialogTitle>{{ t('grading.sheet.shiftTitle') }}</DialogTitle>
        <DialogDescription>{{ t('grading.sheet.shiftHint', { name: current?.display_name ?? '—' }) }}</DialogDescription>
      </DialogHeader>
      <RadioGroup v-model="direction">
        <label class="flex items-center gap-2 text-callout"><RadioGroupItem value="forward" />{{ t('grading.sheet.forward') }}</label>
        <label class="flex items-center gap-2 text-callout"><RadioGroupItem value="backward" />{{ t('grading.sheet.backward') }}</label>
      </RadioGroup>
      <ul v-if="preview" class="space-y-1 rounded-xl border p-3 text-callout">
        <li v-for="move in previewMoves" :key="move.from_attempt_id" class="flex items-center gap-2">
          <span class="flex-1">{{ t('grading.sheet.moveLine', { from: move.from_name ?? '—', to: move.to_name ?? '—', count: move.page_count }) }}</span>
          <span v-if="move.graded" class="text-footnote text-warning-soft-foreground">{{ t('grading.sheet.graded') }}</span>
        </li>
      </ul>
      <DialogFooter>
        <Button variant="outline" @click="emit('close')">{{ t('grading.reassign.cancel') }}</Button>
        <Button :disabled="busy" @click="shift">
          <Spinner v-if="busy" class="size-4" />{{ t(preview ? 'grading.sheet.apply' : 'grading.sheet.preview') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
