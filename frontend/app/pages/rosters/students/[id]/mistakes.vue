<script setup lang="ts">
// 学生个人错题本页面(B2):展示该学生在当前题库下自动沉淀的错题,支持按状态筛选与掌握度流转。
import { ref, computed, watch, onActivated, onMounted } from 'vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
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
import { useAssessments } from '~/composables/useAssessments'
import { useSubjectContext } from '~/composables/useSubjectContext'
import { Capability, usePermissions } from '~/composables/usePermissions'
import type { MistakeStatus, StudentMistake } from '~/types/assessment'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const api = useAssessments()
const { currentSubjectId } = useSubjectContext()
const { can } = usePermissions()

const studentId = computed(() => Number(route.params.id))
const studentName = computed(() => {
  const raw = route.query.name
  return typeof raw === 'string' && raw.trim() ? raw : `#${studentId.value}`
})
const canEdit = computed(() => can(Capability.EDIT_SCORE, currentSubjectId.value))

const ALL = '__all__'
const statusFilter = ref<MistakeStatus | typeof ALL>(ALL)
const mistakes = ref<StudentMistake[]>([])
const loading = ref(false)
const error = ref(false)
const updatingId = ref<number | null>(null)
const generatingRemedial = ref(false)

async function generatePersonalRemedial() {
  if (!currentSubjectId.value || generatingRemedial.value) return
  generatingRemedial.value = true
  try {
    const result = await api.generateStudentRemedialComposition(
      currentSubjectId.value,
      studentId.value,
      { max_questions: 10 },
    )
    toast.success(t('studentMistakes.toast.remedialGenerated', { count: result.question_count }))
    router.push(result.edit_path)
  } catch (err) {
    toast.error((err as { data?: { detail?: string } })?.data?.detail || t('studentMistakes.toast.remedialFailed'))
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

async function load() {
  if (!currentSubjectId.value || !Number.isFinite(studentId.value)) return
  loading.value = true
  error.value = false
  try {
    mistakes.value = await api.listStudentMistakes(
      currentSubjectId.value,
      studentId.value,
      statusFilter.value === ALL ? undefined : { status: statusFilter.value },
    )
  } catch {
    error.value = true
  } finally {
    loading.value = false
  }
}

onMounted(load)
onActivated(load)
watch([currentSubjectId, studentId, statusFilter], load)

async function setMistakeStatus(item: StudentMistake, nextStatus: MistakeStatus) {
  if (!currentSubjectId.value || updatingId.value !== null) return
  updatingId.value = item.id
  try {
    const updated = await api.updateStudentMistake(
      currentSubjectId.value,
      studentId.value,
      item.id,
      { status: nextStatus },
    )
    if (statusFilter.value !== ALL && updated.status !== statusFilter.value) {
      mistakes.value = mistakes.value.filter((m) => m.id !== item.id)
    } else {
      mistakes.value = mistakes.value.map((m) => (m.id === item.id ? updated : m))
    }
    toast.success(t('studentMistakes.toast.updated'))
  } catch (e) {
    toast.error((e as Error)?.message || t('studentMistakes.toast.updateFailed'))
  } finally {
    updatingId.value = null
  }
}
</script>

<template>
  <div class="flex flex-1 flex-col">
    <header class="flex min-h-16 shrink-0 flex-wrap items-center gap-2 border-b px-4 py-2">
      <Button variant="ghost" size="icon" class="h-8 w-8 shrink-0" @click="router.push('/rosters')">
        <ArrowLeft class="h-4 w-4" />
      </Button>
      <div class="min-w-0 flex-1">
        <p class="truncate text-sm font-medium">{{ studentName }} · {{ t('studentMistakes.title') }}</p>
        <p class="truncate text-xs text-muted-foreground">{{ t('studentMistakes.subtitle') }}</p>
      </div>
      <Select v-model="statusFilter">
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
        :disabled="generatingRemedial || mistakes.length === 0"
        @click="generatePersonalRemedial"
      >
        <Loader2 v-if="generatingRemedial" class="mr-2 h-4 w-4 animate-spin" />
        <Sparkles v-else class="mr-2 h-4 w-4" />
        {{ t('studentMistakes.generateRemedial') }}
      </Button>
    </header>

    <div class="flex flex-1 flex-col p-4">
      <div v-if="loading" class="flex justify-center py-16">
        <Loader2 class="h-6 w-6 animate-spin text-muted-foreground" />
      </div>

      <div v-else-if="error" class="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted-foreground">
        <AlertTriangle class="h-5 w-5 text-warning" />
        <span>{{ t('studentMistakes.loadFailed') }}</span>
        <Button size="sm" variant="outline" @click="load">{{ t('studentMistakes.retry') }}</Button>
      </div>

      <div v-else-if="mistakes.length === 0" class="rounded-md border border-dashed py-16 text-center text-sm text-muted-foreground">
        {{ t('studentMistakes.empty') }}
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
    </div>
  </div>
</template>
