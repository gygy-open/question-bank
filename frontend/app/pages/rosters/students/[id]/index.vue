<script setup lang="ts">
// 学生详情,两个平级标签:“学情”(默认,跨场次个人学情,全部条目计入)与
// “错题本”(订正清单,跨题库,按状态 / 题库筛选与掌握度流转)。学生所属空间经 `?space=` 传入,
// 用于判断是否可改错题状态;页面数据本身按学生 id 读取,由后端按学生归属判权。
import { ref, computed, watch, onActivated, onMounted } from 'vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { ArrowLeft, AlertTriangle, Loader2, CheckCircle2, RotateCcw, Sparkles } from '@lucide/vue'
import { toast } from 'vue-sonner'
import FilterBar from '~/components/FilterBar.vue'
import StudentLearningProfilePanel from '~/components/assessments/StudentLearningProfilePanel.vue'
import { useAssessments } from '~/composables/useAssessments'
import { useSubjectContext } from '~/composables/useSubjectContext'
import { getApiErrorDetail } from '~/lib/apiErrors'
import { normalizeSpace, spaceTeamId } from '~/lib/assessments'
import type { MistakeStatus, ProfileKnowledgePoint, StudentMistake } from '~/types/assessment'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const api = useAssessments()
// 题库筛选项 = 查看者可访问的全部题库(与侧栏当前题库无关)。不能从已加载的错题里推导:
// 没有错题的题库会选不到,选中某个题库后其他选项也会消失。
const { subjects } = useSubjectContext()
const { canManageOwner, ensureTeams } = useTeachingSpace()

const studentId = computed(() => Number(route.params.id))
const studentName = computed(() => {
  const raw = route.query.name
  return typeof raw === 'string' && raw.trim() ? raw : `#${studentId.value}`
})
/** 学生所属空间(来自名册页链接);决定能否改错题状态。 */
const studentSpace = computed(() => normalizeSpace(route.query.space))
const canEdit = computed(() => {
  const teamId = spaceTeamId(studentSpace.value)
  return canManageOwner(teamId == null ? { owner_type: 'user', owner_id: 0 } : { owner_type: 'team', owner_id: teamId })
})

/** 当前标签,以 URL 为准:默认学情,`?tab=mistakes` 为错题本(可直接链接,前进后退也同步)。 */
const activeTab = computed({
  get: () => (route.query.tab === 'mistakes' ? 'mistakes' : 'profile'),
  set: (tab) => {
    // 手动切换标签时去掉知识点筛选,只有从学情点进来才带着它
    void router.replace({
      query: { ...route.query, tab: tab === 'mistakes' ? 'mistakes' : undefined, kp: undefined, kpName: undefined },
    })
  },
})

const ALL = '__all__'
const statusFilter = ref<MistakeStatus | typeof ALL>(ALL)
/** 题库筛选(错题本与学情共用);ALL = 全部题库。 */
const subjectFilter = ref<string>(ALL)
const subjectIdFilter = computed(() => (subjectFilter.value === ALL ? null : Number(subjectFilter.value)))

// region 知识点筛选(从学情的薄弱知识点跳转而来,以 URL `?kp=&kpName=` 为准)

const knowledgePointId = computed(() => {
  const id = Number(route.query.kp)
  return Number.isInteger(id) && id > 0 ? id : null
})
const knowledgePointChips = computed(() => {
  if (knowledgePointId.value == null) return []
  const name = route.query.kpName
  return [{ key: 'kp', label: typeof name === 'string' && name ? name : `#${knowledgePointId.value}` }]
})

/** 用 push 而不是 replace,看完错题后按“后退”能回到学情。 */
function openKnowledgePointMistakes(kp: ProfileKnowledgePoint) {
  void router.push({
    query: { ...route.query, tab: 'mistakes', kp: String(kp.knowledge_point_id), kpName: kp.name },
  })
}

function clearKnowledgePoint() {
  void router.replace({ query: { ...route.query, kp: undefined, kpName: undefined } })
}

watch(knowledgePointId, (id) => {
  // 从学情点进来要看到该知识点的全部错题,不受上次留下的状态筛选影响
  if (id != null) statusFilter.value = ALL
})
watch(subjectFilter, () => {
  // 知识点归属单个题库,换题库后原筛选必然为空
  if (knowledgePointId.value != null) clearKnowledgePoint()
})

// endregion

const mistakes = ref<StudentMistake[]>([])
const hiddenCount = ref(0)

const loading = ref(false)
const error = ref(false)
const updatingId = ref<number | null>(null)
const generatingRemedial = ref(false)

