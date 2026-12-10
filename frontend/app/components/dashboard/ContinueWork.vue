<script setup lang="ts">
import { ArrowRight, FileText, Inbox } from '@lucide/vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import { formatRelativeTime } from '@/lib/utils'
import type { ImportTaskItem } from '@/composables/useImportQueue'
import type { Composition } from '~/types/composition'

// Home's first block: pick up where you left off (imports to review, recently edited papers).
const props = defineProps<{ subjectId: number; refreshKey: number }>()

const { t } = useI18n()
const { $api } = useNuxtApp()
const { user } = useAuth()
const { listCompositions } = useCompositions()

const reviews = ref<ImportTaskItem[]>([])
const reviewTotal = ref(0)
const papers = ref<Composition[]>([])
const loaded = ref(false)

const load = async () => {
  const subjectId = props.subjectId
  const [imports, personal, shared] = await Promise.allSettled([
    $api<{ items: ImportTaskItem[]; total: number }>('/imports', { query: { status: 'review_ready', user_id: user.value?.id, size: 5 } }),
    listCompositions(subjectId, 'personal'),
    listCompositions(subjectId, 'shared'),
  ])
  if (subjectId !== props.subjectId) return
  if (imports.status === 'fulfilled') {
    reviews.value = imports.value.items
    reviewTotal.value = imports.value.total
  }
  papers.value = [personal, shared]
    .flatMap(r => (r.status === 'fulfilled' ? r.value : []))
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
    .slice(0, 5)
  loaded.value = true
}
watch(() => [props.subjectId, props.refreshKey], load, { immediate: true })
</script>

<template>
  <div class="grid gap-4 lg:grid-cols-2">
    <section class="rounded-xl border bg-card">
      <header class="flex items-center justify-between gap-2 px-4 pt-4 pb-2">
        <h2 class="text-headline">{{ t('dashboard.continue.reviewTitle') }}</h2>
        <NuxtLink to="/imports" class="inline-flex items-center gap-1 text-callout text-tint hover:underline">
          {{ t('dashboard.continue.openQueue') }}<ArrowRight class="size-3.5" />
        </NuxtLink>
      </header>
      <ul v-if="reviews.length" class="divide-y divide-border-muted pb-2">
        <li v-for="task in reviews" :key="task.id">
          <NuxtLink :to="`/imports/${task.id}`" class="flex items-center gap-3 px-4 py-2.5 hover:bg-muted/60">
            <StatusGlyph kind="attention" :size="14" />
            <span class="min-w-0 flex-1 truncate text-body">{{ task.original_filename }}</span>
            <span class="shrink-0 text-footnote text-muted-foreground">{{ formatRelativeTime(task.updated_at || task.created_at) }}</span>
          </NuxtLink>
        </li>
        <li v-if="reviewTotal > reviews.length" class="px-4 pt-2 text-footnote text-muted-foreground">
          {{ t('dashboard.continue.moreReviews', { count: reviewTotal - reviews.length }) }}
        </li>
      </ul>
      <p v-else-if="loaded" class="flex items-center gap-2 px-4 pt-1 pb-4 text-callout text-muted-foreground">
        <Inbox class="size-4" aria-hidden="true" />{{ t('dashboard.continue.noReviews') }}
      </p>
    </section>

    <section class="rounded-xl border bg-card">
      <header class="flex items-center justify-between gap-2 px-4 pt-4 pb-2">
        <h2 class="text-headline">{{ t('dashboard.continue.papersTitle') }}</h2>
        <NuxtLink to="/compositions/personal" class="inline-flex items-center gap-1 text-callout text-tint hover:underline">
          {{ t('dashboard.continue.allPapers') }}<ArrowRight class="size-3.5" />
        </NuxtLink>
      </header>
      <ul v-if="papers.length" class="divide-y divide-border-muted pb-2">
        <li v-for="paper in papers" :key="paper.id">
          <NuxtLink :to="`/compositions/${paper.scope_type}/${paper.id}`" class="flex items-center gap-3 px-4 py-2.5 hover:bg-muted/60">
            <FileText class="size-4 shrink-0 text-tint/80" aria-hidden="true" />
            <span class="min-w-0 flex-1 truncate text-body">{{ paper.title }}</span>
            <span class="shrink-0 text-footnote text-muted-foreground">{{ formatRelativeTime(paper.updated_at) }}</span>
          </NuxtLink>
        </li>
      </ul>
      <p v-else-if="loaded" class="flex items-center gap-2 px-4 pt-1 pb-4 text-callout text-muted-foreground">
        <FileText class="size-4" aria-hidden="true" />{{ t('dashboard.continue.noPapers') }}
      </p>
    </section>
  </div>
</template>
