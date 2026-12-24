<script setup lang="ts">
// 班级与学生:当前空间(我的 / 团队)下的学生名册、班级列表与所选班级成员编辑。
// 与题库无关;个人空间本人可编辑,团队空间 editor / manager 可编辑、viewer 只读。
// 支持粘贴“学号 姓名”批量导入,并可一并加入当前选中的班级。
import { ref, computed, watch, onMounted } from 'vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Checkbox } from '@/components/ui/checkbox'
import { Textarea } from '@/components/ui/textarea'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import {
  Users,
  UserPlus,
  Plus,
  Loader2,
  AlertTriangle,
  Search,
  Save,
  ClipboardList,
} from '@lucide/vue'
import { toast } from 'vue-sonner'
import PageHeader from '~/components/PageHeader.vue'
import TeachingSpaceSwitcher from '~/components/assessments/TeachingSpaceSwitcher.vue'
import { useAssessments } from '~/composables/useAssessments'
import { confirmAction } from '~/composables/useConfirm'
import { getApiErrorDetail } from '~/lib/apiErrors'
import { parseStudentLines } from '~/lib/assessments'
import type { Classroom, Student } from '~/types/assessment'

const STUDENT_PAGE_SIZE = 200

const { t } = useI18n()
const api = useAssessments()
const { space, canManage, ensureTeams } = useTeachingSpace()

// ---------------------------------------------------------------- 名册数据 //
const students = ref<Student[]>([])
const studentsTotal = ref(0)
const classrooms = ref<Classroom[]>([])
const selectedClassroomId = ref<number | null>(null)

const loadingRoster = ref(false)
const rosterError = ref(false)

const studentsTruncated = computed(() => studentsTotal.value > students.value.length)

/** 学生详情页链接;带上姓名与所属空间,供详情页显示标题和判断写权限。 */
function studentLink(s: Student) {
  return {
    path: `/rosters/students/${s.id}`,
    query: { name: s.name, space: space.value === 'me' ? undefined : space.value },
  }
}

async function reloadStudents() {
  const page = await api.listStudents(space.value, { pageSize: STUDENT_PAGE_SIZE })
  students.value = page.items
  studentsTotal.value = page.total
}

async function loadRoster() {
  loadingRoster.value = true
  rosterError.value = false
  try {
    const [page, rooms] = await Promise.all([
      api.listStudents(space.value, { pageSize: STUDENT_PAGE_SIZE }),
      api.listClassrooms(space.value),
    ])
    students.value = page.items
    studentsTotal.value = page.total
    classrooms.value = rooms
    if (rooms.length) {
      const keep = rooms.some((r) => r.id === selectedClassroomId.value)
      selectedClassroomId.value = keep ? selectedClassroomId.value : (rooms[0]?.id ?? null)
    } else {
      selectedClassroomId.value = null
    }
  } catch {
    rosterError.value = true
  } finally {
    loadingRoster.value = false
  }
}

onMounted(async () => {
  await ensureTeams()
  await loadRoster()
})
// 切换空间:清空班级选择后重新加载
watch(space, () => {
  selectedClassroomId.value = null
  void loadRoster()
})

// -------------------------------------------------------------- 学生名册表 //
const studentSearch = ref('')

const filteredStudents = computed(() => {
  const q = studentSearch.value.trim().toLowerCase()
  if (!q) return students.value
  return students.value.filter(
    (s) => s.name.toLowerCase().includes(q) || s.student_no.toLowerCase().includes(q),
  )
})

const classroomNameById = computed(() => {
  const map = new Map<number, string>()
  for (const c of classrooms.value) map.set(c.id, c.name)
  return map
})

// ------------------------------------------------------------ 班级成员编辑 //
const currentMembers = ref<Student[]>([])
const baselineIds = ref<Set<number>>(new Set())
const selectedIds = ref<Set<number>>(new Set())
const loadingMembers = ref(false)
const membersError = ref(false)
const savingMembers = ref(false)

const memberSearch = ref('')

