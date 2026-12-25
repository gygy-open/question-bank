<script setup lang="ts">
// 把作业里的一道题存进题库:在原件上框出题目,由 AI 识别、自己录入,或直接选题库里已有的题。
// 存好后与作业关联,做错的学生可以一并记进错题本。
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ImagePlus, Library, PenLine, ScanText } from '@lucide/vue'
import { toast } from 'vue-sonner'
import CropImage from '~/components/assessments/CropImage.vue'
import QuestionPicker from '~/components/composition/QuestionPicker.vue'
import PageHeader from '~/components/PageHeader.vue'
import QuestionEditor from '~/components/QuestionEditor.vue'
import RichContent from '~/components/rich-editor/RichContent.vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import { ATTACHMENT_ACCEPT, useHomeworkAttachments } from '@/composables/useHomeworkAttachments'
import { formatDestination } from '@/lib/aiDestinations'
import { getApiErrorDetail } from '@/lib/apiErrors'
import { attachmentContentUrl, cropImage, isMarkedHomework, questionLabel, type CropArea } from '@/lib/homework'
import { statusLine } from '@/lib/importTasks'
import { createEmptyDraft, type QuestionDraft } from '@/lib/questionModel'
import type { KnowledgePoint, Question } from '@/types'
import type { SessionDetail } from '@/types/assessment'

definePageMeta({ documentLayout: true, keepalive: false })

/** 排队超过这么久还没开始,提示后台服务可能没有运行。 */
const STALLED_MS = 60_000

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const sessionId = Number(route.params.id)
const itemId = Number(route.params.itemId)

const api = useAssessments()
const homework = useHomework()
const { canManageOwner, ensureTeams } = useTeachingSpace()
const { subjects, currentSubjectId, init: initSubjects } = useSubjectContext()
const { effective, refresh: refreshDestinations } = useAiDestinations()
const { attachments, loading: attachmentsLoading, failed: attachmentsFailed, uploading, load: loadAttachments, upload } =
  useHomeworkAttachments(() => sessionId)
const recognition = useQuestionRecognition()
const { data: knowledgePoints } = useAPI<KnowledgePoint[]>('/knowledge-points', { query: { limit: -1 } })

const session = ref<SessionDetail | null>(null)
const loadFailed = ref(false)
const missedCount = ref(0)
const taggedKnowledgePoints = ref<{ id: number; subjectId: number }[]>([])

const index = computed(() => session.value?.items.findIndex((i) => i.id === itemId) ?? -1)
const label = computed(() => (index.value >= 0 ? questionLabel(session.value!.items[index.value]!, index.value) : ''))
const heading = computed(() => t('homework.save.title', { label: label.value }))
const parents = computed(() => [
  { label: session.value?.name ?? t('assessmentSession.defaultTitle'), to: `/assessments/sessions/${sessionId}` },
])

// region 加载

async function load() {
  loadFailed.value = false
  try {
    const [detail, stats, kps] = await Promise.all([
      api.getSession(sessionId),
      api.getItemStatistics(sessionId),
      api.getKnowledgePointStatistics(sessionId),
      ensureTeams(),
      initSubjects(),
      loadAttachments(),
      refreshDestinations(),
    ])
    const item = detail.items.find((i) => i.id === itemId)
    if (!item || !isMarkedHomework(detail.items) || !canManageOwner(detail)) {
      loadFailed.value = true
      return
    }
    const stat = stats.items.find((i) => i.item_id === itemId)
    missedCount.value = stat ? stat.graded_count - stat.full_marks_count : 0
    taggedKnowledgePoints.value = kps.knowledge_points
      .filter((kp) => kp.item_ids.includes(itemId))
      .map((kp) => ({ id: kp.knowledge_point_id, subjectId: kp.subject_id }))
    subjectId.value = String(taggedKnowledgePoints.value[0]?.subjectId ?? currentSubjectId.value ?? subjects.value[0]?.id ?? '')
    session.value = detail
  } catch {
    loadFailed.value = true
  }
}
onMounted(load)

// endregion

