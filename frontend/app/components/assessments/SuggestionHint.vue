<script setup lang="ts">
// 一道题的 AI 建议:识别到的作答、建议分与理由。只有点“采纳”或自行打分后才成为成绩。
// 作答已在上方 StudentAnswer 中显示时不再重复(hideAnswer)。
import { computed } from 'vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import { Button } from '@/components/ui/button'
import type { GradeSuggestion } from '@/types/submission'

const props = defineProps<{ suggestion: GradeSuggestion; editable: boolean; hideAnswer?: boolean }>()
const emit = defineEmits<{ accept: [score: number] }>()

const { t } = useI18n()
const score = computed(() => (props.suggestion.score == null ? null : Number(props.suggestion.score)))
</script>

<template>
  <div class="space-y-1 rounded-lg px-2.5 py-2 text-footnote" :class="suggestion.review_reason ? 'bg-warning-soft text-warning-soft-foreground' : 'bg-tint-soft text-tint-soft-foreground'">
    <div class="flex items-center gap-2">
      <span class="flex-1 font-medium">
        {{ score == null ? t('aiGrading.noSuggestion') : t('aiGrading.suggested', { score }) }}
      </span>
      <Button v-if="editable && score != null" variant="outline" size="sm" tabindex="-1" @click="emit('accept', score)">{{ t('aiGrading.accept') }}</Button>
    </div>
    <p v-if="suggestion.review_reason" class="flex items-start gap-1.5">
      <StatusGlyph kind="attention" :size="14" class="mt-0.5" />{{ t(`aiGrading.reason.${suggestion.review_reason}`) }}
    </p>
    <p v-if="suggestion.recognized_answer && !hideAnswer" class="line-clamp-4 break-words" :title="suggestion.recognized_answer">
      {{ t('aiGrading.recognized', { answer: suggestion.recognized_answer }) }}
    </p>
    <p v-if="suggestion.rationale" class="break-words">{{ suggestion.rationale }}</p>
  </div>
</template>
