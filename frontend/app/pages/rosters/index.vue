<script setup lang="ts">
// 班级与学生:左侧选班级,右侧只看这个班的学生,点学生进入学情与错题。
// 与题库无关;个人空间本人可编辑,团队空间 editor / manager 可编辑、viewer 只读。
// 成员增减即时生效(移出可撤销),没有“编辑成员 → 保存”的步骤;学生列表由服务端筛选与分页。
import { computed, onActivated, onMounted, ref, watch } from 'vue'
import { useDebounceFn } from '@vueuse/core'
import { AlertTriangle, ChevronRight, MoreHorizontal, Plus, UserPlus, Users } from '@lucide/vue'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import PageHeader from '~/components/PageHeader.vue'
import SearchField from '~/components/SearchField.vue'
import AddStudentsDialog from '~/components/assessments/AddStudentsDialog.vue'
import ClassroomDialog from '~/components/assessments/ClassroomDialog.vue'
import StudentEditDialog from '~/components/assessments/StudentEditDialog.vue'
import TeachingSpaceSwitcher from '~/components/assessments/TeachingSpaceSwitcher.vue'
import { useAssessments } from '~/composables/useAssessments'
import { confirmAction } from '~/composables/useConfirm'
import { getApiErrorDetail } from '~/lib/apiErrors'
import { undoToast } from '~/lib/undoToast'
import type { Classroom, Student, StudentListItem } from '~/types/assessment'

const PAGE_SIZE = 100

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const api = useAssessments()
const { space, canManage, ensureTeams } = useTeachingSpace()

// region 左侧:班级导航

/** 当前视图:全部学生 / 未分班 / 某个班级 id。 */
type RosterView = 'all' | 'unassigned' | number

const classrooms = ref<Classroom[]>([])
const allCount = ref(0)
const unassignedCount = ref(0)

function parseView(raw: unknown): RosterView | null {
  if (raw === 'all' || raw === 'unassigned') return raw
  const id = Number(raw)
  return Number.isInteger(id) && id > 0 ? id : null
}
const view = ref<RosterView | null>(parseView(route.query.class))

const currentClassroom = computed(() => classrooms.value.find((c) => c.id === view.value) ?? null)
const viewTitle = computed(() => {
  if (currentClassroom.value) return currentClassroom.value.name
  return view.value === 'unassigned' ? t('rosters.nav.unassigned') : t('rosters.nav.all')
})

const navItems = computed(() => [
  { value: 'all' as RosterView, label: t('rosters.nav.all'), count: allCount.value },
  // 没有未分班学生时不显示,正在看时保留以免选中项消失
  ...(unassignedCount.value > 0 || view.value === 'unassigned'
    ? [{ value: 'unassigned' as RosterView, label: t('rosters.nav.unassigned'), count: unassignedCount.value }]
    : []),
])

function setView(next: RosterView) {
  if (next === view.value) return
  view.value = next
  keyword.value = ''
  students.value = []
  void router.replace({ query: { ...route.query, class: String(next) } })
  void loadStudents()
}

async function loadOverview() {
  const [rooms, all, unassigned] = await Promise.all([
    api.listClassrooms(space.value),
    api.listStudents(space.value, { pageSize: 1 }),
    api.listStudents(space.value, { unassigned: true, pageSize: 1 }),
  ])
  classrooms.value = rooms
  allCount.value = all.total
  unassignedCount.value = unassigned.total
  // 首次进入或原班级已不存在:默认看第一个班
  const missing = typeof view.value === 'number' && !rooms.some((c) => c.id === view.value)
  if (view.value == null || missing) view.value = rooms[0]?.id ?? 'all'
}

// endregion

// region 右侧:学生列表

const keyword = ref('')
const students = ref<StudentListItem[]>([])
const total = ref(0)
const listLoading = ref(false)
const loadError = ref(false)
/** 首次加载完成前只显示整页加载态。 */
const ready = ref(false)
let listSeq = 0

