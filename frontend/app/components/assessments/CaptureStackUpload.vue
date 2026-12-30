<script setup lang="ts">
// 手机整叠上传:从相册一次选中整叠照片,按拍摄时间排序后逐张上传。
// 只保留首尾两张预览,避免上百张照片占满手机内存。
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ChevronLeft, Image as ImageIcon } from '@lucide/vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { Spinner } from '@/components/ui/spinner'
import { createPhotoUpload, type UploadProgress } from '@/composables/useStackUpload'
import { getApiErrorDetail } from '@/lib/apiErrors'
import { sortByCaptureTime } from '@/lib/captureStack'
import { PhotoDecodeError } from '@/lib/submissions'

const MAX_PHOTOS = 600

const props = defineProps<{ api: ReturnType<typeof useCapture> }>()
const emit = defineEmits<{ back: [] }>()

const { t } = useI18n()
const state = ref<'pick' | 'sorting' | 'ready' | 'uploading' | 'failed' | 'done'>('pick')
const files = ref<File[]>([])
const previews = ref<string[]>([])
const progress = ref<UploadProgress>({ done: 0, total: 0 })
const error = ref('')
let run: (() => Promise<number>) | null = null

const tooMany = computed(() => files.value.length > MAX_PHOTOS)

function clearPreviews() {
  previews.value.forEach((url) => URL.revokeObjectURL(url))
  previews.value = []
}

async function onFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const picked = Array.from(input.files ?? [])
  input.value = ''
  if (!picked.length) return
  state.value = 'sorting'
  clearPreviews()
  files.value = await sortByCaptureTime(picked)
  const ends = files.value.length > 1 ? [files.value[0]!, files.value.at(-1)!] : files.value
  previews.value = ends.map((file) => URL.createObjectURL(file))
  state.value = 'ready'
}

function start() {
  run = createPhotoUpload(
    files.value,
    { create: props.api.createBatch, upload: props.api.uploadBatchPage },
    (next) => { progress.value = next },
  )
  void upload()
}

async function upload() {
  if (!run) return
  state.value = 'uploading'
  error.value = ''
  try {
    await run()
    state.value = 'done'
    clearPreviews()
  } catch (e) {
    error.value = e instanceof PhotoDecodeError ? t('capture.decodeFailed') : getApiErrorDetail(e, t('capture.stack.failed'))
    state.value = 'failed'
  }
}

function onBeforeUnload(event: BeforeUnloadEvent) {
  if (state.value !== 'uploading' && state.value !== 'failed') return
  event.preventDefault()
  event.returnValue = ''
}

onMounted(() => window.addEventListener('beforeunload', onBeforeUnload))
onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', onBeforeUnload)
  clearPreviews()
})
</script>

<template>
  <header class="sticky top-0 z-10 flex items-center gap-2 border-b bg-background py-2 pl-2 pr-28">
    <Button variant="ghost" size="icon" class="size-11 shrink-0" :disabled="state === 'uploading'" :aria-label="t('capture.backToList')" @click="emit('back')">
      <ChevronLeft class="size-5" />
    </Button>
    <h1 class="truncate text-title">{{ t('capture.stack.title') }}</h1>
  </header>

  <div class="flex-1 space-y-4 p-4 text-center">
    <p v-if="state === 'pick'" class="py-10 text-callout text-muted-foreground">{{ t('capture.stack.entryHint') }}</p>
    <div v-else-if="state === 'sorting'" class="flex justify-center py-10"><Spinner class="size-6" /></div>
    <template v-else-if="state === 'ready'">
      <p class="text-headline">{{ t('capture.stack.selected', { count: files.length }) }}</p>
      <p v-if="tooMany" class="text-callout text-destructive" role="alert">{{ t('capture.stack.tooMany', { limit: MAX_PHOTOS }) }}</p>
      <div class="grid grid-cols-2 gap-3">
        <figure v-for="(url, index) in previews" :key="url" class="space-y-1">
          <img :src="url" alt="" class="aspect-3/4 w-full rounded-xl border bg-muted object-contain">
          <figcaption class="text-footnote text-muted-foreground">{{ t(index === 0 ? 'capture.stack.first' : 'capture.stack.last') }}</figcaption>
        </figure>
      </div>
    </template>
    <div v-else-if="state === 'uploading' || state === 'failed'" class="space-y-3 py-10" role="status">
      <p class="text-headline">{{ t('capture.stack.uploading', progress) }}</p>
      <Progress :model-value="progress.total ? (progress.done / progress.total) * 100 : 0" />
      <p v-if="state === 'failed'" class="text-callout text-destructive">{{ error }}</p>
    </div>
    <div v-else class="space-y-3 py-10">
      <StatusGlyph kind="done" :size="28" class="mx-auto" />
      <p class="text-headline">{{ t('capture.stack.done', { count: progress.total }) }}</p>
      <p class="text-callout text-muted-foreground">{{ t('capture.stack.deleteReminder') }}</p>
    </div>
  </div>

  <footer class="sticky bottom-0 space-y-2 border-t bg-background p-4 pb-[max(1rem,env(safe-area-inset-bottom))]">
    <Button v-if="state === 'ready'" shape="rect" size="lg" class="h-12 w-full" :disabled="tooMany" @click="start">
      {{ t('capture.stack.start') }}
    </Button>
    <Button v-if="state === 'failed'" shape="rect" size="lg" class="h-12 w-full" @click="upload">{{ t('capture.retry') }}</Button>
    <Button
      v-if="state === 'pick' || state === 'ready'"
      as="label"
      :variant="state === 'ready' ? 'outline' : 'default'"
      shape="rect"
      size="lg"
      class="h-12 w-full"
    >
      <ImageIcon class="size-5" />{{ t(state === 'ready' ? 'capture.stack.again' : 'capture.stack.pick') }}
      <input type="file" accept="image/*" multiple class="sr-only" @change="onFiles">
    </Button>
    <Button v-if="state === 'done'" shape="rect" size="lg" class="h-12 w-full" @click="emit('back')">{{ t('capture.backToList') }}</Button>
  </footer>
</template>
