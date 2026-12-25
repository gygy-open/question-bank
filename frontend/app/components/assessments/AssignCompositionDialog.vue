<script setup lang="ts">
// 统一布置弹窗:把评测快照 / 投放 / 受众这些底层概念翻译成教师的自然动作。
// 界面上不出现“任务”一词:动作叫“布置”,对象直接叫考试 / 作业。
//
// 题目来源有两种:题目在练习册、黑板等处(只填有几道题,之后记错题),或系统里的稿件。
//
// 三种入口共用:
// 1. “作业与考试”列表页“布置作业或考试”:先在可搜索的稿件选择器里挑一个已定稿版本;
// 2. 稿件定稿 / 版本预览页“布置”:通过 prefillVersionId 锁定该定稿;
// 3. 列表行 / 详情页“再布置给其他班级 / 学生”:通过 reassign 复用同一评测版本。
//
// 表单三步:布置为(考试 / 作业)→ 布置给谁(班级多选 / 指定学生,实时显示去重人数)
// → 名称(按“稿件名 · 班级 / 人数”自动预填)。错题本相关规则折叠在“更多设置”里。
import { computed, ref, watch } from 'vue'
import { ChevronDown, Search } from '@lucide/vue'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import SubjectKnowledgePointsField from '~/components/assessments/SubjectKnowledgePointsField.vue'
import { Checkbox } from '@/components/ui/checkbox'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { AssessmentConflictError } from '@/composables/useAssessments'
import { questionTypeDisplayLabel } from '@/lib/answerFormat'
import { getApiErrorDetail } from '@/lib/apiErrors'
import { ASSESSMENT_PURPOSES, defaultSessionName } from '@/lib/assessments'
import { formatDate, translate } from '@/lib/locale'
import { MAX_QUESTIONS, numberedLabels, parseQuestionLabels } from '@/lib/homework'
import type { CompositionTarget } from '@/composables/useCompositionTargets'
import type { CompositionVersionSummary } from '@/types/composition'
import type {
  AssessmentPurpose,
  AssessmentSessionSettingsPatch,
  AssignmentPreview,
  Classroom,
  SessionDetail,
  SpaceKey,
  Student,
} from '@/types/assessment'

/** 再布置模式所需的评测信息。 */
export interface ReassignTarget {
  assessmentId: number
  title: string
  compositionVersionId: number | null
  /** 题目不在系统里的作业:没有错题本相关设置。 */
  marked?: boolean
}

const props = defineProps<{
  space: SpaceKey
  /** 从稿件侧进入时锁定的定稿版本 id。 */
  prefillVersionId?: number | null
  /** 锁定定稿时的稿件标题,用于预填名称。 */
  prefillTitle?: string | null
  /** 非空时为“再布置”模式。 */
  reassign?: ReassignTarget | null
}>()

const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ created: [session: SessionDetail] }>()

const { t } = useI18n()
const api = useAssessments()
const compositionsApi = useCompositions()
const { loadWritableTargets } = useCompositionTargets()

// region 表单状态

const purpose = ref<AssessmentPurpose>('exam')
const audienceMode = ref<'classes' | 'students'>('classes')
const classroomIds = ref<number[]>([])
const studentIds = ref<number[]>([])
const sessionName = ref('')
/** 用户手改过名称后不再自动覆盖。 */
const sessionNameTouched = ref(false)
const submitting = ref(false)

// 更多设置(错题本规则):阈值以百分比输入
const moreOpen = ref(false)
const recordMistakes = ref(true)
const thresholdPercent = ref(100)
const includedItemKeys = ref<string[]>([])
const bulkScoreLine = ref<number | undefined>(undefined)

// endregion

// region 题目在哪

type QuestionSource = 'paper' | 'composition'

const source = ref<QuestionSource>('composition')
/** 用户自己选过后,不再随考试 / 作业切换默认值。 */
const sourceTouched = ref(false)
/** 题目不在系统里:只填有几道题,之后记谁错了哪题。 */
const isPaper = computed(() => props.reassign?.marked ?? (!versionLocked.value && source.value === 'paper'))
const questionCount = ref<number | undefined>(undefined)
const customLabels = ref(false)
const labelsText = ref('')
const knowledgePointIds = ref<number[]>([])

