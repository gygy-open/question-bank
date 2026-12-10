<script setup lang="ts">
import { toast } from 'vue-sonner'
import QuestionEditor from '~/components/QuestionEditor.vue'
import type { KnowledgePoint } from '~/types'

// New question (document template). `?derived_from=<id>` creates a derived question of that source.
definePageMeta({ documentLayout: true, keepalive: false })

const { t } = useI18n()
const route = useRoute()
const { subjects, currentSubjectId } = useSubjectContext()
const derivedFrom = computed(() => {
  const value = Number(route.query.derived_from)
  return Number.isInteger(value) && value > 0 ? value : null
})

const { data: knowledgePoints } = await useAPI<KnowledgePoint[]>('/knowledge-points', { query: { limit: -1 } })

const router = useRouter()
const leaveEditor = () => {
  if (window.history.state?.back) router.back()
  else router.push('/questions')
}
const onSuccess = () => {
  toast.success(t('common.saved'))
  leaveEditor()
}
</script>

<template>
  <QuestionEditor
    mode="create"
    :knowledge-points="knowledgePoints ?? []"
    :subjects="subjects"
    :auto-fill-subject-id="currentSubjectId"
    :derived-from-question-id="derivedFrom"
    @success="onSuccess"
  />
</template>
