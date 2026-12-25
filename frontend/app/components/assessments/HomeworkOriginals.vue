<script setup lang="ts">
// 概览里的“题目照片或文件”:练习册照片或 PDF,批改时可以对照,也可以从中挑题存进题库。
import { onActivated, onMounted, ref } from 'vue'
import { ImagePlus, Trash2 } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { ATTACHMENT_ACCEPT, useHomeworkAttachments } from '@/composables/useHomeworkAttachments'
import { attachmentContentUrl } from '@/lib/homework'

const props = defineProps<{ sessionId: number; editable: boolean }>()
const { t } = useI18n()
const { attachments, loading, failed, uploading, load, upload, remove } = useHomeworkAttachments(() => props.sessionId)
const input = ref<HTMLInputElement | null>(null)

onMounted(load)
onActivated(() => { if (!loading.value) void load() })

async function onSelect(event: Event) {
  const target = event.target as HTMLInputElement
  const files = Array.from(target.files ?? [])
  target.value = ''
  await upload(files)
}
</script>

<template>
  <section class="rounded-xl border p-4">
    <div class="flex items-start justify-between gap-3">
      <div>
        <h2 class="text-headline">{{ t('homework.originals.title') }}</h2>
        <p class="text-footnote text-muted-foreground">{{ t('homework.originals.hint') }}</p>
      </div>
      <Button v-if="editable" size="sm" variant="outline" :disabled="uploading" @click="input?.click()">
        <Spinner v-if="uploading" /><ImagePlus v-else class="size-4" />{{ t('homework.originals.add') }}
      </Button>
      <input ref="input" type="file" :accept="ATTACHMENT_ACCEPT" multiple class="hidden" @change="onSelect">
    </div>
    <p v-if="failed" class="mt-3 text-callout text-muted-foreground">
      {{ t('homework.originals.loadFailed') }}<Button variant="link" size="sm" @click="load">{{ t('homework.retry') }}</Button>
    </p>
    <ul v-else-if="attachments.length" class="mt-3 flex flex-wrap gap-3">
      <li v-for="(page, index) in attachments" :key="page.id" class="group relative">
        <a :href="attachmentContentUrl(sessionId, page.id)" target="_blank" class="block overflow-hidden rounded-lg border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" :title="page.filename">
          <img :src="attachmentContentUrl(sessionId, page.id)" :alt="t('homework.originals.page', { index: index + 1 })" loading="lazy" class="h-32 w-24 object-cover object-top">
        </a>
        <Button v-if="editable" size="icon-sm" variant="secondary" class="absolute top-1 right-1" :aria-label="t('homework.originals.remove', { index: index + 1 })" @click="remove(page)">
          <Trash2 class="size-4" />
        </Button>
      </li>
    </ul>
  </section>
</template>
