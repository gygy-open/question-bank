<script setup lang="ts">
import { ArrowRight, BookOpen, X } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import StatusGlyph from '@/components/StatusGlyph.vue'
import type { OnboardingStep } from '@/lib/onboardingGuide'

const props = defineProps<{
  steps: OnboardingStep[]
}>()

const emit = defineEmits<{
  dismiss: []
  openGuide: []
}>()

const { t } = useI18n()

const completedCount = computed(() => props.steps.filter((s) => s.completed).length)
const progressPercent = computed(() =>
  props.steps.length ? Math.round((completedCount.value / props.steps.length) * 100) : 0,
)
</script>

<template>
  <section
    class="rounded-xl border border-border bg-card p-4 md:p-5"
    :aria-label="t('onboardingGuide.checklist.title')"
  >
    <div class="flex items-start justify-between gap-3">
      <div class="space-y-1">
        <div class="flex items-center gap-2">
          <h2 class="text-headline font-semibold">{{ t('onboardingGuide.checklist.title') }}</h2>
          <span class="text-footnote text-muted-foreground">
            {{ t('onboardingGuide.checklist.progress', { completed: completedCount, total: steps.length }) }}
          </span>
        </div>
        <p class="text-footnote text-muted-foreground">
          {{ t('onboardingGuide.checklist.description') }}
        </p>
      </div>
      <div class="flex shrink-0 items-center gap-1">
        <Button
          variant="ghost"
          size="sm"
          class="text-muted-foreground"
          @click="emit('openGuide')"
        >
          <BookOpen class="size-3.5" />
          {{ t('onboardingGuide.checklist.openGuide') }}
        </Button>
        <Button
          variant="ghost"
          size="icon-sm"
          class="text-muted-foreground"
          :title="t('onboardingGuide.checklist.dismiss')"
          :aria-label="t('onboardingGuide.checklist.dismiss')"
          @click="emit('dismiss')"
        >
          <X class="size-4" />
        </Button>
      </div>
    </div>

    <Progress :model-value="progressPercent" class="mt-3 h-1.5" />

    <ul class="mt-3 divide-y divide-border-muted">
      <li
        v-for="step in steps"
        :key="step.id"
        class="flex flex-col gap-2 py-2.5 first:pt-1 last:pb-0 sm:flex-row sm:items-center sm:justify-between"
      >
        <div class="flex min-w-0 items-start gap-2.5">
          <StatusGlyph
            :kind="step.completed ? 'done' : 'todo'"
            :size="18"
            class="mt-0.5"
          />
          <div class="min-w-0">
            <p
              class="text-callout font-medium"
              :class="step.completed ? 'text-muted-foreground line-through' : 'text-foreground'"
            >
              {{ t(step.titleKey) }}
            </p>
            <p class="text-footnote text-muted-foreground">
              {{ t(step.descriptionKey) }}
            </p>
          </div>
        </div>

        <Button
          v-if="!step.completed"
          variant="outline"
          size="sm"
          class="shrink-0 self-start sm:self-center"
          as-child
        >
          <NuxtLink :to="step.to">
            {{ t(step.actionLabelKey) }}
            <ArrowRight class="size-3.5" />
          </NuxtLink>
        </Button>
      </li>
    </ul>
  </section>
</template>
