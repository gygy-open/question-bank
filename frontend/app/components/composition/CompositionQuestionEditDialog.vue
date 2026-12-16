<script setup lang="ts">
import { Spinner } from '@/components/ui/spinner'
// 稿件内编辑题目：三种保存方式——只改本稿 / 同步到题库 / 另存为新题。
// 本组件只负责编辑与题库侧写入（B/C）；稿件侧的落库由页面根据 emit 结果完成。
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Save } from '@lucide/vue'
import type { Question } from '@/types'
import type { CompositionScope, QuestionContentSnapshot } from '@/types/composition'
import { Dialog, DialogScrollContent, DialogTitle } from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Input } from '@/components/ui/input'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import QuestionDraftEditor from '@/components/QuestionDraftEditor.vue'
import RichContent from '@/components/rich-editor/RichContent.vue'
import AnswerDisplay from '@/components/AnswerDisplay.vue'
import DuplicateConfirmDialog from '@/components/dedup/DuplicateConfirmDialog.vue'
import { type DuplicateCandidate, duplicateCandidatesFromError } from '@/lib/questionDedup'
import { getApiErrorDetail } from '@/lib/apiErrors'
import {
  type QuestionDraft,
  buildQuestionPayload,
  dbQuestionToDraft,
  hasOptionPool,
  validateQuestionDraft,
} from '@/lib/questionModel'

export type QuestionEditSaveMode = 'local' | 'bank' | 'new'

const props = defineProps<{
  open: boolean
  /** 题目自身题库未知时的回退（稿件主题库或当前题库）；题库题目加载后以其 subject_id 为准。 */
  subjectId: number | null
  compositionScope: CompositionScope
  questionId: number
  /** 编辑起点：默认节点当前副本；冲突框“重新编辑”时为题库最新内容。 */
  snapshot: QuestionContentSnapshot
  /** 材料题小题：另存为新题需改动材料结构，暂不支持。 */
  groupMember?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:open', value: boolean): void
  (e: 'save-local', content: QuestionContentSnapshot): void
  (e: 'saved-to-bank'): void
  (e: 'saved-as-new', question: Question): void
}>()

const { t } = useI18n()
const { $api } = useNuxtApp()

const mode = ref<QuestionEditSaveMode>('local')
const draft = ref<QuestionDraft | null>(null)
const bankQuestion = ref<Question | null>(null)
const bankLoading = ref(false)
const submitting = ref(false)
const confirmDuplicates = ref<DuplicateCandidate[]>([])
const confirmDuplicatesOpen = ref(false)

function draftFromSnapshot(snapshot: QuestionContentSnapshot, base: Partial<Question> | null): QuestionDraft {
  // 跨题库组稿：写回或另存必须留在题目原题库，不能被稿件主题库覆盖。
  const subjectId = base?.subject_id ?? props.subjectId ?? undefined
  return dbQuestionToDraft(
    {
      ...(base ?? {}),
      q_type: snapshot.q_type,
      content: snapshot.content,
      options: snapshot.options ?? [],
      answer: snapshot.answer,
      thinking: snapshot.thinking,
      analysis: snapshot.analysis,
      summary: snapshot.summary,
      difficulty: snapshot.difficulty,
      source: snapshot.source ?? '',
      subject_id: subjectId,
    } as Partial<Question>,
    { subjectId },
  )
}

async function init() {
  mode.value = 'local'
  bankQuestion.value = null
  draft.value = draftFromSnapshot(props.snapshot, null)
  bankLoading.value = true
  try {
    const question = await $api<Question>(`/questions/${props.questionId}`)
    bankQuestion.value = question
    // 用题库题目补齐元数据（标签/知识点/状态/可见性），内容仍以编辑起点为准。
    if (draft.value) {
      const edited = draft.value
      draft.value = { ...draftFromSnapshot(props.snapshot, question), ...pickContent(edited) }
    }
  } catch {
    bankQuestion.value = null
  } finally {
    bankLoading.value = false
  }
}

function pickContent(d: QuestionDraft): Partial<QuestionDraft> {
  return {
    content: d.content, options: d.options, answer: d.answer, thinking: d.thinking,
    analysis: d.analysis, summary: d.summary, difficulty: d.difficulty, source: d.source,
  }
}