const parsedLabels = computed(() => parseQuestionLabels(labelsText.value))
const questionLabels = computed(() =>
  customLabels.value ? parsedLabels.value.labels : numberedLabels(Number(questionCount.value)),
)
const labelsError = computed(() => {
  if (!customLabels.value) return Number(questionCount.value) > MAX_QUESTIONS ? t('assignDialog.paper.tooMany', { max: MAX_QUESTIONS }) : ''
  const { invalid, duplicates, tooMany } = parsedLabels.value
  if (invalid.length) return t('assignDialog.paper.invalid', { list: invalid.join(', ') })
  if (duplicates.length) return t('assignDialog.paper.duplicate', { list: duplicates.join(', ') })
  return tooMany ? t('assignDialog.paper.tooMany', { max: MAX_QUESTIONS }) : ''
})

function selectSource(next: unknown) {
  source.value = next as QuestionSource
  sourceTouched.value = true
}

/** 展开自定义题号时,把已填的题数带过去接着改。 */
function customizeLabels() {
  const count = questionLabels.value.length
  labelsText.value = count > 1 ? `1-${count}` : ''
  customLabels.value = true
}

// endregion

// region 稿件定稿选择(仅非锁定、非再布置模式)

const versionLocked = computed(() => props.reassign != null || props.prefillVersionId != null)
const selectedVersionId = ref<number | null>(null)
const pickerKeyword = ref('')
const pickerLoading = ref(false)
const compositionTargets = ref<CompositionTarget[]>([])
const pickedCompositionId = ref<number | null>(null)
const versions = ref<CompositionVersionSummary[]>([])
const versionsLoading = ref(false)

async function loadCompositions() {
  pickerLoading.value = true
  try {
    compositionTargets.value = await loadWritableTargets({ keyword: pickerKeyword.value, access: 'read' })
  } catch {
    compositionTargets.value = []
  } finally {
    pickerLoading.value = false
  }
}

async function pickComposition(target: CompositionTarget) {
  pickedCompositionId.value = target.composition.id
  versionsLoading.value = true
  versions.value = []
  selectedVersionId.value = null
  try {
    const scope = target.composition.owner_type === 'team' ? 'shared' : 'personal'
    const list = await compositionsApi.listVersions(0, scope, target.composition.id)
    // 最新定稿排最前并默认选中
    versions.value = [...list].sort((a, b) => b.version_no - a.version_no)
    if (versions.value[0]) selectVersion(versions.value[0])
  } catch {
    toast.error(t('assignDialog.toast.versionsFailed'))
  } finally {
    versionsLoading.value = false
  }
}

function selectVersion(version: CompositionVersionSummary) {
  selectedVersionId.value = version.id
}

// endregion

// region 名册(班级 / 学生)与去重人数

const classrooms = ref<Classroom[]>([])
const students = ref<Student[]>([])
const studentKeyword = ref('')
const rosterLoading = ref(false)
/** 班级 id → 成员 id 列表,用于计算去重后总人数。 */
const memberCache = ref<Record<number, number[]>>({})

async function loadRoster() {
  rosterLoading.value = true
  try {
    const [rooms, page] = await Promise.all([
      api.listClassrooms(props.space),
      api.listStudents(props.space, { pageSize: 200 }),
    ])
    classrooms.value = rooms
    students.value = page.items
  } catch {
    toast.error(t('assignDialog.toast.rosterFailed'))
  } finally {
    rosterLoading.value = false
  }
}

async function ensureMembers(classroomId: number) {
  if (memberCache.value[classroomId]) return
  const members = await api.listClassroomStudents(classroomId).catch(() => [] as Student[])
  memberCache.value = { ...memberCache.value, [classroomId]: members.map((s) => s.id) }
}

function toggleClassroom(classroomId: number, checked: boolean) {
  classroomIds.value = checked
    ? [...classroomIds.value, classroomId]
    : classroomIds.value.filter((id) => id !== classroomId)
  if (checked) void ensureMembers(classroomId)
}