const dirty = computed(() => {
  if (selectedIds.value.size !== baselineIds.value.size) return true
  for (const id of selectedIds.value) if (!baselineIds.value.has(id)) return true
  return false
})

const editorStudents = computed(() => {
  const q = memberSearch.value.trim().toLowerCase()
  if (!q) return students.value
  return students.value.filter(
    (s) => s.name.toLowerCase().includes(q) || s.student_no.toLowerCase().includes(q),
  )
})

const selectedClassroom = computed(
  () => classrooms.value.find((c) => c.id === selectedClassroomId.value) ?? null,
)

async function loadMembers(classroomId: number) {
  loadingMembers.value = true
  membersError.value = false
  try {
    const members = await api.listClassroomStudents(classroomId)
    currentMembers.value = members
    const ids = new Set(members.map((m) => m.id))
    baselineIds.value = ids
    selectedIds.value = new Set(ids)
  } catch {
    membersError.value = true
  } finally {
    loadingMembers.value = false
  }
}

watch(selectedClassroomId, (id) => {
  currentMembers.value = []
  baselineIds.value = new Set()
  selectedIds.value = new Set()
  memberSearch.value = ''
  if (id != null) loadMembers(id)
})

async function selectClassroom(id: number) {
  if (id === selectedClassroomId.value) return
  if (dirty.value) {
    const ok = await confirmAction({
      title: t('rosters.switchConfirm.title'),
      description: t('rosters.switchConfirm.description'),
      confirmLabel: t('rosters.switchConfirm.confirm'),
    })
    if (!ok) return
  }
  selectedClassroomId.value = id
}

function toggleStudent(id: number, checked: boolean) {
  const next = new Set(selectedIds.value)
  if (checked) next.add(id)
  else next.delete(id)
  selectedIds.value = next
}

function resetSelection() {
  selectedIds.value = new Set(baselineIds.value)
}

async function saveMembers() {
  if (selectedClassroomId.value == null) return
  savingMembers.value = true
  try {
    const members = await api.replaceClassroomMembers(selectedClassroomId.value, {
      student_ids: Array.from(selectedIds.value),
    })
    currentMembers.value = members
    const ids = new Set(members.map((m) => m.id))
    baselineIds.value = ids
    selectedIds.value = new Set(ids)
    // 同步左侧班级人数
    classrooms.value = classrooms.value.map((c) =>
      c.id === selectedClassroomId.value ? { ...c, member_count: members.length } : c,
    )
    toast.success(t('rosters.toast.membersSaved'))
  } catch (e) {
    toast.error(getApiErrorDetail(e, t('rosters.toast.saveFailed')))
  } finally {
    savingMembers.value = false
  }
}

// -------------------------------------------------------------- 创建学生 //
const createStudentOpen = ref(false)
const studentForm = ref<{ student_no: string; name: string }>({ student_no: '', name: '' })
const creatingStudent = ref(false)

function openCreateStudent() {
  studentForm.value = { student_no: '', name: '' }
  createStudentOpen.value = true
}

async function submitCreateStudent() {
  const studentNo = studentForm.value.student_no.trim()
  const name = studentForm.value.name.trim()
  if (!studentNo) {
    toast.error(t('rosters.toast.studentNoRequired'))
    return
  }
  if (!name) {
    toast.error(t('rosters.toast.studentNameRequired'))
    return
  }
  creatingStudent.value = true
  try {
    await api.createStudent(space.value, { student_no: studentNo, name })
    toast.success(t('rosters.toast.studentCreated'))
    studentForm.value = { student_no: '', name: '' }
    await reloadStudents()
  } catch (e) {
    toast.error(getApiErrorDetail(e, t('rosters.toast.createFailed')))
  } finally {
    creatingStudent.value = false
  }
}

// -------------------------------------------------------------- 创建班级 //
const createClassroomOpen = ref(false)
const classroomName = ref('')
const creatingClassroom = ref(false)

function openCreateClassroom() {
  classroomName.value = ''
  createClassroomOpen.value = true
}

