<script setup lang="ts">
// 添加学生:粘贴名单(默认)/ 从已有学生中选 / 单个添加,三种方式都直接加进目标班级。
import { computed, ref, watch } from 'vue'
import { useDebounceFn } from '@vueuse/core'
import { toast } from 'vue-sonner'
import SearchField from '@/components/SearchField.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { getApiErrorDetail } from '@/lib/apiErrors'
import { parseStudentLines } from '@/lib/assessments'
import type { Classroom, SpaceKey, StudentListItem } from '@/types/assessment'

/** 与后端单次批量上限一致。 */
const MAX_ROWS = 500
const EXISTING_PAGE_SIZE = 200
const NO_CLASSROOM = 'none'

const props = defineProps<{
  space: SpaceKey
  classrooms: Classroom[]
  /** 打开时默认加入的班级(当前正在看的班);null 为暂不分班。 */
  defaultClassroomId: number | null
}>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ added: [] }>()

const { t } = useI18n()
const api = useAssessments()

type Mode = 'paste' | 'existing' | 'single'
const mode = ref<Mode>('paste')
const target = ref<string>(NO_CLASSROOM)
const targetClassroom = computed(() => props.classrooms.find((c) => String(c.id) === target.value) ?? null)
const submitting = ref(false)

// region 粘贴名单 / 单个添加

const pasted = ref('')
const parsed = computed(() => parseStudentLines(pasted.value))
const singleNo = ref('')
const singleName = ref('')

const newRows = computed(() => {
  if (mode.value === 'paste') return parsed.value.rows
  const row = { student_no: singleNo.value.trim(), name: singleName.value.trim() }
  return row.student_no && row.name ? [row] : []
})

// endregion

// region 从已有学生中选

const keyword = ref('')
const candidates = ref<StudentListItem[]>([])
const candidatesTotal = ref(0)
const candidatesLoading = ref(false)
const selectedIds = ref<number[]>([])
let candidatesSeq = 0

/** 已在目标班级里的学生不再列出。 */
const selectable = computed(() =>
  candidates.value.filter((s) => !s.classrooms.some((c) => c.id === targetClassroom.value?.id)),
)

async function loadCandidates() {
  const seq = ++candidatesSeq
  candidatesLoading.value = true
  try {
    const page = await api.listStudents(props.space, {
      keyword: keyword.value.trim(),
      pageSize: EXISTING_PAGE_SIZE,
    })
    if (seq !== candidatesSeq) return
    candidates.value = page.items
    candidatesTotal.value = page.total
  } catch (e) {
    if (seq === candidatesSeq) toast.error(getApiErrorDetail(e, t('rosters.loadFailed')))
  } finally {
    if (seq === candidatesSeq) candidatesLoading.value = false
  }
}
watch(keyword, useDebounceFn(() => {
  if (open.value && mode.value === 'existing') void loadCandidates()
}, 250))
watch(mode, (next) => {
  if (next === 'existing') void loadCandidates()
})

function toggle(id: number, checked: boolean) {
  selectedIds.value = checked ? [...selectedIds.value, id] : selectedIds.value.filter((v) => v !== id)
}

// endregion

watch(target, () => {
  selectedIds.value = []
  // “从已有学生中选”必须有目标班级
  if (!targetClassroom.value && mode.value === 'existing') mode.value = 'paste'
})

watch(open, (isOpen) => {
  if (!isOpen) return
  mode.value = 'paste'
  target.value = props.defaultClassroomId == null ? NO_CLASSROOM : String(props.defaultClassroomId)
  pasted.value = ''
  singleNo.value = ''
  singleName.value = ''
  keyword.value = ''
  selectedIds.value = []
})

const count = computed(() => (mode.value === 'existing' ? selectedIds.value.length : newRows.value.length))
const canSubmit = computed(() => count.value > 0 && count.value <= MAX_ROWS && !submitting.value)

