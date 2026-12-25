<script setup lang="ts">
// 记错题:每名学生一行,点一下做错的题,其余算对;改动自动保存。
// 只有点过的学生才算批过,没点过的不会默认全对。
import { computed, onActivated, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RotateCcw } from '@lucide/vue'
import { toast } from 'vue-sonner'
import AttendanceMenu from '~/components/assessments/AttendanceMenu.vue'
import MarkChips from '~/components/assessments/MarkChips.vue'
import SearchField from '~/components/SearchField.vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { getApiErrorDetail, isRevisionConflict } from '@/lib/apiErrors'
import { generateNodeId } from '@/lib/compositionDocument'
import { changedMarks, fillMarks, isMarked, mostMissed, questionLabel, toMark, type Marks } from '@/lib/homework'
import type { AssessmentItem, AttendanceStatus, GradebookRow } from '@/types/assessment'

const props = defineProps<{ sessionId: number; group: string; editable: boolean; showGroup: boolean }>()
const emit = defineEmits<{ changed: [] }>()

interface Row {
  participationId: number
  attemptId: number
  revision: number
  name: string
  identifier: string
  group: string | null
  attendance: string
  marks: Marks
  saved: Marks
  failed: boolean
  /** 正在保存;同一名学生的请求串行发出。 */
  pending: Promise<boolean> | null
}

const PAGE_SIZE = 200
const SAVE_DELAY_MS = 400

const { t } = useI18n()
const api = useAssessments()
const items = ref<AssessmentItem[]>([])
const rows = ref<Row[]>([])
const loading = ref(true)
const failed = ref(false)
const keyword = ref('')
const timers = new Map<number, ReturnType<typeof setTimeout>>()

const gradable = computed(() => rows.value.filter((r) => r.attendance === 'present'))
const markedCount = computed(() => gradable.value.filter((r) => isMarked(r.marks)).length)
const visibleRows = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  return q ? rows.value.filter((r) => r.name.toLowerCase().includes(q) || r.identifier.toLowerCase().includes(q)) : rows.value
})
const missed = computed(() =>
  mostMissed(gradable.value.map((r) => r.marks), items.value.map((i) => i.id)).map(({ itemId, count }) => {
    const index = items.value.findIndex((i) => i.id === itemId)
    return t('homework.missedItem', { label: questionLabel(items.value[index]!, index), count })
  }),
)

// region 加载

function toRow(row: GradebookRow): Row | null {
  if (row.attempt_id == null || row.participation_status === 'withdrawn') return null
  const marks = Object.fromEntries(row.scores.map((s) => [s.item_id, toMark(s.score)])) as Marks
  return {
    participationId: row.participation_id,
    attemptId: row.attempt_id,
    revision: row.attempt_revision,
    name: row.display_name ?? '—',
    identifier: row.identifier ?? '',
    group: row.group_label,
    attendance: row.attendance_status,
    marks,
    saved: { ...marks },
    failed: false,
    pending: null,
  }
}

async function fetchRows(group: string): Promise<Row[]> {
  const loaded: Row[] = []
  for (let page = 1; ; page += 1) {
    const result = await api.getGradebook(props.sessionId, { page, pageSize: PAGE_SIZE, group })
    items.value = result.items
    loaded.push(...result.participants.map(toRow).filter((r) => r != null))
    if (page * PAGE_SIZE >= result.total) return loaded
  }
}

async function load() {
  const group = props.group
  loading.value = rows.value.length === 0
  failed.value = false
  try {
    const loaded = await fetchRows(group)
    if (group === props.group) rows.value = loaded
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

onMounted(load)
// 从其他页面返回时,成绩可能已被别处修改;首次挂载也会触发,已在加载则跳过
onActivated(async () => {
  if (!loading.value && (await flush())) await load()
})
watch(() => props.group, async () => {
  await flush()
  await load()
})

// endregion

// region 记录与保存

function setMarks(row: Row, marks: Marks) {
  row.marks = marks
  clearTimeout(timers.get(row.participationId))
  timers.set(row.participationId, setTimeout(() => void save(row), SAVE_DELAY_MS))
}

function save(row: Row): Promise<boolean> {
  clearTimeout(timers.get(row.participationId))
  timers.delete(row.participationId)
  row.pending ??= send(row).finally(() => { row.pending = null })
  return row.pending
}

/** 返回该学生是否已没有未保存的改动;保存期间的新改动接着保存。 */
async function send(row: Row): Promise<boolean> {
  let changed = changedMarks(row.marks, row.saved)
  while (changed.length > 0) {
    const sent = { ...row.marks }
    try {
      const result = await api.appendGrades(row.attemptId, {
        expected_revision: row.revision,
        batch_id: generateNodeId(),
        items: changed,
      })
      row.revision = result.revision
      row.saved = sent
      row.failed = false
      emit('changed')
    } catch (error) {
      if (isRevisionConflict(error)) {
        // 其他老师改过这名学生:以最新成绩为准,不影响其他学生尚未保存的改动
        toast.error(t('homework.conflict', { name: row.name }))
        const fresh = (await fetchRows(props.group).catch(() => [])).find((r) => r.attemptId === row.attemptId)
        if (!fresh) {
          row.failed = true
          return false
        }
        Object.assign(row, { ...fresh, pending: row.pending })
        return true
      }
      row.failed = true
      toast.error(getApiErrorDetail(error, t('homework.saveFailed', { name: row.name })))
      return false
    }
    changed = changedMarks(row.marks, row.saved)
  }
  return true
}

const dirtyRows = () => rows.value.filter((r) => r.pending || changedMarks(r.marks, r.saved).length > 0)

async function flush(): Promise<boolean> {
  return (await Promise.all(dirtyRows().map(save))).every(Boolean)
}

async function markNotSubmitted(row: Row) {
  try {
    await api.setAttendance(row.participationId, 'not_submitted')
    onAttendanceChanged(row, 'not_submitted')
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('attendance.failed')))
  }
}