function toggleStudent(studentId: number, checked: boolean) {
  studentIds.value = checked
    ? [...studentIds.value, studentId]
    : studentIds.value.filter((id) => id !== studentId)
}

const filteredStudents = computed(() => {
  const q = studentKeyword.value.trim().toLowerCase()
  if (!q) return students.value
  return students.value.filter(
    (s) => s.name.toLowerCase().includes(q) || s.student_no.toLowerCase().includes(q),
  )
})

/** 实际提交的受众:按当前模式只带班级或只带学生,避免隐藏模式里的残留勾选被提交。 */
const submitClassroomIds = computed(() => (audienceMode.value === 'classes' ? classroomIds.value : []))
const submitStudentIds = computed(() => (audienceMode.value === 'students' ? studentIds.value : []))

/** 去重后总人数(班级成员按 student_id 合并)。 */
const audienceCount = computed(() => {
  const ids = new Set<number>()
  for (const cid of submitClassroomIds.value) {
    for (const sid of memberCache.value[cid] ?? []) ids.add(sid)
  }
  for (const sid of submitStudentIds.value) ids.add(sid)
  return ids.size
})

const selectedClassNames = computed(() =>
  submitClassroomIds.value
    .map((id) => classrooms.value.find((c) => c.id === id)?.name)
    .filter((name): name is string => !!name),
)

// endregion

// region 布置预览(逐题“计入错题本”)

const previewVersionId = computed(() =>
  props.reassign ? props.reassign.compositionVersionId : (props.prefillVersionId ?? selectedVersionId.value),
)
const preview = ref<AssignmentPreview | null>(null)
const previewLoading = ref(false)

/**
 * 评测标题:始终取自所选稿件,不单独让教师填写(教师只需要改下方的“名称”)。
 * 依次取:再布置的原标题 → 选中定稿的标题 → 稿件侧带入的标题 → 预览返回的稿件名。
 */
const title = computed(() =>
  (
    props.reassign?.title
    || versions.value.find((v) => v.id === selectedVersionId.value)?.title
    || props.prefillTitle
    || preview.value?.composition_title
    || ''
  ).trim(),
)

async function loadPreview(versionId: number | null) {
  preview.value = null
  includedItemKeys.value = []
  if (versionId == null) return
  previewLoading.value = true
  try {
    preview.value = await api.previewAssignment(versionId)
    includedItemKeys.value = preview.value.items.filter((it) => it.default_record_mistake).map((it) => it.item_key)
  } catch {
    preview.value = null
  } finally {
    previewLoading.value = false
  }
}

watch(previewVersionId, (id) => {
  if (open.value) void loadPreview(id)
})

function toggleItem(itemKey: string, checked: boolean) {
  includedItemKeys.value = checked
    ? [...includedItemKeys.value, itemKey]
    : includedItemKeys.value.filter((k) => k !== itemKey)
}

/** 快捷操作:把分值 ≥ N 的解答题全部取消“计入错题本”。 */
function excludeLargeFreeResponse() {
  const line = Number(bulkScoreLine.value)
  if (!preview.value || !Number.isFinite(line) || line <= 0) return
  const excluded = new Set(
    preview.value.items
      .filter((it) => it.item_type === 'free_response' && Number(it.max_score) >= line)
      .map((it) => it.item_key),
  )
  includedItemKeys.value = includedItemKeys.value.filter((k) => !excluded.has(k))
}

// endregion

// region 默认值联动

/** 单选组再次点击已选项会清空选中值;类型必选,忽略清空。 */
function selectPurpose(next: unknown) {
  if (!next) return
  purpose.value = next as AssessmentPurpose
  // 作业多数写在练习册或本子上,考试多数用系统里的稿件
  if (!sourceTouched.value) source.value = next === 'homework' ? 'paper' : 'composition'
}

