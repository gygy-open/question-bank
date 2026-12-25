<script setup lang="ts">
// 修改学生姓名 / 学号。已布置的作业和考试保留布置时冻结的姓名学号,因此在弹窗里说明。
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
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
import { Spinner } from '@/components/ui/spinner'
import { getApiErrorDetail } from '@/lib/apiErrors'
import type { Student } from '@/types/assessment'

const props = defineProps<{ student: Student | null }>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ saved: [student: Student] }>()

const { t } = useI18n()
const api = useAssessments()

const studentNo = ref('')
const name = ref('')
const saving = ref(false)
const canSubmit = computed(() => !!studentNo.value.trim() && !!name.value.trim() && !saving.value)

watch(open, (isOpen) => {
  if (!isOpen) return
  studentNo.value = props.student?.student_no ?? ''
  name.value = props.student?.name ?? ''
})

async function submit() {
  if (!canSubmit.value || !props.student) return
  saving.value = true
  try {
    const saved = await api.updateStudent(props.student.id, {
      student_no: studentNo.value.trim(),
      name: name.value.trim(),
    })
    open.value = false
    toast.success(t('rosters.toast.studentUpdated'))
    emit('saved', saved)
  } catch (e) {
    toast.error(getApiErrorDetail(e, t('rosters.toast.failed')))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-[420px]">
      <form class="contents" @submit.prevent="submit">
        <DialogHeader>
          <DialogTitle>{{ t('rosters.student.title') }}</DialogTitle>
          <DialogDescription>{{ t('rosters.student.frozenHint') }}</DialogDescription>
        </DialogHeader>
        <div class="space-y-4 py-2">
          <div class="space-y-2">
            <Label for="edit-student-name">{{ t('rosters.student.name') }}</Label>
            <Input id="edit-student-name" v-model="name" maxlength="255" />
          </div>
          <div class="space-y-2">
            <Label for="edit-student-no">{{ t('rosters.student.studentNo') }}</Label>
            <Input id="edit-student-no" v-model="studentNo" maxlength="64" />
          </div>
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="open = false">{{ t('common.cancel') }}</Button>
          <Button type="submit" :disabled="!canSubmit">
            <Spinner v-if="saving" class="mr-2" />
            {{ t('common.save') }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
