<script setup lang="ts">
// 用 AI 认名字前的说明:发给哪个服务、发多少页。由老师主动触发。
import { ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Spinner } from '@/components/ui/spinner'
import { getApiErrorDetail } from '@/lib/apiErrors'
import type { NamingPreview } from '@/types/capture'

const props = defineProps<{ batchId: number }>()
const emit = defineEmits<{ start: [] }>()
const open = defineModel<boolean>('open', { default: false })

const { t } = useI18n()
const api = useCaptureBatches()
const preview = ref<NamingPreview | null>(null)

watch(open, async (value) => {
  preview.value = null
  if (!value) return
  try {
    preview.value = await api.namingPreview(props.batchId)
  } catch (error) {
    open.value = false
    toast.error(getApiErrorDetail(error, t('captureStack.naming.failed')))
  }
})

function submit() {
  open.value = false
  emit('start')
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-sm">
      <DialogHeader>
        <DialogTitle>{{ t('captureStack.naming.title') }}</DialogTitle>
        <DialogDescription>{{ t('captureStack.naming.hint') }}</DialogDescription>
      </DialogHeader>
      <div v-if="!preview" class="flex justify-center py-6"><Spinner class="size-5" /></div>
      <p v-else-if="!preview.configured" class="text-callout">{{ t('captureStack.naming.noModel') }}</p>
      <p v-else-if="!preview.page_count" class="text-callout">{{ t('captureStack.naming.nothing') }}</p>
      <p v-else class="rounded-xl bg-info-soft px-4 py-3 text-callout text-info-soft-foreground">
        {{ t('captureStack.naming.notice', { count: preview.page_count, provider: preview.provider_name ?? '—', model: preview.model_name ?? '—' }) }}
      </p>
      <DialogFooter>
        <Button variant="outline" @click="open = false">{{ t('captureStack.cancel') }}</Button>
        <Button :disabled="!preview?.configured || !preview.page_count" @click="submit">{{ t('captureStack.naming.submit') }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