async function submit() {
  if (!canSubmit.value) return
  submitting.value = true
  const classroom = targetClassroom.value
  try {
    let added = count.value
    let keptNames: string[] = []
    if (mode.value === 'existing') {
      if (!classroom) return
      await api.addClassroomStudents(classroom.id, selectedIds.value)
    } else {
      const names = new Map(newRows.value.map((r) => [r.student_no, r.name]))
      const result = await api.createStudentsBatch(props.space, {
        students: newRows.value,
        classroom_id: classroom?.id ?? null,
      })
      added = classroom ? result.items.length : result.created_count
      // 学号已存在时后端沿用原档案;姓名对不上的要告诉老师,否则会以为加错了人
      keptNames = result.items.filter((s) => names.get(s.student_no) !== s.name).map((s) => `${s.student_no} ${s.name}`)
    }
    open.value = false
    toast.success(
      classroom
        ? t('rosters.add.doneClassroom', { count: added, name: classroom.name })
        : t('rosters.add.done', { count: added }),
    )
    if (keptNames.length) toast.warning(t('rosters.add.keptNames', { names: keptNames.join('、') }), { duration: 10000 })
    emit('added')
  } catch (e) {
    toast.error(getApiErrorDetail(e, t('rosters.add.failed')))
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-[520px]" :aria-describedby="undefined">
      <form class="contents" @submit.prevent="submit">
        <DialogHeader>
          <DialogTitle>{{ t('rosters.add.title') }}</DialogTitle>
        </DialogHeader>

        <div class="flex items-center gap-3">
          <Label for="add-students-target" class="shrink-0">{{ t('rosters.add.target') }}</Label>
          <Select v-model="target">
            <SelectTrigger id="add-students-target" class="min-w-0 flex-1">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="c in classrooms" :key="c.id" :value="String(c.id)">{{ c.name }}</SelectItem>
              <SelectItem :value="NO_CLASSROOM">{{ t('rosters.add.noTarget') }}</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <Tabs v-model="mode">
          <TabsList class="w-full">
            <TabsTrigger value="paste">{{ t('rosters.add.modePaste') }}</TabsTrigger>
            <TabsTrigger value="existing" :disabled="!targetClassroom">{{ t('rosters.add.modeExisting') }}</TabsTrigger>
            <TabsTrigger value="single">{{ t('rosters.add.modeSingle') }}</TabsTrigger>
          </TabsList>

          <TabsContent value="paste" class="space-y-3 pt-2">
            <p id="add-students-paste-hint" class="text-callout text-muted-foreground">{{ t('rosters.add.pasteHint') }}</p>
            <Textarea
              v-model="pasted"
              rows="7"
              class="max-h-60 font-mono"
              :placeholder="t('rosters.add.pastePlaceholder')"
              :aria-label="t('rosters.add.modePaste')"
              aria-describedby="add-students-paste-hint"
            />
            <template v-if="parsed.rows.length">
              <p class="text-callout">{{ t('rosters.add.parsed', { count: parsed.rows.length }) }}</p>
              <ul class="max-h-40 overflow-y-auto rounded-md border">
                <li
                  v-for="(row, i) in parsed.rows"
                  :key="i"
                  class="flex gap-3 border-b px-3 py-1.5 text-callout last:border-b-0"
                >
                  <span class="min-w-0 flex-1 truncate">{{ row.name }}</span>
                  <span class="text-muted-foreground tabular-nums">{{ row.student_no }}</span>
                </li>
              </ul>
            </template>
            <p v-if="parsed.invalidLines.length" class="text-callout text-destructive">
              {{ t('rosters.add.invalidLines', { lines: parsed.invalidLines.join('、') }) }}
            </p>
            <p v-if="parsed.rows.length > MAX_ROWS" class="text-callout text-destructive">
              {{ t('rosters.add.tooMany', { max: MAX_ROWS }) }}
            </p>
          </TabsContent>

          <TabsContent value="existing" class="space-y-3 pt-2">
            <SearchField v-model="keyword" class="sm:w-full" :placeholder="t('rosters.list.search')" :label="t('rosters.list.search')" />
            <div v-if="candidatesLoading && candidates.length === 0" class="flex justify-center py-8"><Spinner /></div>
            <p v-else-if="selectable.length === 0" class="py-8 text-center text-callout text-muted-foreground">
              {{ keyword.trim() ? t('rosters.list.noMatch') : t('rosters.add.existingEmpty') }}
            </p>
            <div v-else class="max-h-72 overflow-y-auto rounded-md border">
              <label
                v-for="s in selectable"
                :key="s.id"
                class="flex cursor-pointer items-center gap-3 border-b px-3 py-2 text-callout last:border-b-0 hover:bg-muted"
              >
                <Checkbox :model-value="selectedIds.includes(s.id)" @update:model-value="(v) => toggle(s.id, v === true)" />
                <span class="shrink-0">{{ s.name }}</span>
                <span class="text-muted-foreground tabular-nums">{{ s.student_no }}</span>
                <span class="ml-auto min-w-0 truncate text-footnote text-muted-foreground">
                  {{ s.classrooms.length ? s.classrooms.map((c) => c.name).join('、') : t('rosters.nav.unassigned') }}
                </span>
              </label>
            </div>
            <p v-if="candidatesTotal > candidates.length" class="text-footnote text-muted-foreground">
              {{ t('rosters.add.existingTruncated', { count: candidates.length }) }}
            </p>
          </TabsContent>

          <TabsContent value="single" class="grid gap-4 pt-2 sm:grid-cols-2">
            <div class="space-y-2">
              <Label for="add-student-name">{{ t('rosters.student.name') }}</Label>
              <Input id="add-student-name" v-model="singleName" maxlength="255" />
            </div>
            <div class="space-y-2">
              <Label for="add-student-no">{{ t('rosters.student.studentNo') }}</Label>
              <Input id="add-student-no" v-model="singleNo" maxlength="64" />
            </div>
          </TabsContent>
        </Tabs>

        <DialogFooter>
          <Button type="button" variant="outline" @click="open = false">{{ t('common.cancel') }}</Button>
          <Button type="submit" :disabled="!canSubmit">
            <Spinner v-if="submitting" class="mr-2" />
            {{ count > 0 ? t('rosters.add.submitCount', { count }) : t('rosters.add.submit') }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