async function submitCreateClassroom() {
  const name = classroomName.value.trim()
  if (!name) {
    toast.error(t('rosters.toast.classroomNameRequired'))
    return
  }
  creatingClassroom.value = true
  try {
    const created = await api.createClassroom(space.value, { name })
    classrooms.value = [...classrooms.value, created]
    createClassroomOpen.value = false
    classroomName.value = ''
    await selectClassroom(created.id)
    toast.success(t('rosters.toast.classroomCreated'))
  } catch (e) {
    toast.error(getApiErrorDetail(e, t('rosters.toast.createFailed')))
  } finally {
    creatingClassroom.value = false
  }
}

// region 批量导入学生

const batchOpen = ref(false)
const batchText = ref('')
/** 是否把本批学生一并加入当前选中的班级。 */
const batchJoinClassroom = ref(true)
const importingBatch = ref(false)
const batchParsed = computed(() => parseStudentLines(batchText.value))

function openBatchImport() {
  batchText.value = ''
  batchJoinClassroom.value = selectedClassroomId.value != null
  batchOpen.value = true
}

async function submitBatchImport() {
  const { rows } = batchParsed.value
  if (rows.length === 0) {
    toast.error(t('rosters.batchDialog.empty'))
    return
  }
  importingBatch.value = true
  try {
    const classroomId = batchJoinClassroom.value ? selectedClassroomId.value : null
    const result = await api.createStudentsBatch(space.value, { students: rows, classroom_id: classroomId })
    batchOpen.value = false
    toast.success(t('rosters.batchDialog.done', { created: result.created_count, existing: result.existing_count }))
    await loadRoster()
    if (classroomId != null) await loadMembers(classroomId)
  } catch (e) {
    toast.error(getApiErrorDetail(e, t('rosters.toast.createFailed')))
  } finally {
    importingBatch.value = false
  }
}

// endregion
</script>