// 名称按“稿件名 · 班级 / 人数”自动预填,用户手改后不再覆盖;还没选稿件时留空显示占位提示
const autoSessionName = computed(() =>
  isPaper.value && !props.reassign
    ? t('assignDialog.paper.defaultName', { date: formatDate(new Date(), { month: 'long', day: 'numeric' }) })
    : title.value
    ? defaultSessionName(title.value, selectedClassNames.value, submitStudentIds.value.length, {
        manyClasses: (first, count) => translate('assignDialog.nameManyClasses', { first, count }),
        students: (count) => translate('assignDialog.nameStudents', { count }),
      })
    : '',
)
watch(autoSessionName, (next) => {
  if (!sessionNameTouched.value) sessionName.value = next
})

// endregion

// region 打开 / 提交

function resetForm() {
  sourceTouched.value = false
  // 从列表进来多数是布置日常作业;从稿件进来多数是考试
  selectPurpose(versionLocked.value && !props.reassign?.marked ? 'exam' : 'homework')
  questionCount.value = undefined
  customLabels.value = false
  labelsText.value = ''
  knowledgePointIds.value = []
  audienceMode.value = 'classes'
  classroomIds.value = []
  studentIds.value = []
  studentKeyword.value = ''
  sessionName.value = ''
  sessionNameTouched.value = false
  moreOpen.value = false
  recordMistakes.value = true
  thresholdPercent.value = 100
  bulkScoreLine.value = undefined
  memberCache.value = {}
  selectedVersionId.value = null
  pickedCompositionId.value = null
  versions.value = []
  pickerKeyword.value = ''
  sessionName.value = autoSessionName.value
}

watch(open, (isOpen) => {
  if (!isOpen) return
  resetForm()
  void loadRoster()
  void loadPreview(previewVersionId.value)
  if (!versionLocked.value) void loadCompositions()
})

const canSubmit = computed(
  () =>
    !submitting.value &&
    submitClassroomIds.value.length + submitStudentIds.value.length > 0 &&
    (props.reassign != null
      || (isPaper.value
        ? sessionName.value.trim().length > 0 && questionLabels.value.length > 0 && !labelsError.value
        : previewVersionId.value != null && title.value.length > 0)),
)

function buildSettings(): AssessmentSessionSettingsPatch {
  const settings: AssessmentSessionSettingsPatch = {
    record_mistakes: recordMistakes.value,
    mistake_threshold: Math.min(100, Math.max(1, Number(thresholdPercent.value) || 100)) / 100,
  }
  if (preview.value) {
    const included = new Set(includedItemKeys.value)
    settings.mistake_excluded_item_keys = preview.value.items
      .map((it) => it.item_key)
      .filter((key) => !included.has(key))
  }
  return settings
}

async function submit() {
  if (!canSubmit.value) return
  submitting.value = true
  const audience = {
    purpose: purpose.value,
    classroom_ids: submitClassroomIds.value,
    student_ids: submitStudentIds.value,
    session_name: sessionName.value.trim() || null,
    ...(isPaper.value ? {} : { settings: buildSettings() }),
  }
  try {
    const created = props.reassign
      ? await api.createSession(props.reassign.assessmentId, audience)
      : await api.createAssessment({
          ...audience,
          owner: props.space,
          ...(isPaper.value
            ? {
                title: sessionName.value.trim(),
                question_labels: questionLabels.value,
                knowledge_point_ids: knowledgePointIds.value,
              }
            : { title: title.value, composition_version_id: previewVersionId.value! }),
        })
    open.value = false
    toast.success(t(`assignDialog.toast.created.${created.purpose}`))
    emit('created', created)
  } catch (e) {
    const message =
      e instanceof AssessmentConflictError && e.code
        ? translate(`apiErrors.${e.code}`)
        : getApiErrorDetail(e, t('assignDialog.toast.createFailed'))
    toast.error(message)
  } finally {
    submitting.value = false
  }
}

