<script setup lang="ts">
// 选题库后选知识点。知识点归属各个题库,换题库会清空已选。
import { ref, watch } from 'vue'
import KnowledgePointSelector from '~/components/KnowledgePointSelector.vue'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import type { KnowledgePoint } from '@/types'

const props = defineProps<{ disabled?: boolean; initialSubjectId?: number | null }>()
const selected = defineModel<number[]>({ default: () => [] })

const { t } = useI18n()
const { $api } = useNuxtApp()
const { subjects, currentSubjectId, init } = useSubjectContext()
const subjectId = ref<number | null>(null)
const knowledgePoints = ref<KnowledgePoint[]>([])

async function loadKnowledgePoints(id: number) {
  try {
    const list = await $api<KnowledgePoint[]>('/knowledge-points', { query: { subject_id: id, limit: -1 } })
    if (subjectId.value === id) knowledgePoints.value = list
  } catch {
    // 知识点是选填项,加载失败时留空,不打断布置
    if (subjectId.value === id) knowledgePoints.value = []
  }
}

function changeSubject(value: unknown) {
  selected.value = []
  subjectId.value = Number(value)
}

watch(subjectId, (id) => {
  knowledgePoints.value = []
  if (id != null) void loadKnowledgePoints(id)
})
onMounted(async () => {
  await init()
  subjectId.value = props.initialSubjectId ?? currentSubjectId.value ?? subjects.value[0]?.id ?? null
})
</script>

<template>
  <div class="flex items-start gap-2">
    <Select v-if="subjects.length > 1" :model-value="String(subjectId ?? '')" :disabled="disabled" @update:model-value="changeSubject">
      <SelectTrigger class="w-32 shrink-0" :aria-label="t('homework.subject')"><SelectValue /></SelectTrigger>
      <SelectContent>
        <SelectItem v-for="s in subjects" :key="s.id" :value="String(s.id)">{{ s.name }}</SelectItem>
      </SelectContent>
    </Select>
    <div class="min-w-0 flex-1">
      <KnowledgePointSelector v-model="selected" :knowledge-points="knowledgePoints" :disabled="disabled || subjectId == null" />
    </div>
  </div>
</template>
