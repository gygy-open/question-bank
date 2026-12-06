<script setup lang="ts">
// 本稿修改过的题目在题库也有更新时的对比框：覆盖 / 忽略更新 / 以题库最新版重新编辑。
import { ref, watch } from 'vue'
import { Loader2 } from '@lucide/vue'
import type { Question } from '@/types'
import type { QuestionContentSnapshot } from '@/types/composition'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import RichContent from '@/components/rich-editor/RichContent.vue'
import AnswerDisplay from '@/components/AnswerDisplay.vue'
import { questionContentSnapshotFromQuestion } from '@/lib/compositionDocument'

const props = defineProps<{
  open: boolean
  questionId: number
  local: QuestionContentSnapshot
  busy?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:open', value: boolean): void
  (e: 'overwrite'): void
  (e: 'ignore'): void
  (e: 're-edit', latest: QuestionContentSnapshot): void
}>()

const { t } = useI18n()
const { $api } = useNuxtApp()

const latest = ref<QuestionContentSnapshot | null>(null)
const loading = ref(false)
const failed = ref(false)

watch(
  () => props.open,
  async (isOpen) => {
    if (!isOpen) return
    latest.value = null
    failed.value = false
    loading.value = true
    try {
      latest.value = questionContentSnapshotFromQuestion(
        await $api<Question>(`/questions/${props.questionId}`),
      )
    } catch {
      failed.value = true
    } finally {
      loading.value = false
    }
  },
  { immediate: true },
)
</script>

<template>
  <Dialog :open="open" @update:open="(v: boolean) => emit('update:open', v)">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-5xl">
      <DialogHeader>
        <DialogTitle>{{ t('compositionQuestionConflict.title') }}</DialogTitle>
        <DialogDescription>{{ t('compositionQuestionConflict.description') }}</DialogDescription>
      </DialogHeader>

      <div class="grid gap-4 md:grid-cols-2">
        <section
          v-for="side in (['local', 'latest'] as const)"
          :key="side"
          class="space-y-3 rounded-md border border-border p-4"
        >
          <h3 class="text-sm font-semibold">
            {{ side === 'local' ? t('compositionQuestionConflict.local') : t('compositionQuestionConflict.latest') }}
          </h3>
          <template v-if="side === 'local' || latest">
            <template v-for="snap in [side === 'local' ? local : latest!]" :key="side">
              <RichContent :content="snap.content" :empty-text="t('questionItem.emptyContent')" />
              <div v-if="snap.options?.length" class="space-y-1">
                <div v-for="opt in snap.options" :key="opt.id" class="flex gap-2 text-sm">
                  <span class="shrink-0 font-bold text-muted-foreground">{{ opt.label }}.</span>
                  <RichContent :content="opt.content" class="flex-1 [&_.prose]:my-0" />
                </div>
              </div>
              <div class="text-sm">
                <span class="text-muted-foreground">{{ t('questionItem.answer') }}：</span>
                <AnswerDisplay :answer="snap.answer" :options="snap.options ?? []" class="inline" />
              </div>
              <div v-if="snap.analysis" class="text-sm">
                <span class="text-muted-foreground">{{ t('questionItem.analysis') }}：</span>
                <RichContent :content="snap.analysis" class="[&_.prose]:my-0" />
              </div>
            </template>
          </template>
          <div v-else-if="loading" class="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 class="h-4 w-4 animate-spin" /> {{ t('common.loading') }}
          </div>
          <p v-else-if="failed" class="text-sm text-destructive">{{ t('compositionQuestionEdit.bankUnavailable') }}</p>
        </section>
      </div>

      <DialogFooter class="flex-wrap gap-2 sm:justify-between">
        <Button variant="outline" @click="emit('update:open', false)">{{ t('common.cancel') }}</Button>
        <div class="flex flex-wrap gap-2">
          <Button variant="outline" :disabled="busy" @click="emit('ignore')">
            {{ t('compositionQuestionConflict.ignore') }}
          </Button>
          <Button variant="outline" :disabled="busy || !latest" @click="latest && emit('re-edit', latest)">
            {{ t('compositionQuestionConflict.reEdit') }}
          </Button>
          <Button variant="destructive" :disabled="busy" @click="emit('overwrite')">
            {{ t('compositionQuestionConflict.overwrite') }}
          </Button>
        </div>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
