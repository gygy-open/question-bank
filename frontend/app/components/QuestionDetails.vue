<script setup lang="ts">
import { History } from '@lucide/vue'
import AnswerDisplay from '@/components/AnswerDisplay.vue'
import RichContent from '@/components/rich-editor/RichContent.vue'
import { isEmptyRichDoc } from '@/components/rich-editor/richDoc'
import { formatDate, formatDateTime } from '@/lib/locale'
import type { ImportDraft } from '@/lib/questionModel'
import type { Question } from '@/types'

// Answer, explanations and (for saved questions) audit info — the part of a question a list row doesn't show.
const props = defineProps<{ item: Question | ImportDraft }>()

const { t } = useI18n()
const saved = computed(() => ('created_at' in props.item ? props.item as Question : null))
const sections = computed(() => ([
  { key: 'thinking', label: t('questionItem.thinking'), doc: props.item.thinking },
  { key: 'analysis', label: t('questionItem.analysis'), doc: props.item.analysis },
  { key: 'summary', label: t('questionItem.summary'), doc: props.item.summary },
]).filter(s => !isEmptyRichDoc(s.doc)))
const who = (u?: { full_name?: string | null; username?: string } | null) => u?.full_name || u?.username || t('common.unknown')
const at = (iso?: string | null) => (iso ? formatDateTime(iso.endsWith('Z') ? iso : `${iso}Z`) : '')
</script>

<template>
  <div class="space-y-4">
    <section class="space-y-1.5">
      <h4 class="text-footnote font-medium text-muted-foreground">{{ t('questionItem.answer') }}</h4>
      <div class="text-body">
        <AnswerDisplay :answer="item.answer" :options="item.options ?? []" :empty-text="t('questionItem.notFilled')" />
      </div>
    </section>

    <section v-for="s in sections" :key="s.key" class="space-y-1.5">
      <h4 class="text-footnote font-medium text-muted-foreground">{{ s.label }}</h4>
      <div class="text-body [&_.prose]:my-0 [&_.prose_p]:my-0">
        <RichContent :content="s.doc" />
      </div>
    </section>

    <section v-if="saved" class="space-y-1 border-t border-border-muted pt-3 text-footnote text-muted-foreground">
      <p>{{ t('questionItem.createdBy') }} {{ who(saved.creator) }} · {{ at(saved.created_at) }}</p>
      <p>{{ t('questionItem.updatedBy') }} {{ who(saved.updater) }} · {{ at(saved.updated_at) }}</p>
      <p v-if="saved.source">{{ t('questionItem.source') }} {{ saved.source }}</p>
      <p>{{ t('questionItem.reviewCount') }} {{ saved.review_count ?? 0 }}</p>
      <div v-if="saved.review_logs?.length" class="flex flex-wrap gap-1 pt-1">
        <span v-for="log in saved.review_logs" :key="log.id" class="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-caption">
          <History class="size-3" aria-hidden="true" />{{ who(log.user) }} ({{ formatDate(`${log.created_at}Z`) }})
        </span>
      </div>
    </section>
  </div>
</template>
