<script setup lang="ts">
// 新建班级 / 班级重命名弹窗;传入 classroom 时为重命名。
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
import type { Classroom, SpaceKey } from '@/types/assessment'

const props = defineProps<{ space: SpaceKey; classroom?: Classroom | null }>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ created: [classroom: Classroom]; renamed: [classroom: Classroom] }>()

const { t } = useI18n()
const api = useAssessments()

const name = ref('')
const saving = ref(false)
const canSubmit = computed(() => name.value.trim().length > 0 && !saving.value)

watch(open, (isOpen) => {
  if (isOpen) name.value = props.classroom?.name ?? ''
})

async function submit() {
  if (!canSubmit.value) return
  saving.value = true
  try {
    if (props.classroom) {
      const renamed = await api.renameClassroom(props.classroom.id, name.value.trim())
      open.value = false
      emit('renamed', renamed)
    } else {
      const created = await api.createClassroom(props.space, { name: name.value.trim() })
      open.value = false
      emit('created', created)
    }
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
          <DialogTitle>{{ classroom ? t('rosters.classroom.renameTitle') : t('rosters.classroom.createTitle') }}</DialogTitle>
          <DialogDescription>
            {{ classroom ? t('rosters.classroom.renameDescription') : t('rosters.classroom.createDescription') }}
          </DialogDescription>
        </DialogHeader>
        <div class="space-y-2 py-2">
          <Label for="classroom-name">{{ t('rosters.classroom.name') }}</Label>
          <Input id="classroom-name" v-model="name" maxlength="255" :placeholder="t('rosters.classroom.namePlaceholder')" />
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="open = false">{{ t('common.cancel') }}</Button>
          <Button type="submit" :disabled="!canSubmit">
            <Spinner v-if="saving" class="mr-2" />
            {{ classroom ? t('common.save') : t('rosters.classroom.create') }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