<template>
  <div class="flex flex-1 flex-col">
    <PageHeader :title="t('rosters.title')">
      <template #leading>
        <TeachingSpaceSwitcher />
      </template>
      <template #actions>
        <template v-if="canManage">
          <Button size="sm" variant="outline" @click="openCreateClassroom">
            <Plus class="mr-2 h-4 w-4" />
            {{ t('rosters.createClassroom') }}
          </Button>
          <Button size="sm" variant="outline" @click="openBatchImport">
            <ClipboardList class="mr-2 h-4 w-4" />
            {{ t('rosters.batchImport') }}
          </Button>
          <Button size="sm" @click="openCreateStudent">
            <UserPlus class="mr-2 h-4 w-4" />
            {{ t('rosters.createStudent') }}
          </Button>
        </template>
      </template>
    </PageHeader>

    <div class="flex flex-1 flex-col gap-4 p-4">
      <div v-if="loadingRoster" class="flex justify-center py-16">
        <Loader2 class="h-6 w-6 animate-spin text-muted-foreground" />
      </div>

      <div
        v-else-if="rosterError"
        class="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted-foreground"
      >
        <AlertTriangle class="h-5 w-5 text-warning" />
        <span>{{ t('rosters.loadFailed') }}</span>
        <Button size="sm" variant="outline" @click="loadRoster">{{ t('rosters.retry') }}</Button>
      </div>

      <template v-else>
        <!-- 班级列表 + 成员编辑 -->
        <div class="grid gap-4 lg:grid-cols-[260px_1fr]">
          <!-- 班级列表：小屏在上，大屏在左 -->
          <div class="flex flex-col gap-2">
            <div class="flex items-center justify-between">
              <h2 class="text-sm font-medium">{{ t('rosters.classrooms') }}</h2>
              <span class="text-xs text-muted-foreground">{{ t('rosters.classroomCount', { count: classrooms.length }) }}</span>
            </div>
            <div
              v-if="classrooms.length === 0"
              class="rounded-md border border-dashed p-4 text-center text-xs text-muted-foreground"
            >
              {{ t('rosters.noClassrooms') }}
              <Button
                v-if="canManage"
                variant="link"
                size="sm"
                class="h-auto p-0 pl-1 text-xs"
                @click="openCreateClassroom"
              >
                {{ t('rosters.goCreate') }}
              </Button>
            </div>
            <div v-else class="flex flex-wrap gap-2 lg:flex-col">
              <button
                v-for="c in classrooms"
                :key="c.id"
                type="button"
                class="flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-left text-sm transition-colors hover:bg-accent"
                :class="c.id === selectedClassroomId ? 'bg-selection' : ''"
                @click="selectClassroom(c.id)"
              >
                <span class="min-w-0 flex-1 truncate">{{ c.name }}</span>
                <span class="shrink-0 text-xs tabular-nums text-muted-foreground">{{ c.member_count }}</span>
                <Badge
                  v-if="c.id === selectedClassroomId && dirty"
                  variant="outline"
                  class="shrink-0 text-[10px]"
                >
                  {{ t('rosters.unsaved') }}
                </Badge>
              </button>
            </div>
          </div>

          <!-- 所选班级成员管理 -->
          <div class="flex min-w-0 flex-col gap-3">
            <div
              v-if="!selectedClassroom"
              class="flex flex-col items-center gap-2 rounded-md border border-dashed py-16 text-center text-sm text-muted-foreground"
            >
              <Users class="h-5 w-5" />
              <span>{{ t('rosters.selectClassroomPrompt') }}</span>
            </div>

            <template v-else>
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="min-w-0">
                  <h2 class="truncate text-sm font-medium">{{ t('rosters.classroomMembersTitle', { name: selectedClassroom.name }) }}</h2>
                  <p class="text-xs text-muted-foreground">
                    <template v-if="canManage">{{ t('rosters.selectedStudentsCount', { selected: selectedIds.size, total: students.length }) }}</template>
                    <template v-else>{{ t('rosters.membersCount', { count: currentMembers.length }) }}</template>
                  </p>
                </div>
                <div v-if="canManage" class="flex items-center gap-2">
                  <Button
                    variant="ghost"
                    size="sm"
                    :disabled="!dirty || savingMembers"
                    @click="resetSelection"
                  >
                    {{ t('rosters.reset') }}
                  </Button>
                  <Button size="sm" :disabled="!dirty || savingMembers" @click="saveMembers">
                    <Loader2 v-if="savingMembers" class="mr-2 h-4 w-4 animate-spin" />
                    <Save v-else class="mr-2 h-4 w-4" />
                    {{ t('rosters.saveMembers') }}
                  </Button>
                </div>
              </div>

              <div v-if="loadingMembers" class="flex justify-center py-12">
                <Loader2 class="h-5 w-5 animate-spin text-muted-foreground" />
              </div>

              <div
                v-else-if="membersError"
                class="flex flex-col items-center gap-3 py-12 text-center text-sm text-muted-foreground"
              >
                <AlertTriangle class="h-5 w-5 text-warning" />
                <span>{{ t('rosters.loadMembersFailed') }}</span>
                <Button size="sm" variant="outline" @click="loadMembers(selectedClassroom.id)">{{ t('rosters.retry') }}</Button>
              </div>

              <!-- 可编辑：全部学生 checkbox 列表 -->
              <template v-else-if="canManage">
                <div class="relative">
                  <Search class="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                  <Input v-model="memberSearch" :placeholder="t('rosters.searchStudentPlaceholder')" class="pl-9" />
                </div>
                <div
                  v-if="students.length === 0"
                  class="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground"
                >
                  {{ t('rosters.noStudentsCreateFirst') }}
                </div>
                <div v-else class="max-h-[420px] overflow-auto rounded-md border">
                  <label
                    v-for="s in editorStudents"
                    :key="s.id"
                    class="flex cursor-pointer items-center gap-3 border-b px-3 py-2 text-sm last:border-b-0 hover:bg-accent"
                  >
                    <Checkbox
                      :model-value="selectedIds.has(s.id)"
                      @update:model-value="(v) => toggleStudent(s.id, v === true)"
                    />
                    <span class="w-24 shrink-0 truncate font-mono text-xs text-muted-foreground">{{ s.student_no }}</span>
                    <span class="min-w-0 flex-1 truncate">{{ s.name }}</span>
                  </label>
                  <div
                    v-if="editorStudents.length === 0"
                    class="px-3 py-6 text-center text-sm text-muted-foreground"
                  >
                    {{ t('rosters.noMatchingStudents') }}
                  </div>
                </div>
                <p v-if="studentsTruncated" class="text-xs text-muted-foreground">
                  {{ t('rosters.membersTruncatedHint', { shown: students.length, total: studentsTotal }) }}
                </p>
              </template>

              <!-- 只读：当前成员列表 -->
              <template v-else>
                <div
                  v-if="currentMembers.length === 0"
                  class="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground"
                >
                  {{ t('rosters.noMembersInClassroom') }}
                </div>
                <div v-else class="max-h-[420px] overflow-auto rounded-md border">
                  <div
                    v-for="s in currentMembers"
                    :key="s.id"
                    class="flex items-center gap-3 border-b px-3 py-2 text-sm last:border-b-0"
                  >
                    <span class="w-24 shrink-0 truncate font-mono text-xs text-muted-foreground">{{ s.student_no }}</span>
                    <span class="min-w-0 flex-1 truncate">{{ s.name }}</span>
                  </div>
                </div>
              </template>
            </template>
          </div>
        </div>

        <!-- 学生名册表 -->
        <div class="flex flex-col gap-2">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 class="text-sm font-medium">{{ t('rosters.studentRoster') }}</h2>
              <p class="text-xs text-muted-foreground">{{ t('rosters.totalStudentsCount', { count: studentsTotal }) }}</p>
            </div>
            <div class="relative w-full sm:w-72">
              <Search class="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input v-model="studentSearch" :placeholder="t('rosters.searchStudentPlaceholder')" class="pl-9" />
            </div>
          </div>

          <div
            v-if="students.length === 0"
            class="flex flex-col items-center gap-2 rounded-md border border-dashed py-12 text-center text-sm text-muted-foreground"
          >
            <Users class="h-5 w-5" />
            <span>{{ t('rosters.noStudentsInSubject') }}</span>
            <Button v-if="canManage" size="sm" variant="outline" @click="openCreateStudent">
              <UserPlus class="mr-2 h-4 w-4" />
              {{ t('rosters.createStudent') }}
            </Button>
          </div>

          <div v-else class="rounded-md border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead class="w-40">{{ t('rosters.table.studentNo') }}</TableHead>
                  <TableHead>{{ t('rosters.table.name') }}</TableHead>
                  <TableHead class="text-right">{{ t('rosters.table.selectedClassroom') }}</TableHead>
                  <TableHead class="w-28 text-right">{{ t('rosters.table.actions') }}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                <TableRow v-for="s in filteredStudents" :key="s.id">
                  <TableCell class="font-mono text-xs text-muted-foreground">{{ s.student_no }}</TableCell>
                  <TableCell>
                    <NuxtLink :to="studentLink(s)" class="font-medium hover:text-tint hover:underline">{{ s.name }}</NuxtLink>
                  </TableCell>
                  <TableCell class="text-right text-xs text-muted-foreground">
                    <span v-if="selectedClassroom && baselineIds.has(s.id)">{{ classroomNameById.get(selectedClassroom.id) }}</span>
                    <span v-else>—</span>
                  </TableCell>
                  <TableCell class="text-right">
                    <Button as-child variant="ghost" size="sm" class="h-7">
                      <NuxtLink :to="studentLink(s)">{{ t('rosters.viewStudent') }}</NuxtLink>
                    </Button>
                  </TableCell>
                </TableRow>
                <TableRow v-if="filteredStudents.length === 0">
                  <TableCell colspan="4" class="py-8 text-center text-sm text-muted-foreground">
                    {{ t('rosters.noMatchingStudents') }}
                  </TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </div>
          <p v-if="studentsTruncated" class="text-xs text-muted-foreground">
            {{ t('rosters.studentsTruncatedHint', { shown: students.length, total: studentsTotal }) }}
          </p>
        </div>
      </template>
    </div>

    <!-- 创建学生 -->
    <Dialog v-model:open="createStudentOpen">
      <DialogContent class="sm:max-w-[420px]">
        <DialogHeader>
          <DialogTitle>{{ t('rosters.studentDialog.title') }}</DialogTitle>
          <DialogDescription>{{ t('rosters.studentDialog.description') }}</DialogDescription>
        </DialogHeader>
        <div class="space-y-4 py-2">
          <div class="space-y-2">
            <Label for="student-no">{{ t('rosters.studentDialog.studentNoLabel') }}</Label>
            <Input id="student-no" v-model="studentForm.student_no" :placeholder="t('rosters.studentDialog.studentNoPlaceholder')" />
          </div>
          <div class="space-y-2">
            <Label for="student-name">{{ t('rosters.studentDialog.nameLabel') }}</Label>
            <Input
              id="student-name"
              v-model="studentForm.name"
              :placeholder="t('rosters.studentDialog.namePlaceholder')"
              @keyup.enter="submitCreateStudent"
            />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="createStudentOpen = false">{{ t('rosters.studentDialog.done') }}</Button>
          <Button :disabled="creatingStudent" @click="submitCreateStudent">
            <Loader2 v-if="creatingStudent" class="mr-2 h-4 w-4 animate-spin" />
            {{ t('rosters.studentDialog.createAndContinue') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- 批量导入学生 -->
    <Dialog v-model:open="batchOpen">
      <DialogContent class="sm:max-w-[480px]">
        <DialogHeader>
          <DialogTitle>{{ t('rosters.batchDialog.title') }}</DialogTitle>
          <DialogDescription>{{ t('rosters.batchDialog.description') }}</DialogDescription>
        </DialogHeader>
        <div class="space-y-3 py-2">
          <Textarea
            v-model="batchText"
            rows="10"
            class="font-mono text-sm"
            :placeholder="t('rosters.batchDialog.placeholder')"
            :aria-label="t('rosters.batchDialog.title')"
          />
          <p class="text-xs text-muted-foreground">
            {{ t('rosters.batchDialog.parsed', { count: batchParsed.rows.length }) }}
            <span v-if="batchParsed.invalidLines.length" class="text-destructive">
              {{ t('rosters.batchDialog.invalid', { lines: batchParsed.invalidLines.join(', ') }) }}
            </span>
          </p>
          <label v-if="selectedClassroom" class="flex items-center gap-2 text-sm">
            <Checkbox :model-value="batchJoinClassroom" @update:model-value="(v) => (batchJoinClassroom = v === true)" />
            {{ t('rosters.batchDialog.joinClassroom', { name: selectedClassroom.name }) }}
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="batchOpen = false">{{ t('rosters.classroomDialog.cancel') }}</Button>
          <Button :disabled="importingBatch || batchParsed.rows.length === 0" @click="submitBatchImport">
            <Loader2 v-if="importingBatch" class="mr-2 h-4 w-4 animate-spin" />
            {{ t('rosters.batchDialog.submit') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- 创建班级 -->
    <Dialog v-model:open="createClassroomOpen">
      <DialogContent class="sm:max-w-[420px]">
        <DialogHeader>
          <DialogTitle>{{ t('rosters.classroomDialog.title') }}</DialogTitle>
          <DialogDescription>{{ t('rosters.classroomDialog.description') }}</DialogDescription>
        </DialogHeader>
        <div class="space-y-4 py-2">
          <div class="space-y-2">
            <Label for="classroom-name">{{ t('rosters.classroomDialog.nameLabel') }}</Label>
            <Input
              id="classroom-name"
              v-model="classroomName"
              :placeholder="t('rosters.classroomDialog.namePlaceholder')"
              @keyup.enter="submitCreateClassroom"
            />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="createClassroomOpen = false">{{ t('rosters.classroomDialog.cancel') }}</Button>
          <Button :disabled="creatingClassroom" @click="submitCreateClassroom">
            <Loader2 v-if="creatingClassroom" class="mr-2 h-4 w-4 animate-spin" />
            {{ t('rosters.classroomDialog.create') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
