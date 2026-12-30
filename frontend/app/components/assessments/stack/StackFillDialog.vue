<script setup lang="ts">
// 按名单顺序填名字:选第一份是谁、正序还是倒序。
import { computed, ref, watch } from 'vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { eligibleForOrder } from '@/lib/captureStack'
import type { RosterEntry } from '@/types/capture'

const props = defineProps<{
  roster: RosterEntry[]
  /** 从第几份起填(从 1 计)。 */
  fromSheet: number
  /** 前一份的学生;默认从他后面一位填起。 */
  previousOwner: number | null
}>()
const emit = defineEmits<{ fill: [options: { startAttemptId: number; reverse: boolean; skipCollected: boolean }] }>()
const open = defineModel<boolean>('open', { default: false })

const { t } = useI18n()
const start = ref('')
const direction = ref<'forward' | 'reverse'>('forward')
const skipCollected = ref(true)
const choices = computed(() => props.roster.filter((e) => eligibleForOrder(e, skipCollected.value)))
const hasCollected = computed(() => props.roster.some((e) => e.page_ids.length > 0))

function preset() {
  const ordered = direction.value === 'reverse' ? [...props.roster].reverse() : props.roster
  const after = props.previousOwner == null ? 0 : ordered.findIndex((e) => e.attempt_id === props.previousOwner) + 1
  const first = ordered.slice(after).find((e) => eligibleForOrder(e, skipCollected.value))
  start.value = first ? String(first.attempt_id) : ''
}
watch(open, (value) => {
  if (!value) return
  // 全班都收过卷时(补收重拍)跳过他们会无人可选
  skipCollected.value = props.roster.some((e) => eligibleForOrder(e, true))
  preset()
})
watch([direction, skipCollected], preset)

function submit() {
  emit('fill', { startAttemptId: Number(start.value), reverse: direction.value === 'reverse', skipCollected: skipCollected.value })
  open.value = false
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-sm">
      <DialogHeader>
        <DialogTitle>{{ t('captureStack.fill.title') }}</DialogTitle>
        <DialogDescription>{{ t('captureStack.fill.hint', { n: fromSheet }) }}</DialogDescription>
      </DialogHeader>
      <div class="space-y-1.5">
        <label for="stack-fill-start" class="text-footnote text-muted-foreground">{{ t('captureStack.fill.first') }}</label>
        <Select v-model="start">
          <SelectTrigger id="stack-fill-start" class="w-full"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem v-for="entry in choices" :key="entry.attempt_id" :value="String(entry.attempt_id)">
              {{ entry.display_name ?? '—' }}<template v-if="entry.identifier"> · {{ entry.identifier }}</template>
            </SelectItem>
          </SelectContent>
        </Select>
      </div>
      <RadioGroup v-model="direction">
        <label class="flex items-center gap-2 text-callout"><RadioGroupItem value="forward" />{{ t('captureStack.fill.forward') }}</label>
        <label class="flex items-center gap-2 text-callout"><RadioGroupItem value="reverse" />{{ t('captureStack.fill.reverse') }}</label>
      </RadioGroup>
      <label v-if="hasCollected" class="flex items-center gap-2 text-callout">
        <Checkbox v-model="skipCollected" />{{ t('captureStack.fill.skipCollected') }}
      </label>
      <DialogFooter>
        <Button variant="outline" @click="open = false">{{ t('captureStack.cancel') }}</Button>
        <Button :disabled="!start" @click="submit">{{ t('captureStack.fill.submit') }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