watch(() => props.open, (isOpen) => { if (isOpen) init() }, { immediate: true })

const bankUnavailable = computed(() => !bankLoading.value && bankQuestion.value == null)
const bankDisabledReason = computed(() => {
  if (bankLoading.value) return t('compositionQuestionEdit.bankLoading')
  if (bankUnavailable.value) return t('compositionQuestionEdit.bankUnavailable')
  return null
})
const newDisabledReason = computed(() => {
  if (props.groupMember) return t('compositionQuestionEdit.newGroupMember')
  return bankDisabledReason.value
})

const modeHint = computed(() => {
  if (mode.value === 'bank') return t('compositionQuestionEdit.modes.bankHint')
  if (mode.value === 'new') {
    return props.compositionScope === 'shared'
      ? t('compositionQuestionEdit.modes.newHintShared')
      : t('compositionQuestionEdit.modes.newHint')
  }
  return t('compositionQuestionEdit.modes.localHint')
})

function toSnapshot(d: QuestionDraft): QuestionContentSnapshot {
  return {
    content_schema_version: props.snapshot.content_schema_version,
    q_type: props.snapshot.q_type,
    content: d.content,
    options: hasOptionPool(d.q_type) ? d.options : null,
    answer: d.answer,
    thinking: d.thinking,
    analysis: d.analysis,
    summary: d.summary,
    difficulty: d.difficulty,
    source: d.source || null,
  }
}

async function save(allowDuplicate = false) {
  const d = draft.value
  if (!d) return
  // 只改本稿按草稿标准校验；写入题库沿用原题状态的完整性要求。
  const error = validateQuestionDraft(mode.value === 'local' ? { ...d, status: 'draft' } : d)
  if (error) {
    toast.error(error)
    return
  }
  if (mode.value === 'local') {
    emit('save-local', toSnapshot(d))
    return
  }
  const original = bankQuestion.value
  if (!original) return
  submitting.value = true
  try {
    const payload = {
      ...buildQuestionPayload(d),
      ...(allowDuplicate ? { allow_duplicate: true } : {}),
    }
    if (mode.value === 'bank') {
      await $api<Question>(`/questions/${original.id}`, { method: 'PUT', body: payload })
      emit('saved-to-bank')
    } else {
      const body = {
        ...payload,
        // 共享稿件不能引用私有题；新题默认沿用原题状态。
        visibility: props.compositionScope === 'shared' ? 'public' : payload.visibility,
      }
      const created = await $api<Question>(`/questions/${original.id}/derived-questions`, {
        method: 'POST',
        body,
      })
      emit('saved-as-new', created)
    }
  } catch (err) {
    const candidates = duplicateCandidatesFromError(err)
    if (candidates) {
      confirmDuplicates.value = candidates
      confirmDuplicatesOpen.value = true
      return
    }
    toast.error(getApiErrorDetail(err, t('common.saveFailed')))
  } finally {
    submitting.value = false
  }
}

const close = () => emit('update:open', false)

