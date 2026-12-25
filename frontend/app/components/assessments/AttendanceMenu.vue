<script setup lang="ts">
// 出席状态:可编辑时点开选择出席 / 未交 / 缺席 / 请假,否则只显示徽标。
// 后三种的学生不需要录分,不计入统计,也不影响“完成批改”。
import { computed, ref } from 'vue'
import { Check, ChevronDown } from '@lucide/vue'
import { toast } from 'vue-sonner'
import { Badge } from '@/components/ui/badge'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { getApiErrorDetail } from '@/lib/apiErrors'
import type { AttendanceStatus } from '@/types/assessment'

const STATUSES: AttendanceStatus[] = ['present', 'not_submitted', 'absent', 'excused']
const VARIANTS = { present: 'outline', absent: 'destructive', excused: 'secondary', not_submitted: 'destructive' } as const

const props = defineProps<{
  participationId: number
  name: string
  status: string
  /** 已有分数的题数;大于 0 时标为缺席前先说明影响。 */
  gradedCount: number
  editable: boolean
}>()
const emit = defineEmits<{ changed: [status: AttendanceStatus] }>()

const { t } = useI18n()
const api = useAssessments()
const saving = ref(false)
const variant = computed(() => VARIANTS[props.status as AttendanceStatus] ?? 'secondary')

async function set(next: AttendanceStatus) {
  if (next === props.status || saving.value) return
  if (next !== 'present' && props.status === 'present' && props.gradedCount > 0) {
    const ok = await confirmAction({
      title: t('attendance.confirm.title', { name: props.name, status: t(`assessmentSession.attendance.${next}`) }),
      description: t('attendance.confirm.hint'),
      confirmLabel: t('attendance.confirm.action'),
    })
    if (!ok) return
  }
  saving.value = true
  try {
    await api.setAttendance(props.participationId, next)
    emit('changed', next)
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('attendance.failed')))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Badge v-if="!editable" :variant="variant">{{ t(`assessmentSession.attendance.${status}`) }}</Badge>
  <DropdownMenu v-else>
    <DropdownMenuTrigger as-child>
      <button
        type="button"
        class="inline-flex min-h-7 items-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        :disabled="saving"
        :aria-label="t('attendance.change', { name, status: t(`assessmentSession.attendance.${status}`) })"
      >
        <Badge :variant="variant">{{ t(`assessmentSession.attendance.${status}`) }}<ChevronDown aria-hidden="true" /></Badge>
      </button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="center">
      <DropdownMenuItem v-for="option in STATUSES" :key="option" @select="set(option)">
        <Check :class="option === status ? '' : 'invisible'" />{{ t(`assessmentSession.attendance.${option}`) }}
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
