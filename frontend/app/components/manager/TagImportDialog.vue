<script setup lang="ts">
import { Spinner } from '@/components/ui/spinner'
import { ref, watch } from 'vue'
import {
  Upload, Download, FileSpreadsheet, FileCheck, X,
  CheckCircle2, XCircle, Copy, BookOpen,} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from '@/components/ui/dialog'
import { Card, CardContent } from '@/components/ui/card'
import { Alert, AlertTitle, AlertDescription } from '@/components/ui/alert'
import { Label } from '@/components/ui/label'
import { toast } from 'vue-sonner'
import type { TagImportResult } from '@/types'

const props = defineProps<{
  open: boolean
  subjectId: number | null
}>()

const emit = defineEmits<{
  (e: 'update:open', value: boolean): void
  (e: 'imported'): void
}>()

const { t } = useI18n()
const { $api } = useNuxtApp()

type Step = 'upload' | 'importing' | 'result'
const step = ref<Step>('upload')
const selectedFile = ref<File | null>(null)
const isDragging = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
const result = ref<TagImportResult | null>(null)

watch(() => props.open, (isOpen) => {
  if (isOpen) {
    step.value = 'upload'
    selectedFile.value = null
    result.value = null
  }
})

const close = () => emit('update:open', false)

const formatFileSize = (bytes: number): string => {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

const validateAndSet = (f: File): boolean => {
  if (!f.name.toLowerCase().endsWith('.xlsx')) {
    toast.error(t('importDialog.invalidFormat'))
    return false
  }
  if (f.size > 5 * 1024 * 1024) {
    toast.error(t('importDialog.fileTooLarge'))
    return false
  }
  selectedFile.value = f
  return true
}

const handleFileChange = (e: Event) => {
  const target = e.target as HTMLInputElement
  const file = target.files?.[0]
  if (file) {
    validateAndSet(file)
  }
}

const handleDrop = (e: DragEvent) => {
  isDragging.value = false
  const f = e.dataTransfer?.files?.[0]
  if (f) validateAndSet(f)
}

const triggerFileInput = () => fileInput.value?.click()
const clearFile = () => { selectedFile.value = null }

const downloadTemplate = async () => {
  try {
    const blob = await $api('/tags/import-template', { responseType: 'blob' })
    const url = window.URL.createObjectURL(blob as Blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'tags_template.xlsx'
    a.click()
    window.URL.revokeObjectURL(url)
  } catch (e: any) {
    toast.error(t('importDialog.downloadTemplateFailed', { error: e.data?.detail || e.message }))
  }
}

const runImport = async () => {
  if (!selectedFile.value || !props.subjectId) return
  step.value = 'importing'
  const formData = new FormData()
  formData.append('file', selectedFile.value)
  try {
    result.value = await $api<TagImportResult>('/tags/import', {
      method: 'POST',
      query: { subject_id: props.subjectId },
      body: formData,
    })
    step.value = 'result'
    if (result.value.created > 0) {
      emit('imported')
    }
  } catch (e: any) {
    result.value = {
      status: 'failed', created: 0, failed: 0, skipped: 0, total: 0,
      errors: [{ row: 0, message: e.data?.detail || e.message || t('importDialog.importFailed') }],
    }
    step.value = 'result'
  }
}

const copyErrors = () => {
  if (!result.value) return
  const text = result.value.errors.map(err => t('importDialog.errorLine', { row: err.row, message: err.message })).join('\n')
  navigator.clipboard.writeText(text)
  toast.success(t('importDialog.errorsCopied'))
}

const backToUpload = () => { step.value = 'upload' }
</script>

<template>
  <Dialog :open="open" @update:open="emit('update:open', $event)">
    <DialogContent class="w-[95vw] sm:max-w-[640px] max-h-[90vh] overflow-y-auto">
      <!-- ===== Step 1: Upload ===== -->
      <template v-if="step === 'upload'">
        <DialogHeader>
          <DialogTitle>{{ t('tagImport.title') }}</DialogTitle>
          <DialogDescription>{{ t('tagImport.description') }}</DialogDescription>
        </DialogHeader>

        <Alert>
          <BookOpen class="h-4 w-4" />
          <AlertTitle>{{ t('importDialog.instructions') }}</AlertTitle>
          <AlertDescription>
            <ol class="list-decimal list-inside space-y-0.5 text-sm">
              <li>{{ t('importDialog.stepDownload') }}</li>
              <li>{{ t('tagImport.steps.fill', { name: t('tagImport.columns.name'), category: t('tagImport.columns.category'), color: t('tagImport.columns.color') }) }}</li>
              <li>{{ t('tagImport.steps.upload', { name: '名称' }) }}</li>
            </ol>
          </AlertDescription>
        </Alert>

        <div class="space-y-4">
          <div>
            <Label class="text-sm font-medium">{{ t('importDialog.sectionTemplate') }}</Label>
            <Card class="mt-2 bg-muted/30">
              <CardContent class="pt-4">
                <div class="flex items-start gap-3">
                  <FileSpreadsheet class="w-9 h-9 text-success shrink-0" />
                  <div class="flex-1 text-sm">
                    <p class="font-medium">tags_template.xlsx</p>
                    <p class="text-muted-foreground mt-1">{{ t('tagImport.templateColumns', { name: '名称', category: '分类', color: '颜色' }) }}</p>
                  </div>
                </div>
                <Button shape="rect" variant="outline" class="mt-3 w-full" @click="downloadTemplate">
                  <Download class="w-4 h-4 mr-2" />{{ t('importDialog.downloadTemplate') }}
                </Button>
              </CardContent>
            </Card>
          </div>

          <div>
            <Label class="text-sm font-medium">{{ t('importDialog.sectionUpload') }}</Label>
            <div
              class="mt-2 border-2 border-dashed rounded-lg p-6 text-center cursor-pointer transition-colors"
              :class="isDragging ? 'border-primary bg-primary/5' : 'hover:border-primary/50'"
              role="button"
              tabindex="0"
              @click="triggerFileInput"
              @keydown.enter="triggerFileInput"
              @dragover.prevent="isDragging = true"
              @dragleave.prevent="isDragging = false"
              @drop.prevent="handleDrop"
            >
              <Upload class="w-7 h-7 mx-auto text-muted-foreground mb-2" />
              <p class="text-sm font-medium">{{ t('importDialog.dropHint') }}</p>
              <p class="text-xs text-muted-foreground mt-1">{{ t('importDialog.formatHint') }}</p>
              <input ref="fileInput" type="file" accept=".xlsx" class="hidden" @change="handleFileChange" />
            </div>

            <div v-if="selectedFile" class="mt-3 flex items-center gap-2 p-3 bg-muted rounded-md">
              <FileCheck class="w-4 h-4 text-success shrink-0" />
              <div class="flex-1 min-w-0">
                <p class="text-sm font-medium truncate">{{ selectedFile.name }}</p>
                <p class="text-xs text-muted-foreground">{{ formatFileSize(selectedFile.size) }}</p>
              </div>
              <Button variant="ghost" size="sm" @click="clearFile"><X class="w-4 h-4" /></Button>
            </div>
          </div>
        </div>

        <DialogFooter class="flex-col sm:flex-row gap-2">
          <Button variant="outline" @click="close">{{ t('common.cancel') }}</Button>
          <Button :disabled="!selectedFile || !subjectId" @click="runImport">{{ t('importDialog.start') }}</Button>
        </DialogFooter>
      </template>

      <!-- ===== Step 2: Importing ===== -->
      <template v-else-if="step === 'importing'">
        <DialogHeader>
          <DialogTitle>{{ t('tagImport.title') }}</DialogTitle>
          <DialogDescription>{{ t('importDialog.processing') }}</DialogDescription>
        </DialogHeader>
        <div class="flex flex-col items-center justify-center py-12 gap-3">
          <Spinner class="w-8 h-8 text-tint" />
          <p class="text-sm text-muted-foreground">{{ t('tagImport.importing') }}</p>
        </div>
      </template>

      <!-- ===== Step 3: Result ===== -->
      <template v-else>
        <DialogHeader>
          <DialogTitle>{{ t('importDialog.resultTitle') }}</DialogTitle>
          <DialogDescription>
            {{ t('tagImport.resultSummary', { total: result?.total ?? 0, created: result?.created ?? 0, skipped: result?.skipped ?? 0 }) }}
          </DialogDescription>
        </DialogHeader>

        <div class="space-y-4">
          <div class="flex items-center gap-3">
            <CheckCircle2 v-if="result?.status === 'success'" class="w-8 h-8 text-success" />
            <XCircle v-else class="w-8 h-8 text-destructive" />
            <div class="text-sm">
              <p class="font-medium">
                {{ result?.status === 'success' ? t('tagImport.status.success') : t('tagImport.status.failed') }}
              </p>
              <p class="text-muted-foreground">
                <template v-if="result?.status === 'success'">
                  {{ t('tagImport.createdCount', { count: result?.created ?? 0 }) }}<template v-if="(result?.skipped ?? 0) > 0">{{ t('tagImport.skippedSuffix', { count: result?.skipped }) }}</template>
                </template>
                <template v-else>{{ t('tagImport.fixAndRetry') }}</template>
              </p>
            </div>
          </div>

          <div v-if="result?.errors?.length" class="border rounded-md">
            <div class="flex items-center justify-between px-3 py-2 border-b bg-muted/40">
              <span class="text-sm font-medium">{{ t('tagImport.errorDetails', { count: result.errors.length }) }}</span>
              <Button variant="ghost" size="sm" @click="copyErrors">
                <Copy class="w-4 h-4 mr-1" />{{ t('common.copy') }}
              </Button>
            </div>
            <div class="max-h-60 overflow-y-auto divide-y">
              <div v-for="(err, i) in result.errors" :key="i" class="flex gap-3 px-3 py-2 text-sm">
                <span class="text-muted-foreground shrink-0">{{ err.row > 0 ? t('importDialog.rowLabel', { row: err.row }) : t('importDialog.fileLabel') }}</span>
                <span class="text-destructive">{{ err.message }}</span>
              </div>
            </div>
          </div>
        </div>

        <DialogFooter class="flex-col sm:flex-row gap-2">
          <Button variant="outline" @click="backToUpload">{{ t('importDialog.continue') }}</Button>
          <Button @click="close">{{ t('common.done') }}</Button>
        </DialogFooter>
      </template>
    </DialogContent>
  </Dialog>
</template>