// endregion
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-[560px]">
      <DialogHeader>
        <DialogTitle>{{ reassign ? t('assignDialog.reassignTitle') : t('assignDialog.title') }}</DialogTitle>
        <DialogDescription>
          {{ reassign ? t('assignDialog.reassignDescription', { title: reassign.title }) : t('assignDialog.description') }}
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-5 py-1">
        <!-- 1. 布置为 -->
        <section class="space-y-2">
          <Label>{{ t('assignDialog.purpose') }}</Label>
          <ToggleGroup
            :model-value="purpose"
            type="single"
            variant="outline"
            class="w-full"
            :aria-label="t('assignDialog.purpose')"
            @update:model-value="selectPurpose"
          >
            <ToggleGroupItem v-for="p in ASSESSMENT_PURPOSES" :key="p" :value="p" class="flex-1">
              {{ t(`assessments.purpose.${p}`) }}
            </ToggleGroupItem>
          </ToggleGroup>
        </section>

        <!-- 2. 题目在哪 -->
        <section v-if="!versionLocked" class="space-y-2">
          <Label id="assign-source">{{ t('assignDialog.where.label') }}</Label>
          <RadioGroup :model-value="source" class="gap-2" aria-labelledby="assign-source" @update:model-value="selectSource">
            <label
              v-for="option in (['paper', 'composition'] as const)"
              :key="option"
              class="flex cursor-pointer items-start gap-3 rounded-xl border px-3 py-2.5"
              :class="source === option ? 'border-tint bg-tint-soft' : 'hover:bg-muted'"
            >
              <RadioGroupItem :value="option" class="mt-0.5" />
              <span>
                <span class="block text-callout font-medium">{{ t(`assignDialog.where.${option}.title`) }}</span>
                <span class="block text-footnote text-muted-foreground">{{ t(`assignDialog.where.${option}.hint`) }}</span>
              </span>
            </label>
          </RadioGroup>
        </section>

        <!-- 稿件定稿 -->
        <section v-if="!reassign && !isPaper" class="space-y-2">
          <Label>{{ t('assignDialog.source') }}</Label>
          <p v-if="versionLocked && preview" class="text-callout">
            {{ t('assignDialog.lockedVersion', { title: preview.composition_title, version: preview.version_no }) }}
          </p>
          <template v-else-if="!versionLocked">
            <div class="relative">
              <Search class="absolute left-2.5 top-2.5 size-4 text-muted-foreground" aria-hidden="true" />
              <Input
                v-model="pickerKeyword"
                class="pl-8"
                :placeholder="t('assignDialog.searchCompositions')"
                @keyup.enter="loadCompositions"
              />
            </div>
            <div class="max-h-40 overflow-y-auto rounded-md border">
              <div v-if="pickerLoading" class="flex justify-center py-4"><Spinner /></div>
              <p v-else-if="compositionTargets.length === 0" class="px-3 py-4 text-center text-footnote text-muted-foreground">
                {{ t('assignDialog.noCompositions') }}
              </p>
              <button
                v-for="target in compositionTargets"
                v-else
                :key="target.composition.id"
                type="button"
                class="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-callout hover:bg-muted"
                :class="pickedCompositionId === target.composition.id ? 'bg-selection' : ''"
                @click="pickComposition(target)"
              >
                <span class="truncate">{{ target.composition.title }}</span>
                <span class="shrink-0 text-footnote text-muted-foreground">{{ target.ownerLabel }}</span>
              </button>
            </div>
            <div v-if="pickedCompositionId" class="flex flex-wrap items-center gap-1.5">
              <Spinner v-if="versionsLoading" />
              <p v-else-if="versions.length === 0" class="text-footnote text-muted-foreground">
                {{ t('assignDialog.noVersions') }}
              </p>
              <Button
                v-for="v in versions"
                :key="v.id"
                size="sm"
                :variant="selectedVersionId === v.id ? 'default' : 'outline'"
                @click="selectVersion(v)"
              >
                v{{ v.version_no }}<span v-if="v.label" class="ml-1 text-muted-foreground">· {{ v.label }}</span>
              </Button>
            </div>
          </template>
        </section>

        <!-- 题目不在系统里:只填有几道题 -->
        <section v-if="isPaper && !reassign" class="space-y-2">
          <Label :for="customLabels ? 'assign-labels' : 'assign-count'">{{ t(customLabels ? 'assignDialog.paper.labels' : 'assignDialog.paper.count') }}</Label>
          <div v-if="!customLabels" class="flex flex-wrap items-center gap-2">
            <Input
              id="assign-count"
              v-model.number="questionCount"
              type="number"
              inputmode="numeric"
              min="1"
              :max="MAX_QUESTIONS"
              class="w-24"
              :aria-invalid="!!labelsError"
              aria-describedby="assign-questions-hint"
            />
            <Button variant="link" size="sm" @click="customizeLabels">{{ t('assignDialog.paper.customize') }}</Button>
          </div>
          <Input v-else id="assign-labels" v-model="labelsText" placeholder="1-8, 9(1), 9(2)" :aria-invalid="!!labelsError" aria-describedby="assign-questions-hint" />
          <p id="assign-questions-hint" class="text-footnote" :class="labelsError ? 'text-destructive' : 'text-muted-foreground'" aria-live="polite">
            {{ labelsError || (customLabels && questionLabels.length ? t('assignDialog.paper.total', { count: questionLabels.length }) : '') }}
          </p>
        </section>

        <!-- 3. 布置给谁 -->
        <section class="space-y-2">
          <div class="flex items-center justify-between gap-2">
            <Label>{{ t('assignDialog.audience') }}</Label>
            <ToggleGroup v-model="audienceMode" type="single" size="sm" variant="outline">
              <ToggleGroupItem value="classes">{{ t('assignDialog.byClasses') }}</ToggleGroupItem>
              <ToggleGroupItem value="students">{{ t('assignDialog.byStudents') }}</ToggleGroupItem>
            </ToggleGroup>
          </div>
          <div v-if="rosterLoading" class="flex justify-center py-4"><Spinner /></div>
          <template v-else-if="audienceMode === 'classes'">
            <p v-if="classrooms.length === 0" class="text-footnote text-muted-foreground">
              {{ t('assignDialog.noClassrooms') }}
              <NuxtLink to="/rosters" class="text-tint hover:underline" @click="open = false">{{ t('assignDialog.goRosters') }}</NuxtLink>
            </p>
            <div v-else class="flex flex-wrap gap-1.5">
              <Button
                v-for="c in classrooms"
                :key="c.id"
                size="sm"
                :variant="classroomIds.includes(c.id) ? 'default' : 'outline'"
                :aria-pressed="classroomIds.includes(c.id)"
                @click="toggleClassroom(c.id, !classroomIds.includes(c.id))"
              >
                {{ c.name }}<span class="ml-1 tabular-nums opacity-70">{{ c.member_count }}</span>
              </Button>
            </div>
          </template>
          <template v-else>
            <Input v-model="studentKeyword" :placeholder="t('assignDialog.searchStudents')" />
            <div class="max-h-44 overflow-y-auto rounded-md border">
              <p v-if="filteredStudents.length === 0" class="px-3 py-4 text-center text-footnote text-muted-foreground">
                {{ t('assignDialog.noStudents') }}
              </p>
              <label
                v-for="s in filteredStudents"
                :key="s.id"
                class="flex cursor-pointer items-center gap-2 px-3 py-1.5 text-callout hover:bg-muted"
              >
                <Checkbox
                  :model-value="studentIds.includes(s.id)"
                  @update:model-value="(v) => toggleStudent(s.id, v === true)"
                />
                <span class="truncate">{{ s.name }}</span>
                <span class="ml-auto shrink-0 text-footnote text-muted-foreground tabular-nums">{{ s.student_no }}</span>
              </label>
            </div>
          </template>
          <p class="text-footnote text-muted-foreground">
            {{ t('assignDialog.audienceCount', { count: audienceCount }) }}
          </p>
        </section>

        <!-- 4. 名称 -->
        <section class="space-y-2">
          <Label for="assign-session-name">{{ t('assignDialog.sessionName') }}</Label>
          <Input
            id="assign-session-name"
            v-model="sessionName"
            maxlength="255"
            :placeholder="t(isPaper ? 'assignDialog.paper.namePlaceholder' : 'assignDialog.sessionNamePlaceholder')"
            @input="sessionNameTouched = true"
          />
        </section>

        <!-- 知识点(选填) -->
        <section v-if="isPaper && !reassign" class="space-y-2">
          <Label>{{ t('assignDialog.paper.knowledgePoints') }}</Label>
          <SubjectKnowledgePointsField v-if="open" v-model="knowledgePointIds" />
        </section>

        <!-- 更多设置:错题本规则 -->
        <Collapsible v-if="!isPaper" v-model:open="moreOpen">
          <CollapsibleTrigger as-child>
            <Button variant="ghost" size="sm" class="-ml-2">
              <ChevronDown class="mr-1 size-4 transition-transform" :class="moreOpen ? 'rotate-180' : ''" />
              {{ t('assignDialog.more') }}
            </Button>
          </CollapsibleTrigger>
          <CollapsibleContent class="space-y-4 pt-2">
            <div class="flex items-center justify-between gap-3">
              <div>
                <p class="text-callout">{{ t('assignDialog.recordMistakes') }}</p>
                <p class="text-footnote text-muted-foreground">{{ t('assignDialog.recordMistakesHint') }}</p>
              </div>
              <Switch
                :model-value="recordMistakes"
                :aria-label="t('assignDialog.recordMistakes')"
                @update:model-value="(v: boolean) => { recordMistakes = v }"
              />
            </div>
            <template v-if="recordMistakes">
              <div class="flex items-center gap-2">
                <Label for="assign-threshold" class="shrink-0">{{ t('assignDialog.threshold') }}</Label>
                <Input
                  id="assign-threshold"
                  v-model.number="thresholdPercent"
                  type="number"
                  min="1"
                  max="100"
                  class="w-24"
                />
                <span class="text-footnote text-muted-foreground">{{ t('assignDialog.thresholdHint') }}</span>
              </div>
              <div v-if="previewLoading" class="flex justify-center py-2"><Spinner /></div>
              <div v-else-if="preview" class="space-y-2">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="text-callout">{{ t('assignDialog.items') }}</span>
                  <span class="ml-auto text-footnote text-muted-foreground">{{ t('assignDialog.bulkExcludePrefix') }}</span>
                  <Input
                    v-model.number="bulkScoreLine"
                    type="number"
                    min="1"
                    class="h-8 w-20"
                    :aria-label="t('assignDialog.bulkExcludeLabel')"
                  />
                  <span class="text-footnote text-muted-foreground">{{ t('assignDialog.bulkExcludeUnit') }}</span>
                  <Button size="sm" variant="outline" :disabled="!bulkScoreLine" @click="excludeLargeFreeResponse">
                    {{ t('assignDialog.bulkExclude') }}
                  </Button>
                </div>
                <div class="max-h-48 overflow-y-auto rounded-md border">
                  <label
                    v-for="item in preview.items"
                    :key="item.item_key"
                    class="flex cursor-pointer items-center gap-2 px-3 py-1.5 text-callout hover:bg-muted"
                  >
                    <Checkbox
                      :model-value="includedItemKeys.includes(item.item_key)"
                      @update:model-value="(v) => toggleItem(item.item_key, v === true)"
                    />
                    <span>{{ t('assignDialog.itemLabel', { index: item.position + 1 }) }}</span>
                    <span class="text-footnote text-muted-foreground">{{ questionTypeDisplayLabel(item.item_type) }}</span>
                    <span v-if="item.tag_names.length" class="truncate text-footnote text-muted-foreground">· {{ item.tag_names.join(' / ') }}</span>
                    <span class="ml-auto shrink-0 text-footnote tabular-nums text-muted-foreground">
                      {{ t('assignDialog.itemScore', { score: Number(item.max_score) }) }}
                    </span>
                  </label>
                </div>
              </div>
            </template>
          </CollapsibleContent>
        </Collapsible>
      </div>

      <DialogFooter>
        <Button variant="outline" @click="open = false">{{ t('common.cancel') }}</Button>
        <Button :disabled="!canSubmit" @click="submit">
          <Spinner v-if="submitting" class="mr-2" />
          {{ t(`assignDialog.submit.${purpose}`) }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
