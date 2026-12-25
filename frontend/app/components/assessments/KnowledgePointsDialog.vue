<script setup lang="ts">
// 给题目标知识点:默认选中全部题目,也可只改其中几道。保存后学情立即按新的知识点统计。
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import SubjectKnowledgePointsField from '~/components/assessments/SubjectKnowledgePointsField.vue'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/spinner'
import { getApiErrorDetail } from '@/lib/apiErrors'
import { questionLabel } from '@/lib/homework'
import type { AssessmentItem, KnowledgePointStatistic } from '@/types/assessment'

const props = defineProps<{ sessionId: number; items: AssessmentItem[]; current: KnowledgePointStatistic[] }>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ saved: [] }>()

const { t } = useI18n()
const api = useAssessments()
const itemIds = ref<number[]>([])
const knowledgePointIds = ref<number[]>([])
const saving = ref(false)

const allSelected = computed(() => itemIds.value.length === props.items.length)

/** 所选题目共同的知识点,作为初始值。 */
function sharedKnowledgePoints(): number[] {
  return props.current
    .filter((kp) => itemIds.value.every((id) => kp.item_ids.includes(id)))
    .map((kp) => kp.knowledge_point_id)
}

function selectItems(ids: number[]) {
  itemIds.value = ids
  knowledgePointIds.value = ids.length ? sharedKnowledgePoints() : []
}
function toggleItem(id: number) {
  // 从“全部”开始点某道题,通常是想单独改这一道
  if (allSelected.value && props.items.length > 1) selectItems([id])
  else selectItems(itemIds.value.includes(id) ? itemIds.value.filter((i) => i !== id) : [...itemIds.value, id])
}

watch(open, (isOpen) => {
  if (isOpen) selectItems(props.items.map((i) => i.id))
})

async function save() {
  saving.value = true
  try {
    await api.setItemKnowledgePoints(props.sessionId, itemIds.value, knowledgePointIds.value)
    open.value = false
    emit('saved')
  } catch (error) {
    toast.error(getApiErrorDetail(error, t('homework.knowledgePoints.failed')))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-lg">
      <DialogHeader>
        <DialogTitle>{{ t('homework.knowledgePoints.title') }}</DialogTitle>
        <DialogDescription>{{ t('homework.knowledgePoints.description') }}</DialogDescription>
      </DialogHeader>
      <div class="space-y-4">
        <div class="space-y-2">
          <div class="flex items-center justify-between">
            <Label>{{ t('homework.knowledgePoints.questions') }}</Label>
            <Button v-if="!allSelected" variant="ghost" size="sm" @click="selectItems(items.map((i) => i.id))">{{ t('homework.knowledgePoints.selectAll') }}</Button>
          </div>
          <div class="qb-scroll flex max-h-40 flex-wrap gap-1.5 overflow-y-auto">
            <Button
              v-for="(item, index) in items"
              :key="item.id"
              size="sm"
              :variant="itemIds.includes(item.id) ? 'default' : 'outline'"
              :aria-pressed="itemIds.includes(item.id)"
              @click="toggleItem(item.id)"
            >{{ questionLabel(item, index) }}</Button>
          </div>
        </div>
        <div class="space-y-2">
          <Label>{{ t('homework.knowledgePoints.label') }}</Label>
          <SubjectKnowledgePointsField v-if="open" v-model="knowledgePointIds" :initial-subject-id="current[0]?.subject_id" />
        </div>
      </div>
      <DialogFooter>
        <Button variant="outline" @click="open = false">{{ t('common.cancel') }}</Button>
        <Button :disabled="saving || itemIds.length === 0" @click="save"><Spinner v-if="saving" />{{ t('common.save') }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