function fetchStudents(page: number) {
  return api.listStudents(space.value, {
    keyword: keyword.value.trim(),
    classroomId: typeof view.value === 'number' ? view.value : undefined,
    unassigned: view.value === 'unassigned',
    page,
    pageSize: PAGE_SIZE,
  })
}

async function loadStudents() {
  const seq = ++listSeq
  listLoading.value = true
  loadError.value = false
  try {
    const page = await fetchStudents(1)
    if (seq !== listSeq) return
    students.value = page.items
    total.value = page.total
  } catch {
    if (seq === listSeq) loadError.value = true
  } finally {
    if (seq === listSeq) listLoading.value = false
  }
}

async function loadMore() {
  const seq = ++listSeq
  listLoading.value = true
  try {
    const page = await fetchStudents(Math.floor(students.value.length / PAGE_SIZE) + 1)
    if (seq !== listSeq) return
    students.value = [...students.value, ...page.items]
    total.value = page.total
  } catch (e) {
    if (seq === listSeq) toast.error(getApiErrorDetail(e, t('rosters.loadFailed')))
  } finally {
    if (seq === listSeq) listLoading.value = false
  }
}

/** 重新加载班级与当前列表;已有内容时不闪加载态。 */
let refreshing = false
async function refresh() {
  refreshing = true
  loadError.value = false
  try {
    await loadOverview()
    await loadStudents()
  } catch {
    loadError.value = true
  } finally {
    ready.value = true
    refreshing = false
  }
}

watch(keyword, useDebounceFn(() => { void loadStudents() }, 250))
watch(space, () => {
  view.value = null
  keyword.value = ''
  students.value = []
  ready.value = false
  void refresh()
})

onMounted(async () => {
  refreshing = true
  await ensureTeams()
  await refresh()
})
// KeepAlive:从学生详情或其他页面返回时刷新;首次挂载也会触发,已在加载则跳过
onActivated(() => {
  if (!refreshing) void refresh()
})

const isFirstRun = computed(() => classrooms.value.length === 0 && allCount.value === 0)

/** 学生详情页链接;带上姓名与所属空间,供详情页显示标题和判断写权限。 */
function studentLink(s: Student) {
  return {
    path: `/rosters/students/${s.id}`,
    query: { name: s.name, space: space.value === 'me' ? undefined : space.value },
  }
}

function classroomNames(list: Array<{ name: string }>): string {
  return list.map((c) => c.name).join('、')
}
function otherClassrooms(s: StudentListItem) {
  return s.classrooms.filter((c) => c.id !== view.value)
}
function joinableClassrooms(s: StudentListItem) {
  return classrooms.value.filter((c) => !s.classrooms.some((joined) => joined.id === c.id))
}

// endregion

// region 学生操作

const addOpen = ref(false)
const editOpen = ref(false)
const editingStudent = ref<Student | null>(null)

function openEdit(s: Student) {
  editingStudent.value = s
  editOpen.value = true
}

async function run(action: () => Promise<unknown>): Promise<boolean> {
  try {
    await action()
    await refresh()
    return true
  } catch (e) {
    toast.error(getApiErrorDetail(e, t('rosters.toast.failed')))
    return false
  }
}

async function joinClassroom(s: Student, classroom: Classroom) {
  if (await run(() => api.addClassroomStudents(classroom.id, [s.id]))) {
    toast.success(t('rosters.toast.joined', { name: s.name, classroom: classroom.name }))
  }
}

async function removeFromClassroom(s: Student) {
  const classroom = currentClassroom.value
  if (!classroom) return
  if (await run(() => api.removeClassroomStudent(classroom.id, s.id))) {
    undoToast(
      t('rosters.toast.removed', { name: s.name, classroom: classroom.name }),
      () => api.addClassroomStudents(classroom.id, [s.id]),
      refresh,
    )
  }
}

