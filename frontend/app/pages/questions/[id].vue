<script setup lang="ts">
import { toast } from 'vue-sonner'
import { Spinner } from '@/components/ui/spinner'
import QuestionEditDialog from '~/components/QuestionEditDialog.vue'
import type { KnowledgePoint, Question } from '~/types'

// Full-page question editor (document template); quick property edits live in the list's inspector.
definePageMeta({ documentLayout: true, keepalive: false })

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const { subjects } = useSubjectContext()
const id = computed(() => Number(route.params.id))

const { data: question, status, error } = await useAPI<Question>(() => `/questions/${id.value}`)
const { data: knowledgePoints } = await useAPI<KnowledgePoint[]>('/knowledge-points', { query: { limit: -1 } })

const leave = () => {
  if (window.history.state?.back) router.back()
  else router.push('/questions')
}
// The editor emits `success` and then closes; navigation happens on close.
const onSuccess = () => toast.success(t('common.saved'))
</script>

<template>
  <div v-if="status === 'pending'" class="flex flex-1 items-center justify-center py-20">
    <Spinner class="size-6 text-muted-foreground" />
  </div>
  <div v-else-if="error || !question" class="flex flex-1 flex-col items-center justify-center gap-3 py-20 text-muted-foreground">
    <p>{{ t('questionEditor.notFound') }}</p>
    <NuxtLink to="/questions" class="text-tint hover:underline">{{ t('common.back') }}</NuxtLink>
  </div>
  <QuestionEditDialog
    v-else
    inline
    :open="true"
    mode="edit"
    :question="question"
    :knowledge-points="knowledgePoints ?? []"
    :subjects="subjects"
    @success="onSuccess"
    @update:open="(v: boolean) => { if (!v) leave() }"
  />
</template>