// MathLive 虚拟键盘渲染在弹窗之外：点击它不应关闭弹窗。
const onInteractOutside = (event: Event) => {
  const detail = (event as CustomEvent).detail as { originalEvent?: Event } | undefined
  const target = (detail?.originalEvent?.target ?? event.target) as HTMLElement | null
  if (target?.closest?.('[class*="ML__keyboard"], [class*="MLK__"], [class*="ML__virtual-keyboard"]')) {
    event.preventDefault()
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="close">
    <DialogScrollContent
      :show-close-button="false"
      class="bg-background !my-0 !max-w-none !min-w-full !p-0 !rounded-none !border-none !shadow-none !min-h-screen lg:!h-screen lg:overflow-hidden"
      @interact-outside="onInteractOutside"
    >
      <div class="flex min-h-screen w-full flex-col bg-background lg:h-full">
        <div class="sticky top-0 z-50 flex items-center justify-between border-b border-border/50 bg-background/95 px-6 py-4 backdrop-blur lg:static">
          <DialogTitle class="text-lg">{{ t('compositionQuestionEdit.title') }}</DialogTitle>
          <div class="flex items-center gap-2">
            <Button size="sm" :disabled="submitting || !draft" @click="save()">
              <Spinner v-if="submitting" class="mr-2 h-4 w-4" />
              <Save v-else class="mr-2 h-4 w-4" />
              {{ t('compositionQuestionEdit.save') }}
            </Button>
            <Button variant="outline" size="sm" @click="close">{{ t('common.close') }}</Button>
          </div>
        </div>

        <div class="flex-1 lg:min-h-0">
          <div class="grid gap-0 lg:h-full lg:grid-cols-[minmax(0,60%)_minmax(0,40%)]">
            <section class="border-b border-border/50 px-6 py-6 lg:h-full lg:overflow-y-auto lg:border-b-0 lg:border-r">
              <div class="mx-auto max-w-3xl space-y-6">
                <div class="space-y-3 rounded-md border border-border p-4">
                  <Label>{{ t('compositionQuestionEdit.modeLabel') }}</Label>
                  <RadioGroup v-model="mode" class="grid gap-2 sm:grid-cols-3">
                    <label class="flex items-center gap-2 text-sm">
                      <RadioGroupItem value="local" />
                      {{ t('compositionQuestionEdit.modes.local') }}
                    </label>
                    <label class="flex items-center gap-2 text-sm" :class="bankDisabledReason ? 'opacity-50' : ''" :title="bankDisabledReason ?? undefined">
                      <RadioGroupItem value="bank" :disabled="!!bankDisabledReason" />
                      {{ t('compositionQuestionEdit.modes.bank') }}
                    </label>
                    <label class="flex items-center gap-2 text-sm" :class="newDisabledReason ? 'opacity-50' : ''" :title="newDisabledReason ?? undefined">
                      <RadioGroupItem value="new" :disabled="!!newDisabledReason" />
                      {{ t('compositionQuestionEdit.modes.new') }}
                    </label>
                  </RadioGroup>
                  <p class="text-xs text-muted-foreground">{{ modeHint }}</p>
                  <p v-if="bankUnavailable" class="text-xs text-muted-foreground">
                    {{ t('compositionQuestionEdit.bankUnavailable') }}
                  </p>
                </div>

                <QuestionDraftEditor v-if="draft" :model-value="draft" lock-type>
                  <template #fields>
                    <div class="space-y-2">
                      <Label>{{ t('questions.filters.source') }}</Label>
                      <Input v-model="draft.source" :placeholder="t('questionEditor.sourcePlaceholder')" />
                    </div>
                  </template>
                </QuestionDraftEditor>
                <p class="text-xs text-muted-foreground">{{ t('compositionQuestionEdit.typeLocked') }}</p>
              </div>
            </section>

            <aside class="bg-muted/20 px-6 py-6 lg:h-full lg:overflow-y-auto">
              <div v-if="draft" class="mx-auto max-w-3xl space-y-6">
                <div class="space-y-2">
                  <h3 class="text-sm font-semibold text-muted-foreground">{{ t('questionEditor.preview.content') }}</h3>
                  <div class="rounded border border-border bg-background p-4">
                    <RichContent :content="draft.content" :empty-text="t('questionItem.emptyContent')" />
                  </div>
                </div>
                <div v-if="hasOptionPool(draft.q_type) && draft.options.length > 0" class="space-y-2">
                  <h3 class="text-sm font-semibold text-muted-foreground">{{ t('questionEditor.preview.options') }}</h3>
                  <div class="space-y-2 rounded border border-border bg-background p-4">
                    <div v-for="opt in draft.options" :key="opt.id" class="flex gap-2">
                      <span class="shrink-0 font-bold text-muted-foreground">{{ opt.label }}.</span>
                      <RichContent :content="opt.content" class="flex-1 [&_.prose]:my-0" />
                    </div>
                  </div>
                </div>
                <div class="space-y-2">
                  <h3 class="text-sm font-semibold text-muted-foreground">{{ t('questionItem.answer') }}</h3>
                  <div class="rounded border border-border bg-background p-4">
                    <AnswerDisplay :answer="draft.answer" :options="draft.options" :empty-text="t('questionEditor.preview.notFilled')" />
                  </div>
                </div>
              </div>
            </aside>
          </div>
        </div>
      </div>
    </DialogScrollContent>
  </Dialog>
  <DuplicateConfirmDialog
    v-model:open="confirmDuplicatesOpen"
    :candidates="confirmDuplicates"
    @confirm="save(true)"
  />
</template>