// region 选原件与框选

const pageIndex = ref(0)
const area = ref<CropArea | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const currentPage = computed(() => attachments.value[pageIndex.value] ?? null)

function showPage(next: number) {
  pageIndex.value = next
  area.value = null
}

async function onUpload(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  const first = attachments.value.length
  if ((await upload(files)).length) showPage(first)
}

// endregion

// region 识别、录入或选题

const subjectId = ref('')
const solve = ref(true)
const recordMistakes = ref(true)
const pickerOpen = ref(false)
const draft = ref<QuestionDraft | null>(null)
const candidates = ref<QuestionDraft[]>([])
const problem = ref('')
/** 截下的题目图片,编辑时放在旁边对照。 */
const reference = ref<string | null>(null)
const now = ref(Date.now())
const clock = setInterval(() => { now.value = Date.now() }, 5000)

const vision = computed(() => effective.value?.vision ?? null)
const stalled = computed(() =>
  recognition.busy.value && recognition.task.value?.status === 'pending'
  && !recognition.task.value.queue_ahead && now.value - recognition.startedAt.value > STALLED_MS,
)

function setReference(blob: Blob | null) {
  if (reference.value) URL.revokeObjectURL(reference.value)
  reference.value = blob && URL.createObjectURL(blob)
}
onBeforeUnmount(() => {
  clearInterval(clock)
  setReference(null)
})

/** 补上出处与作业里标过的知识点,省得再填一遍。 */
function openEditor(source: QuestionDraft) {
  const subject = Number(subjectId.value)
  const tagged = taggedKnowledgePoints.value.filter((kp) => kp.subjectId === subject).map((kp) => kp.id)
  draft.value = {
    ...source,
    subject_id: subject,
    source: source.source || t('homework.save.source', { name: session.value!.name, label: label.value }),
    knowledge_point_ids: source.knowledge_point_ids.length ? source.knowledge_point_ids : tagged,
  }
  candidates.value = []
}

async function captureReference(): Promise<Blob | null> {
  if (!currentPage.value) return null
  const blob = await cropImage(attachmentContentUrl(sessionId, currentPage.value.id), area.value)
  setReference(blob)
  return blob
}

async function recognize() {
  problem.value = ''
  candidates.value = []
  try {
    const image = await captureReference()
    if (!image) return
    const drafts = await recognition.recognize(image, { subjectId: Number(subjectId.value), solve: solve.value })
    if (!drafts) {
      const task = recognition.task.value
      if (task) {
        const line = statusLine(task)
        problem.value = t(line.key, line.params ?? {})
      }
      return
    }
    if (drafts.length === 0) problem.value = t('homework.save.nothingFound')
    else if (drafts.length === 1) openEditor(drafts[0]!)
    else candidates.value = drafts
  } catch (error) {
    problem.value = getApiErrorDetail(error, t('homework.save.recognizeFailed'))
  }
}

async function enterManually() {
  // 对照图只是辅助,截取失败不影响录入
  await captureReference().catch(() => null)
  openEditor(createEmptyDraft({ subjectId: Number(subjectId.value) }))
}

function backToPick() {
  draft.value = null
}

// endregion

// region 关联

/** 题目已经存好但关联失败时保留,可直接重试,避免重复建题。 */
const unlinkedId = ref<number | null>(null)
const linking = ref(false)

async function link(questionId: number) {
  linking.value = true
  try {
    const { mistake_student_count: count } = await homework.linkQuestion(sessionId, itemId, questionId, recordMistakes.value)
    unlinkedId.value = null
    toast.success(count ? t('homework.save.doneWithMistakes', { count }) : t('homework.save.done'))
    await router.replace(`/assessments/sessions/${sessionId}?tab=statistics`)
  } catch (error) {
    unlinkedId.value = questionId
    draft.value = null
    toast.error(getApiErrorDetail(error, t('homework.save.linkFailed')))
  } finally {
    linking.value = false
  }
}

function onPicked(questions: Question[]) {
  if (questions[0]) void link(questions[0].id)
}

// endregion
</script>