async function generatePersonalRemedial() {
  if (generatingRemedial.value) return
  generatingRemedial.value = true
  try {
    const result = await api.generateStudentRemedialComposition(studentId.value, { max_questions: 10 })
    toast.success(t('studentMistakes.toast.remedialGenerated', { count: result.question_count }))
    router.push(result.edit_path)
  } catch (err) {
    toast.error(getApiErrorDetail(err, t('studentMistakes.toast.remedialFailed')))
  } finally {
    generatingRemedial.value = false
  }
}

const STATUS_VARIANTS: Record<MistakeStatus, 'destructive' | 'default' | 'secondary'> = {
  active: 'destructive',
  practicing: 'default',
  mastered: 'secondary',
}

function statusMeta(status: string) {
  const variant = STATUS_VARIANTS[status as MistakeStatus] ?? 'secondary'
  const label = status in STATUS_VARIANTS ? t(`studentMistakes.status.${status}`) : status
  return { label, variant }
}

/** 请求序号:筛选连续变化时只采用最后一次的结果。 */
let loadSeq = 0

/** 加载错题;停留在学情标签时不请求,切过来再加载。 */
async function load() {
  if (activeTab.value !== 'mistakes' || !Number.isFinite(studentId.value)) return
  const seq = ++loadSeq
  loading.value = true
  error.value = false
  try {
    const page = await api.listStudentMistakes(studentId.value, {
      status: statusFilter.value === ALL ? undefined : statusFilter.value,
      subjectId: subjectIdFilter.value,
      knowledgePointId: knowledgePointId.value,
    })
    if (seq !== loadSeq) return
    mistakes.value = page.items
    hiddenCount.value = page.hidden_count
  } catch {
    if (seq === loadSeq) error.value = true
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

onMounted(async () => {
  await ensureTeams()
  await load()
})
onActivated(load)
watch([studentId, statusFilter, subjectFilter, activeTab, knowledgePointId], load)

async function setMistakeStatus(item: StudentMistake, nextStatus: MistakeStatus) {
  if (updatingId.value !== null) return
  updatingId.value = item.id
  try {
    const updated = await api.updateStudentMistake(studentId.value, item.id, { status: nextStatus })
    if (statusFilter.value !== ALL && updated.status !== statusFilter.value) {
      mistakes.value = mistakes.value.filter((m) => m.id !== item.id)
    } else {
      mistakes.value = mistakes.value.map((m) => (m.id === item.id ? updated : m))
    }
    toast.success(t('studentMistakes.toast.updated'))
  } catch (e) {
    toast.error(getApiErrorDetail(e, t('studentMistakes.toast.updateFailed')))
  } finally {
    updatingId.value = null
  }
}
</script>

<template>
  <div class="flex flex-1 flex-col">
    <header class="flex min-h-16 shrink-0 flex-wrap items-center gap-2 border-b px-4 py-2">
      <Button
        variant="ghost"
        size="icon"
        class="h-8 w-8 shrink-0"
        :aria-label="t('studentMistakes.back')"
        @click="router.push({ path: '/rosters', query: studentSpace === 'me' ? {} : { space: studentSpace } })"
      >
        <ArrowLeft class="h-4 w-4" />
      </Button>
      <div class="min-w-0 flex-1">
        <p class="truncate text-sm font-medium">{{ studentName }}</p>
        <p class="truncate text-xs text-muted-foreground">{{ t('studentMistakes.subtitle') }}</p>
      </div>
      <Select v-model="subjectFilter">
        <SelectTrigger class="w-[150px]" :aria-label="t('studentMistakes.subjectFilter')">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem :value="ALL">{{ t('studentMistakes.allSubjects') }}</SelectItem>
          <SelectItem v-for="s in subjects" :key="s.id" :value="String(s.id)">{{ s.name }}</SelectItem>
        </SelectContent>
      </Select>
      <Select v-if="activeTab === 'mistakes'" v-model="statusFilter">
        <SelectTrigger class="w-[150px]">
          <SelectValue :placeholder="t('studentMistakes.status.all')" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem :value="ALL">{{ t('studentMistakes.status.all') }}</SelectItem>
          <SelectItem value="active">{{ t('studentMistakes.status.active') }}</SelectItem>
          <SelectItem value="practicing">{{ t('studentMistakes.status.practicing') }}</SelectItem>
          <SelectItem value="mastered">{{ t('studentMistakes.status.mastered') }}</SelectItem>
        </SelectContent>
      </Select>
      <Button
        size="sm"
        :disabled="generatingRemedial"
        @click="generatePersonalRemedial"
      >
        <Loader2 v-if="generatingRemedial" class="mr-2 h-4 w-4 animate-spin" />
        <Sparkles v-else class="mr-2 h-4 w-4" />
        {{ t('studentMistakes.generateRemedial') }}
      </Button>
    </header>

    <Tabs v-model="activeTab" class="flex flex-1 flex-col p-4">
      <TabsList class="mb-3 w-fit">
        <TabsTrigger value="profile">{{ t('studentProfile.title') }}</TabsTrigger>
        <TabsTrigger value="mistakes">{{ t('studentMistakes.title') }}</TabsTrigger>
      </TabsList>

      <TabsContent value="profile" class="flex-1">
        <StudentLearningProfilePanel
          :student-id="studentId"
          :subject-id="subjectIdFilter"
          @select-knowledge-point="openKnowledgePointMistakes"
        />
      </TabsContent>

      <TabsContent value="mistakes" class="flex flex-1 flex-col gap-3">
      <FilterBar :chips="knowledgePointChips" @remove="clearKnowledgePoint" />
      <p v-if="hiddenCount > 0" class="text-xs text-muted-foreground">
        {{ t('studentMistakes.hiddenNotice', { count: hiddenCount }) }}
      </p>
      <div v-if="loading" class="flex justify-center py-16">
        <Loader2 class="h-6 w-6 animate-spin text-muted-foreground" />
      </div>

      <div v-else-if="error" class="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted-foreground">
        <AlertTriangle class="h-5 w-5 text-warning" />
        <span>{{ t('studentMistakes.loadFailed') }}</span>
        <Button size="sm" variant="outline" @click="load">{{ t('studentMistakes.retry') }}</Button>
      </div>

      <div v-else-if="mistakes.length === 0" class="rounded-md border border-dashed py-16 text-center text-sm text-muted-foreground">
        <template v-if="knowledgePointId != null && statusFilter === ALL">
          <p>{{ t('studentMistakes.emptyForKnowledgePoint') }}</p>
          <p class="mt-1 text-xs">{{ t('studentMistakes.emptyForKnowledgePointHint') }}</p>
          <Button size="sm" variant="outline" class="mt-3" @click="clearKnowledgePoint">
            {{ t('studentMistakes.showAll') }}
          </Button>
        </template>
        <template v-else>{{ t('studentMistakes.empty') }}</template>
      </div>

      <div v-else class="overflow-x-auto rounded-md border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{{ t('studentMistakes.table.question') }}</TableHead>
              <TableHead class="w-48">{{ t('studentMistakes.table.knowledgePoints') }}</TableHead>
              <TableHead class="w-40">{{ t('studentMistakes.table.lastSession') }}</TableHead>
              <TableHead class="w-28 text-center">{{ t('studentMistakes.table.lastScore') }}</TableHead>
              <TableHead class="w-24 text-center">{{ t('studentMistakes.table.mistakeCount') }}</TableHead>
              <TableHead class="w-24 text-center">{{ t('studentMistakes.table.status') }}</TableHead>
              <TableHead v-if="canEdit" class="w-40 text-right">{{ t('studentMistakes.table.actions') }}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow v-for="m in mistakes" :key="m.id">
              <TableCell class="max-w-md">
                <p class="line-clamp-2 text-sm">{{ m.stem_preview || `#${m.question_id}` }}</p>
              </TableCell>
              <TableCell>
                <div class="flex flex-wrap gap-1">
                  <Badge v-for="kp in m.knowledge_point_names" :key="kp" variant="outline" class="text-xs">
                    {{ kp }}
                  </Badge>
                  <span v-if="m.knowledge_point_names.length === 0" class="text-xs text-muted-foreground">—</span>
                </div>
              </TableCell>
              <TableCell class="text-xs text-muted-foreground">{{ m.last_session_name ?? '—' }}</TableCell>
              <TableCell class="text-center font-mono text-xs">
                <template v-if="m.last_score != null && m.last_max_score != null">
                  {{ m.last_score }} / {{ m.last_max_score }}
                </template>
                <template v-else>—</template>
              </TableCell>
              <TableCell class="text-center font-medium">{{ m.mistake_count }}</TableCell>
              <TableCell class="text-center">
                <Badge :variant="statusMeta(m.status).variant">
                  {{ statusMeta(m.status).label }}
                </Badge>
              </TableCell>
              <TableCell v-if="canEdit" class="text-right">
                <div class="flex justify-end gap-1">
                  <Button
                    v-if="m.status !== 'mastered'"
                    size="sm"
                    variant="outline"
                    class="h-7 text-xs"
                    :disabled="updatingId === m.id"
                    @click="setMistakeStatus(m, 'mastered')"
                  >
                    <CheckCircle2 class="mr-1 h-3.5 w-3.5" />
                    {{ t('studentMistakes.actions.markMastered') }}
                  </Button>
                  <Button
                    v-else
                    size="sm"
                    variant="ghost"
                    class="h-7 text-xs"
                    :disabled="updatingId === m.id"
                    @click="setMistakeStatus(m, 'active')"
                  >
                    <RotateCcw class="mr-1 h-3.5 w-3.5" />
                    {{ t('studentMistakes.actions.markActive') }}
                  </Button>
                </div>
              </TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </div>
      </TabsContent>
    </Tabs>
  </div>
</template>
