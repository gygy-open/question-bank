<script setup lang="ts">
// 合并正反面:背面在本叠后半,或在另一叠;先预览前两对再合并。
import { computed, ref, watch } from 'vue'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { captureBatchPageUrl } from '@/lib/captureStack'
import type { CaptureBatch, CaptureBatchDetail, CapturePage } from '@/types/capture'

const props = defineProps<{ batch: CaptureBatchDetail; others: CaptureBatch[]; label: (batch: CaptureBatch) => string }>()
const emit = defineEmits<{
  merge: [body: { other_batch_id: number | null; other_revision: number | null; back_reversed: boolean }]
}>()
const open = defineModel<boolean>('open', { default: false })

const { t } = useI18n()
const api = useCaptureBatches()
const source = ref('halves')
const order = ref<'same' | 'reversed'>('reversed')
const other = ref<CaptureBatchDetail | null>(null)

const candidates = computed(() => props.others.filter((b) => b.id !== props.batch.id && b.status === 'draft' && b.finished))

watch(open, (value) => {
  if (!value) return
  source.value = candidates.value.length ? String(candidates.value[0]!.id) : 'halves'
  order.value = 'reversed'
})
watch([source, open], async () => {
  other.value = null
  if (!open.value || source.value === 'halves') return
  const id = Number(source.value)
  try {
    const detail = await api.get(id)
    if (String(id) === source.value) other.value = detail
  } catch {
    // 预览取不到时按钮保持禁用
  }
})

const sides = computed<{ front: CapturePage[]; back: CapturePage[] } | null>(() => {
  const own = props.batch.pages
  if (source.value === 'halves') {
    const half = Math.floor(own.length / 2)
    return { front: own.slice(0, half), back: own.slice(half) }
  }
  return other.value ? { front: own, back: other.value.pages } : null
})
const blocked = computed(() => {
  if (props.batch.pending_pages < props.batch.uploaded_pages) return t('captureStack.merge.confirmed')
  const s = sides.value
  if (!s) return ''
  return !s.front.length || s.front.length !== s.back.length
    ? t('captureStack.merge.mismatch', { front: s.front.length, back: s.back.length })
    : ''
})
const preview = computed(() => {
  const s = sides.value
  if (!s || blocked.value) return []
  const back = order.value === 'reversed' ? [...s.back].reverse() : s.back
  return s.front.slice(0, 2).flatMap((page, i) => [page, back[i]!])
})

function submit() {
  const usingOther = source.value !== 'halves'
  emit('merge', {
    other_batch_id: usingOther ? other.value!.id : null,
    other_revision: usingOther ? other.value!.revision : null,
    back_reversed: order.value === 'reversed',
  })
  open.value = false
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>{{ t('captureStack.merge.title') }}</DialogTitle>
        <DialogDescription>{{ t('captureStack.merge.hint') }}</DialogDescription>
      </DialogHeader>
      <div class="space-y-1.5">
        <label for="stack-merge-source" class="text-footnote text-muted-foreground">{{ t('captureStack.merge.backPages') }}</label>
        <Select v-model="source">
          <SelectTrigger id="stack-merge-source" class="w-full"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="halves">{{ t('captureStack.merge.halves') }}</SelectItem>
            <SelectItem v-for="b in candidates" :key="b.id" :value="String(b.id)">{{ label(b) }}</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <RadioGroup v-model="order">
        <label class="flex items-center gap-2 text-callout"><RadioGroupItem value="same" />{{ t('captureStack.merge.same') }}</label>
        <label class="flex items-center gap-2 text-callout"><RadioGroupItem value="reversed" />{{ t('captureStack.merge.reversed') }}</label>
      </RadioGroup>
      <div v-if="preview.length" class="grid grid-cols-4 gap-2">
        <figure v-for="(page, i) in preview" :key="page.id" class="space-y-1">
          <img v-if="page.has_image" :src="captureBatchPageUrl(page.id, true)" alt="" class="h-24 w-full rounded border bg-muted object-contain">
          <figcaption class="text-center text-caption text-muted-foreground">{{ t('captureStack.page.number', { n: i + 1 }) }}</figcaption>
        </figure>
      </div>
      <p v-if="blocked" class="text-footnote text-destructive" role="alert">{{ blocked }}</p>
      <DialogFooter>
        <Button variant="outline" @click="open = false">{{ t('captureStack.cancel') }}</Button>
        <Button :disabled="!preview.length" @click="submit">{{ t('captureStack.merge.submit') }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