async function deleteStudent(s: Student) {
  const ok = await confirmAction({
    title: t('rosters.confirm.deleteStudentTitle', { name: s.name }),
    description: t('rosters.confirm.deleteStudentDescription'),
    confirmLabel: t('rosters.actions.deleteStudent'),
    destructive: true,
  })
  if (ok && (await run(() => api.deleteStudent(s.id)))) {
    toast.success(t('rosters.toast.studentDeleted', { name: s.name }))
  }
}

// endregion

// region 班级操作

const classroomOpen = ref(false)
const renamingClassroom = ref<Classroom | null>(null)

function openClassroomDialog(classroom: Classroom | null) {
  renamingClassroom.value = classroom
  classroomOpen.value = true
}

/** 新建班级后直接进入“添加学生”,一步接一步。 */
async function onClassroomCreated(created: Classroom) {
  classrooms.value = [...classrooms.value, created]
  setView(created.id)
  if (canManage.value) addOpen.value = true
}

function onClassroomRenamed() {
  toast.success(t('rosters.toast.classroomRenamed'))
  void refresh()
}

async function deleteClassroom(classroom: Classroom) {
  const ok = await confirmAction({
    title: t('rosters.confirm.deleteClassroomTitle', { name: classroom.name }),
    description: t('rosters.confirm.deleteClassroomDescription'),
    confirmLabel: t('rosters.actions.deleteClassroom'),
    destructive: true,
  })
  if (ok && (await run(() => api.deleteClassroom(classroom.id)))) {
    toast.success(t('rosters.toast.classroomDeleted', { name: classroom.name }))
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
        <Button v-if="canManage && ready && !isFirstRun" size="sm" @click="addOpen = true">
          <UserPlus class="mr-2 size-4" />
          {{ t('rosters.actions.addStudents') }}
        </Button>
      </template>
    </PageHeader>

    <div v-if="!ready" class="flex justify-center py-16"><Spinner /></div>

    <div v-else-if="loadError" class="flex flex-col items-center gap-3 py-16 text-center text-callout text-muted-foreground">
      <AlertTriangle class="size-5 text-warning" />
      <span>{{ t('rosters.loadFailed') }}</span>
      <Button size="sm" variant="outline" @click="refresh">{{ t('rosters.retry') }}</Button>
    </div>

    <!-- 还什么都没有:只给一步 -->
    <Empty v-else-if="isFirstRun">
      <EmptyHeader>
        <EmptyMedia variant="icon"><Users /></EmptyMedia>
        <EmptyTitle>{{ canManage ? t('rosters.start.title') : t('rosters.list.empty') }}</EmptyTitle>
        <EmptyDescription v-if="canManage">{{ t('rosters.start.description') }}</EmptyDescription>
      </EmptyHeader>
      <EmptyContent v-if="canManage">
        <Button @click="openClassroomDialog(null)">
          <Plus class="mr-2 size-4" />
          {{ t('rosters.nav.create') }}
        </Button>
      </EmptyContent>
    </Empty>

    <div v-else class="flex flex-1 flex-col gap-4 p-4 md:flex-row">
      <!-- 窄屏:班级收成一个下拉 -->
      <div class="flex items-center gap-2 md:hidden">
        <Select :model-value="String(view)" @update:model-value="(v) => setView(parseView(v) ?? 'all')">
          <SelectTrigger class="min-w-0 flex-1" :aria-label="t('rosters.nav.label')"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem v-for="c in classrooms" :key="c.id" :value="String(c.id)">{{ c.name }}</SelectItem>
            <SelectItem v-for="item in navItems" :key="item.value" :value="String(item.value)">{{ item.label }}</SelectItem>
          </SelectContent>
        </Select>
        <Button v-if="canManage" variant="outline" size="sm" @click="openClassroomDialog(null)">
          <Plus class="mr-1 size-4" />
          {{ t('rosters.nav.create') }}
        </Button>
      </div>

      <nav class="hidden w-56 shrink-0 flex-col gap-0.5 self-start rounded-xl border bg-card p-2 md:flex" :aria-label="t('rosters.nav.label')">
        <button
          v-for="item in navItems"
          :key="item.value"
          type="button"
          class="flex min-h-9 items-center gap-2 rounded-md px-3 text-left text-callout transition-colors hover:bg-muted"
          :class="item.value === view ? 'bg-selection font-medium' : ''"
          :aria-current="item.value === view ? 'true' : undefined"
          @click="setView(item.value)"
        >
          <span class="min-w-0 flex-1 truncate">{{ item.label }}</span>
          <span class="text-footnote text-muted-foreground tabular-nums">{{ item.count }}</span>
        </button>
        <p class="px-3 pt-3 pb-1 text-footnote text-muted-foreground">{{ t('rosters.nav.classrooms') }}</p>
        <button
          v-for="c in classrooms"
          :key="c.id"
          type="button"
          class="flex min-h-9 items-center gap-2 rounded-md px-3 text-left text-callout transition-colors hover:bg-muted"
          :class="c.id === view ? 'bg-selection font-medium' : ''"
          :aria-current="c.id === view ? 'true' : undefined"
          @click="setView(c.id)"
        >
          <span class="min-w-0 flex-1 truncate" :title="c.name">{{ c.name }}</span>
          <span class="text-footnote text-muted-foreground tabular-nums">{{ c.member_count }}</span>
        </button>
        <Button v-if="canManage" variant="ghost" size="sm" class="mt-1 justify-start px-3" @click="openClassroomDialog(null)">
          <Plus class="mr-2 size-4" />
          {{ t('rosters.nav.create') }}
        </Button>
      </nav>

      <section class="flex min-w-0 flex-1 flex-col gap-3" :aria-label="viewTitle">
        <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-1">
              <h2 class="truncate text-headline">{{ viewTitle }}</h2>
              <DropdownMenu v-if="canManage && currentClassroom">
                <DropdownMenuTrigger as-child>
                  <Button variant="ghost" size="icon-sm" :aria-label="t('rosters.actions.classroomMenu')">
                    <MoreHorizontal class="size-4" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="start">
                  <DropdownMenuItem @click="openClassroomDialog(currentClassroom)">{{ t('rosters.actions.renameClassroom') }}</DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem variant="destructive" @click="deleteClassroom(currentClassroom)">{{ t('rosters.actions.deleteClassroom') }}</DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
            <p v-if="students.length" class="text-footnote text-muted-foreground">
              {{ t('rosters.list.count', { count: total }) }} · {{ t('rosters.list.hint') }}
            </p>
          </div>
          <SearchField v-model="keyword" :placeholder="t('rosters.list.search')" :label="t('rosters.list.search')" />
        </div>

        <div v-if="listLoading && students.length === 0" class="flex justify-center py-16"><Spinner /></div>

        <p v-else-if="students.length === 0 && keyword.trim()" class="py-16 text-center text-callout text-muted-foreground">
          {{ t('rosters.list.noMatch') }}
        </p>

        <Empty v-else-if="students.length === 0" class="border">
          <EmptyHeader>
            <EmptyMedia variant="icon"><Users /></EmptyMedia>
            <EmptyTitle>{{ currentClassroom ? t('rosters.list.emptyClassroom') : t('rosters.list.empty') }}</EmptyTitle>
            <EmptyDescription v-if="canManage && currentClassroom">{{ t('rosters.list.emptyClassroomHint') }}</EmptyDescription>
          </EmptyHeader>
          <EmptyContent v-if="canManage && view !== 'unassigned'">
            <Button variant="outline" @click="addOpen = true">
              <UserPlus class="mr-2 size-4" />
              {{ t('rosters.actions.addStudents') }}
            </Button>
          </EmptyContent>
        </Empty>

        <template v-else>
          <div class="overflow-hidden rounded-xl border bg-card">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{{ t('rosters.student.name') }}</TableHead>
                  <TableHead class="w-40">{{ t('rosters.student.studentNo') }}</TableHead>
                  <TableHead v-if="view === 'all'">{{ t('rosters.table.classrooms') }}</TableHead>
                  <TableHead class="w-20"><span class="sr-only">{{ t('rosters.table.actions') }}</span></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                <TableRow v-for="s in students" :key="s.id" class="cursor-pointer" @click="navigateTo(studentLink(s))">
                  <TableCell>
                    <NuxtLink :to="studentLink(s)" class="font-medium hover:underline" :title="t('rosters.viewStudent')" @click.stop>{{ s.name }}</NuxtLink>
                    <span v-if="currentClassroom && otherClassrooms(s).length" class="ml-2 text-footnote text-muted-foreground">
                      {{ t('rosters.list.alsoIn', { names: classroomNames(otherClassrooms(s)) }) }}
                    </span>
                  </TableCell>
                  <TableCell class="text-muted-foreground tabular-nums">{{ s.student_no }}</TableCell>
                  <TableCell v-if="view === 'all'" class="text-muted-foreground">
                    {{ s.classrooms.length ? classroomNames(s.classrooms) : t('rosters.nav.unassigned') }}
                  </TableCell>
                  <TableCell>
                    <div class="flex items-center justify-end gap-1">
                      <div v-if="canManage" @click.stop>
                        <DropdownMenu>
                          <DropdownMenuTrigger as-child>
                            <Button variant="ghost" size="icon-sm" :aria-label="`${t('rosters.table.actions')} · ${s.name}`">
                              <MoreHorizontal class="size-4" />
                            </Button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent align="end">
                            <DropdownMenuItem @click="openEdit(s)">{{ t('rosters.actions.editStudent') }}</DropdownMenuItem>
                            <DropdownMenuSub v-if="joinableClassrooms(s).length">
                              <DropdownMenuSubTrigger>{{ t('rosters.actions.joinClassroom') }}</DropdownMenuSubTrigger>
                              <DropdownMenuSubContent class="max-h-72 overflow-y-auto">
                                <DropdownMenuItem v-for="c in joinableClassrooms(s)" :key="c.id" @click="joinClassroom(s, c)">{{ c.name }}</DropdownMenuItem>
                              </DropdownMenuSubContent>
                            </DropdownMenuSub>
                            <DropdownMenuItem v-if="currentClassroom" @click="removeFromClassroom(s)">{{ t('rosters.actions.removeFromClassroom') }}</DropdownMenuItem>
                            <DropdownMenuSeparator />
                            <DropdownMenuItem variant="destructive" @click="deleteStudent(s)">{{ t('rosters.actions.deleteStudent') }}</DropdownMenuItem>
                          </DropdownMenuContent>
                        </DropdownMenu>
                      </div>
                      <ChevronRight class="size-4 text-muted-foreground" aria-hidden="true" />
                    </div>
                  </TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </div>
          <Button v-if="students.length < total" variant="outline" size="sm" class="self-center" :disabled="listLoading" @click="loadMore">
            <Spinner v-if="listLoading" class="mr-2" />
            {{ t('rosters.list.loadMore') }}
          </Button>
        </template>
      </section>
    </div>

    <AddStudentsDialog
      v-model:open="addOpen"
      :space="space"
      :classrooms="classrooms"
      :default-classroom-id="currentClassroom?.id ?? null"
      @added="refresh"
    />
    <StudentEditDialog v-model:open="editOpen" :student="editingStudent" @saved="refresh" />
    <ClassroomDialog
      v-model:open="classroomOpen"
      :space="space"
      :classroom="renamingClassroom"
      @created="onClassroomCreated"
      @renamed="onClassroomRenamed"
    />
  </div>
</template>