<template>
  <QuestionEditor
    v-if="draft"
    mode="create"
    :initial-draft="draft"
    :heading="heading"
    :parents="parents"
    :knowledge-points="knowledgePoints ?? []"
    :subjects="subjects"
    :auto-fill-subject-id="Number(subjectId)"
    @success="(question) => link(question.id)"
  >
    <template #actions>
      <Button variant="outline" @click="backToPick">{{ t('homework.save.pickAgain') }}</Button>
    </template>
    <template v-if="reference" #reference>
      <div class="space-y-2">
        <h3 class="text-sm font-semibold text-muted-foreground">{{ t('homework.save.reference') }}</h3>
        <img :src="reference" :alt="t('homework.save.reference')" class="w-full rounded border">
      </div>
    </template>
  </QuestionEditor>

  <div v-else class="flex flex-1 flex-col lg:min-h-0">
    <PageHeader :title="heading" :breadcrumbs="parents" />

    <div v-if="loadFailed" class="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
      <StatusGlyph kind="attention" :size="24" />
      <p class="text-callout text-muted-foreground">{{ t('assessmentSession.loadFailed') }}</p>
      <Button variant="outline" size="sm" @click="load">{{ t('assessmentSession.retry') }}</Button>
    </div>
    <div v-else-if="!session" class="flex flex-1 items-center justify-center"><Spinner class="size-6" /></div>

    <div v-else class="flex flex-1 flex-col lg:min-h-0 lg:flex-row lg:overflow-hidden">
      <!-- 原件 -->
      <section class="flex min-w-0 flex-1 flex-col bg-muted/40 lg:min-h-0" :aria-label="t('homework.originals.title')">
        <div class="flex shrink-0 items-center gap-2 border-b border-border/60 bg-background px-3 py-1.5">
          <div class="qb-scroll flex min-w-0 flex-1 gap-1 overflow-x-auto">
            <Button
              v-for="(page, i) in attachments"
              :key="page.id"
              size="sm"
              :variant="i === pageIndex ? 'secondary' : 'ghost'"
              :aria-pressed="i === pageIndex"
              :title="page.filename"
              @click="showPage(i)"
            >{{ t('homework.originals.page', { index: i + 1 }) }}</Button>
          </div>
          <Button size="sm" variant="outline" :disabled="uploading" @click="fileInput?.click()">
            <Spinner v-if="uploading" /><ImagePlus v-else class="size-4" />{{ t('homework.originals.add') }}
          </Button>
          <input ref="fileInput" type="file" :accept="ATTACHMENT_ACCEPT" multiple class="hidden" @change="onUpload">
        </div>
        <div class="qb-scroll min-h-0 flex-1 overflow-y-auto p-4">
          <div v-if="attachmentsLoading" class="flex justify-center py-16"><Spinner class="size-5" /></div>
          <p v-else-if="attachmentsFailed" class="py-16 text-center text-callout text-muted-foreground">
            {{ t('homework.originals.loadFailed') }}<Button variant="link" size="sm" @click="loadAttachments">{{ t('homework.retry') }}</Button>
          </p>
          <div v-else-if="!currentPage" class="mx-auto flex max-w-sm flex-col items-center gap-3 py-16 text-center">
            <p class="text-headline">{{ t('homework.save.emptyTitle') }}</p>
            <p class="text-callout text-muted-foreground">{{ t('homework.save.emptyHint') }}</p>
          </div>
          <CropImage
            v-else
            v-model="area"
            class="mx-auto max-w-3xl"
            :src="attachmentContentUrl(sessionId, currentPage.id)"
            :alt="t('homework.originals.page', { index: pageIndex + 1 })"
            :disabled="recognition.busy.value"
          />
        </div>
      </section>

      <!-- 怎么存 -->
      <section class="qb-scroll w-full shrink-0 space-y-5 overflow-y-auto border-l border-border/60 p-4 lg:w-96">
        <div v-if="unlinkedId" class="space-y-2 rounded-xl bg-warning-soft px-4 py-3 text-callout text-warning-soft-foreground" role="alert">
          <p>{{ t('homework.save.unlinked') }}</p>
          <Button size="sm" variant="outline" :disabled="linking" @click="link(unlinkedId)">{{ t('homework.retry') }}</Button>
        </div>

        <div class="space-y-2">
          <Label for="save-subject">{{ t('homework.save.subject') }}</Label>
          <Select v-model="subjectId" :disabled="recognition.busy.value">
            <SelectTrigger id="save-subject" class="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem v-for="s in subjects" :key="s.id" :value="String(s.id)">{{ s.name }}</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <label class="flex cursor-pointer items-start gap-2">
          <Checkbox :model-value="recordMistakes" class="mt-0.5" @update:model-value="(v) => { recordMistakes = v === true }" />
          <span>
            <span class="block text-callout">{{ t('homework.save.recordMistakes') }}</span>
            <span class="block text-footnote text-muted-foreground">{{ t('homework.save.recordMistakesHint', { count: missedCount }) }}</span>
          </span>
        </label>

        <div class="space-y-3 border-t border-border/60 pt-4">
          <template v-if="currentPage">
            <p class="text-callout" aria-live="polite">{{ area ? t('homework.save.selected') : t('homework.save.selectHint', { label }) }}</p>
            <div class="flex items-center justify-between gap-3">
              <Label for="save-solve" class="text-callout font-normal">{{ t('homework.save.solve') }}</Label>
              <Switch id="save-solve" v-model="solve" :disabled="recognition.busy.value" />
            </div>
            <div v-if="recognition.busy.value" class="space-y-2 rounded-xl border px-4 py-3" role="status">
              <p class="flex items-center gap-2 text-callout"><Spinner />{{ recognition.task.value ? t(statusLine(recognition.task.value).key, statusLine(recognition.task.value).params ?? {}) : t('homework.save.sending') }}</p>
              <p v-if="stalled" class="text-footnote text-warning-soft-foreground">{{ t('homework.save.stalled') }}</p>
              <Button size="sm" variant="outline" @click="recognition.cancel()">{{ t('common.cancel') }}</Button>
            </div>
            <template v-else>
              <Button shape="rect" class="w-full" :disabled="!vision || !subjectId || linking" @click="recognize">
                <ScanText class="size-4" />{{ t(area ? 'homework.save.recognizeArea' : 'homework.save.recognizePage') }}
              </Button>
              <p class="text-footnote text-muted-foreground">
                {{ vision ? t('homework.save.destination', { destination: formatDestination(vision) }) : t('homework.save.noModel') }}
              </p>
            </template>
          </template>
          <p v-if="problem" class="rounded-xl bg-warning-soft px-4 py-3 text-callout text-warning-soft-foreground" role="alert">{{ problem }}</p>
          <div v-if="candidates.length" class="space-y-2">
            <p class="text-callout">{{ t('homework.save.choose', { count: candidates.length }) }}</p>
            <button
              v-for="(candidate, i) in candidates"
              :key="i"
              type="button"
              class="block max-h-28 w-full overflow-hidden rounded-xl border px-3 py-2 text-left hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              @click="openEditor(candidate)"
            ><RichContent :content="candidate.content" /></button>
          </div>
          <Button shape="rect" variant="outline" class="w-full" :disabled="recognition.busy.value || !subjectId || linking" @click="enterManually">
            <PenLine class="size-4" />{{ t('homework.save.manual') }}
          </Button>
          <Button shape="rect" variant="outline" class="w-full" :disabled="recognition.busy.value || linking" @click="pickerOpen = true">
            <Spinner v-if="linking" /><Library v-else class="size-4" />{{ t('homework.save.fromBank') }}
          </Button>
        </div>
      </section>
    </div>

    <QuestionPicker
      v-model:open="pickerOpen"
      :subject-id="subjectId ? Number(subjectId) : null"
      :single="{ title: t('homework.save.pickTitle'), description: t('homework.save.pickHint', { label }), confirm: t('homework.save.pickConfirm') }"
      @select="onPicked"
    />
  </div>
</template>
