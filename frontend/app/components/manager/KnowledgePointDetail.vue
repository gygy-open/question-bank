<script setup lang="ts">
import { ArrowRight, Folder, ListTree } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import type { KnowledgePoint, QuestionPage } from '~/types'

// Detail pane of the knowledge point split view: where it sits, what's below it, and a path to its questions.
const props = defineProps<{ knowledgePoint: KnowledgePoint; all: KnowledgePoint[] }>()
const emit = defineEmits<{ select: [id: number] }>()

const { t } = useI18n()
const { $api } = useNuxtApp()

const path = computed(() => {
  const byId = new Map(props.all.map(kp => [kp.id, kp]))
  const chain: KnowledgePoint[] = []
  let current = props.knowledgePoint.parent_id != null ? byId.get(props.knowledgePoint.parent_id) : undefined
  while (current && chain.length < 32) {
    chain.unshift(current)
    current = current.parent_id != null ? byId.get(current.parent_id) : undefined
  }
  return chain
})
const children = computed(() => props.all.filter(kp => kp.parent_id === props.knowledgePoint.id))

const questionCount = ref<number | null>(null)
const loadingCount = ref(false)
watch(() => props.knowledgePoint.id, async (id) => {
  loadingCount.value = true
  questionCount.value = null
  try {
    const page = await $api<QuestionPage>('/questions', {
      query: { subject_id: props.knowledgePoint.subject_id, knowledge_point_ids: [String(id)], page: 1, size: 1 },
    })
    if (id === props.knowledgePoint.id) questionCount.value = page.total
  } catch {
    questionCount.value = null
  } finally {
    loadingCount.value = false
  }
}, { immediate: true })
</script>

<template>
  <div class="space-y-6">
    <div class="space-y-1">
      <nav v-if="path.length" class="flex flex-wrap items-center gap-1 text-footnote text-muted-foreground" :aria-label="t('kpManager.detail.path')">
        <template v-for="(node, i) in path" :key="node.id">
          <button type="button" class="hover:text-foreground hover:underline" @click="emit('select', node.id)">{{ node.name }}</button>
          <span v-if="i < path.length - 1" aria-hidden="true">/</span>
        </template>
      </nav>
      <h2 class="text-title">{{ knowledgePoint.name }}</h2>
      <p class="font-id text-footnote text-muted-foreground">/{{ knowledgePoint.slug }}</p>
    </div>

    <div class="flex flex-wrap items-center gap-3 rounded-xl border bg-card px-4 py-3">
      <div class="min-w-0 flex-1">
        <div class="text-footnote text-muted-foreground">{{ t('kpManager.detail.questions') }}</div>
        <div class="text-title tabular-nums">
          <Spinner v-if="loadingCount" class="size-5 text-muted-foreground" />
          <template v-else>{{ questionCount ?? '—' }}</template>
        </div>
      </div>
      <Button variant="outline" size="sm" as-child>
        <NuxtLink :to="{ path: '/questions', query: { kp: String(knowledgePoint.id) } }">
          {{ t('kpManager.detail.viewQuestions') }}<ArrowRight class="size-4" />
        </NuxtLink>
      </Button>
    </div>

    <section class="space-y-2">
      <h3 class="text-footnote font-medium text-muted-foreground">{{ t('kpManager.detail.children', { count: children.length }) }}</h3>
      <div v-if="children.length" class="divide-y divide-border-muted overflow-hidden rounded-xl border bg-card">
        <button
          v-for="child in children"
          :key="child.id"
          type="button"
          class="flex w-full items-center gap-2 px-3.5 py-2.5 text-left text-body hover:bg-muted/60"
          @click="emit('select', child.id)"
        >
          <Folder class="size-4 text-tint/80" aria-hidden="true" />
          <span class="flex-1 truncate">{{ child.name }}</span>
          <span class="font-id text-footnote text-muted-foreground">/{{ child.slug }}</span>
        </button>
      </div>
      <p v-else class="flex items-center gap-2 text-callout text-muted-foreground">
        <ListTree class="size-4" aria-hidden="true" />{{ t('kpManager.detail.noChildren') }}
      </p>
    </section>
  </div>
</template>
