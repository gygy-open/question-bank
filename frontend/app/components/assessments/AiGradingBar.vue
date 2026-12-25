<script setup lang="ts">
// 批改页顶部的 AI 阅卷状态条:收卷与识别进度、待确认与需处理的题数。
// 一键确认只针对已识别的答卷,可以边收边确认、分多批进行。
import { computed } from 'vue'
import { CheckCheck, Ellipsis, Power } from '@lucide/vue'
import StatusGlyph from '~/components/StatusGlyph.vue'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Spinner } from '@/components/ui/spinner'
import type { AiGradingSummary } from '@/lib/submissions'

const props = defineProps<{
  summary: AiGradingSummary
  busy: boolean
  /** 排在本作业之前的其他作业答卷数。 */
  queuedAhead: number
  stalled: boolean
}>()
const emit = defineEmits<{ confirm: []; review: []; recognize: []; stop: []; disable: [] }>()

const { t } = useI18n()
const { aiSettingsPath } = useSettingsSections()
const paused = computed(() => props.summary.pausedReason)
const idle = computed(() =>
  !paused.value && !props.summary.queued && !props.summary.processing && !props.summary.waiting && !props.summary.confirmableItems && !props.summary.reviewItems,
)
</script>

<template>
  <section class="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-b border-border/60 bg-tint-soft/40 px-4 py-2 text-callout" :aria-label="t('aiGrading.title')">
    <span class="font-medium">{{ t('aiGrading.title') }}</span>
    <span v-if="paused" class="flex min-w-0 items-center gap-1.5">
      <StatusGlyph kind="attention" :size="14" />
      <span>{{ t(`aiGrading.paused.${paused}`) }}</span>
      <NuxtLink v-if="paused !== 'unavailable'" :to="aiSettingsPath" class="shrink-0 text-tint hover:underline">{{ t('aiGrading.openSettings') }}</NuxtLink>
      <Button variant="ghost" size="sm" :disabled="busy" @click="emit('recognize')">{{ t('aiGrading.resume') }}</Button>
    </span>
    <span v-if="summary.processing" class="flex items-center gap-1.5 text-muted-foreground" aria-live="polite">
      <Spinner class="size-3.5" />{{ t('aiGrading.processing', { count: summary.processing }) }}
    </span>
    <span v-if="summary.queued" class="text-muted-foreground">
      {{ queuedAhead ? t('aiGrading.queuedBehind', { count: summary.queued, ahead: queuedAhead }) : t('aiGrading.queued', { count: summary.queued }) }}
    </span>
    <Button v-if="summary.queued || summary.paused" variant="ghost" size="sm" :disabled="busy" @click="emit('stop')">{{ t('aiGrading.stop') }}</Button>
    <Button v-if="summary.waiting" variant="outline" size="sm" :disabled="busy" @click="emit('recognize')">
      {{ t(summary.failed ? 'aiGrading.retryWaiting' : 'aiGrading.recognizeWaiting', { count: summary.waiting }) }}
    </Button>
    <Button v-if="summary.reviewItems" variant="ghost" size="sm" @click="emit('review')">
      <StatusGlyph kind="attention" :size="14" />{{ t('aiGrading.review', { count: summary.reviewItems }) }}
    </Button>
    <span v-if="idle" class="text-muted-foreground">{{ t('aiGrading.idle') }}</span>
    <span class="flex-1" />
    <span v-if="summary.uncollected" class="text-muted-foreground">{{ t('aiGrading.uncollected', { count: summary.uncollected }) }}</span>
    <Button v-if="summary.confirmableItems" size="sm" :disabled="busy" @click="emit('confirm')">
      <CheckCheck class="size-4" />{{ t('aiGrading.confirmAll', { items: summary.confirmableItems, students: summary.confirmableStudents }) }}
    </Button>
    <DropdownMenu>
      <DropdownMenuTrigger as-child>
        <Button variant="ghost" size="icon-sm" :aria-label="t('aiGrading.more')"><Ellipsis class="size-4" /></Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem @select="emit('disable')"><Power />{{ t('aiGrading.disable') }}</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
    <p v-if="stalled" class="flex w-full items-start gap-1.5 text-footnote text-warning-soft-foreground" role="status">
      <StatusGlyph kind="attention" :size="14" class="mt-0.5" />{{ t('aiGrading.stalled') }}
    </p>
  </section>
</template>
