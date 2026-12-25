<script setup lang="ts">
// 批改时对照的题目:默认显示题干开头与标准答案,展开后显示材料、完整题干、选项与解析。
// 展开状态保留在组件内,切换学生时不会收起。
import { computed, ref } from 'vue'
import { ChevronDown } from '@lucide/vue'
import AnswerDisplay from '@/components/AnswerDisplay.vue'
import RichContent from '@/components/rich-editor/RichContent.vue'
import { isEmptyRichDoc } from '@/components/rich-editor/richDoc'
import type { GradingItem } from '@/types/assessment'

const props = defineProps<{ item: GradingItem }>()

const { t } = useI18n()
const expanded = ref(false)
const hasAnswer = computed(() => {
  const answer = props.item.answer
  if (!answer) return false
  return answer.kind !== 'free_response' || !isEmptyRichDoc(answer.reference)
})
</script>

<template>
  <div class="space-y-1.5 text-footnote [&_.prose]:text-footnote [&_.prose_p]:my-0.5">
    <template v-if="expanded">
      <section v-if="!isEmptyRichDoc(item.stimulus)" class="rounded-lg bg-muted/60 px-2.5 py-2">
        <h4 class="font-medium text-muted-foreground">{{ t('grading.reference.stimulus') }}</h4>
        <RichContent :content="item.stimulus" />
      </section>
      <RichContent :content="item.content" />
      <ul v-if="item.options?.length" class="space-y-0.5">
        <li v-for="option in item.options" :key="option.id" class="flex items-baseline gap-1.5">
          <span class="shrink-0 font-medium text-muted-foreground">{{ option.label }}.</span>
          <RichContent :content="option.content" class="min-w-0" />
        </li>
      </ul>
    </template>
    <!-- 收起时只露出题干开头,够老师认出是哪道题 -->
    <div v-else class="max-h-11 overflow-hidden text-muted-foreground"><RichContent :content="item.content" /></div>

    <div class="flex items-baseline gap-2">
      <span class="shrink-0 font-medium text-muted-foreground">{{ t('questionItem.answer') }}</span>
      <div class="min-w-0 flex-1" :class="expanded ? '' : 'max-h-24 overflow-hidden'">
        <AnswerDisplay v-if="hasAnswer" :answer="item.answer" :options="item.options ?? []" />
        <span v-else class="text-muted-foreground">{{ t('grading.reference.noAnswer') }}</span>
      </div>
      <button
        type="button"
        tabindex="-1"
        class="inline-flex min-h-7 shrink-0 items-center gap-0.5 rounded text-tint hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        :aria-expanded="expanded"
        :title="t('grading.reference.expandTitle')"
        @click="expanded = !expanded"
      >
        {{ t(expanded ? 'grading.reference.collapse' : 'grading.reference.expand') }}
        <ChevronDown class="size-3.5 transition-transform" :class="expanded ? 'rotate-180' : ''" aria-hidden="true" />
      </button>
    </div>
    <section v-if="expanded && !isEmptyRichDoc(item.analysis)">
      <h4 class="font-medium text-muted-foreground">{{ t('questionItem.analysis') }}</h4>
      <RichContent :content="item.analysis" />
    </section>
  </div>
</template>