function onAttendanceChanged(row: Row, status: AttendanceStatus) {
  row.attendance = status
  emit('changed')
}

function summary(row: Row): string {
  const values = Object.values(row.marks)
  const wrong = values.filter((m) => m === 0).length
  const half = values.filter((m) => m === 0.5).length
  if (!wrong && !half) return t('homework.allRight')
  return [wrong && t('homework.wrongCount', { count: wrong }), half && t('homework.halfCount', { count: half })]
    .filter(Boolean).join(' · ')
}

function onBeforeUnload(event: BeforeUnloadEvent) {
  if (dirtyRows().length === 0) return
  void flush()
  event.preventDefault()
  event.returnValue = ''
}
onMounted(() => window.addEventListener('beforeunload', onBeforeUnload))
onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', onBeforeUnload)
  void flush()
})
onBeforeRouteLeave(async () => {
  if (await flush()) return true
  return confirmAction({
    title: t('grading.leave.title'),
    description: t('grading.leave.hint'),
    confirmLabel: t('grading.leave.confirm'),
    destructive: true,
  })
})

defineExpose({ flush, reload: load })

// endregion
</script>

<template>
  <div v-if="loading" class="flex justify-center py-16"><Spinner class="size-6" /></div>
  <div v-else-if="failed" class="flex flex-col items-center gap-3 py-16 text-center">
    <StatusGlyph kind="attention" :size="24" />
    <p class="text-callout text-muted-foreground">{{ t('assessmentSession.gradebook.loadFailed') }}</p>
    <Button size="sm" variant="outline" @click="load">{{ t('assessmentSession.retry') }}</Button>
  </div>
  <div v-else class="space-y-3">
    <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
      <SearchField v-model="keyword" :label="t('homework.search')" :placeholder="t('homework.search')" />
      <p class="text-callout" aria-live="polite">{{ t('homework.progress', { done: markedCount, total: gradable.length }) }}</p>
      <p v-if="missed.length" class="text-footnote text-muted-foreground">{{ t('homework.missed', { list: missed.join(t('homework.separator')) }) }}</p>
    </div>
    <p v-if="editable" class="text-footnote text-muted-foreground">{{ t('homework.hint') }}</p>

    <ul class="divide-y divide-border/60 rounded-xl border">
      <li v-for="row in visibleRows" :key="row.participationId" class="flex flex-col gap-2 px-4 py-2.5 md:flex-row md:items-center">
        <div class="flex items-center gap-2 md:w-44 md:shrink-0">
          <StatusGlyph :kind="row.attendance === 'present' && isMarked(row.marks) ? 'done' : 'todo'" :size="14" />
          <div class="min-w-0">
            <p class="truncate text-callout">{{ row.name }}</p>
            <p class="truncate text-caption tabular-nums text-muted-foreground">
              {{ showGroup && row.group ? `${row.group} · ` : '' }}{{ row.identifier }}
            </p>
          </div>
        </div>

        <template v-if="row.attendance !== 'present'">
          <p class="flex-1 text-footnote text-muted-foreground">{{ t('homework.notCounted') }}</p>
          <AttendanceMenu
            :participation-id="row.participationId"
            :name="row.name"
            :status="row.attendance"
            :graded-count="0"
            :editable="editable"
            @changed="(status) => onAttendanceChanged(row, status)"
          />
        </template>
        <template v-else>
          <MarkChips class="flex-1" :items="items" :marks="row.marks" :disabled="!editable" @change="(marks) => setMarks(row, marks)" />
          <div class="flex min-h-8 shrink-0 items-center gap-1.5 md:w-44 md:justify-end">
            <template v-if="row.failed">
              <span class="text-footnote text-destructive">{{ t('homework.unsaved') }}</span>
              <Button size="sm" variant="outline" @click="save(row)">{{ t('homework.retry') }}</Button>
            </template>
            <template v-else-if="isMarked(row.marks)">
              <span class="text-footnote text-muted-foreground">{{ summary(row) }}</span>
              <Button v-if="editable" size="icon-sm" variant="ghost" :aria-label="t('homework.clear', { name: row.name })" :title="t('homework.clear', { name: row.name })" @click="setMarks(row, fillMarks(row.marks, null))">
                <RotateCcw class="size-4" />
              </Button>
            </template>
            <template v-else-if="editable">
              <Button size="sm" variant="outline" @click="setMarks(row, fillMarks(row.marks, 1))">{{ t('homework.allRight') }}</Button>
              <Button size="sm" variant="ghost" @click="markNotSubmitted(row)">{{ t('assessmentSession.attendance.not_submitted') }}</Button>
            </template>
          </div>
        </template>
      </li>
    </ul>
    <p v-if="visibleRows.length === 0" class="py-8 text-center text-callout text-muted-foreground">{{ t('homework.noStudents') }}</p>
  </div>
</template>
