<script setup lang="ts">
import { BookOpen, RotateCcw } from '@lucide/vue'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Kbd } from '@/components/ui/kbd'
import { altModKey, modKey } from '@/lib/platform'

const { t } = useI18n()
const { quickGuideOpen, reopenChecklist, resetWorkspaceHints } = useOnboardingGuide()

const workflowSteps = computed(() => [
  { key: 'import', title: t('quickGuide.workflow.import.title'), desc: t('quickGuide.workflow.import.desc') },
  { key: 'review', title: t('quickGuide.workflow.review.title'), desc: t('quickGuide.workflow.review.desc') },
  { key: 'manage', title: t('quickGuide.workflow.manage.title'), desc: t('quickGuide.workflow.manage.desc') },
  { key: 'compose', title: t('quickGuide.workflow.compose.title'), desc: t('quickGuide.workflow.compose.desc') },
  { key: 'export', title: t('quickGuide.workflow.export.title'), desc: t('quickGuide.workflow.export.desc') },
])

const shortcuts = computed(() => [
  { key: 'palette', label: t('quickGuide.shortcuts.palette'), keys: modKey('K') },
  { key: 'search', label: t('quickGuide.shortcuts.search'), keys: modKey('F') },
  { key: 'new', label: t('quickGuide.shortcuts.new'), keys: modKey('N') },
  { key: 'inspector', label: t('quickGuide.shortcuts.inspector'), keys: altModKey('I') },
  { key: 'ai', label: t('quickGuide.shortcuts.ai'), keys: modKey('J') },
  { key: 'settings', label: t('quickGuide.shortcuts.settings'), keys: modKey(',') },
  { key: 'preview', label: t('quickGuide.shortcuts.preview'), keys: 'Space' },
  { key: 'slash', label: t('quickGuide.shortcuts.slash'), keys: '/' },
  { key: 'help', label: t('quickGuide.shortcuts.help'), keys: '?' },
])

const handleReopenChecklist = () => {
  reopenChecklist()
  toast.success(t('quickGuide.toast.checklistReopened'))
}

const handleResetHints = () => {
  resetWorkspaceHints()
  toast.success(t('quickGuide.toast.hintsReset'))
}
</script>

<template>
  <Dialog v-model:open="quickGuideOpen">
    <DialogContent class="sm:max-w-2xl rounded-2xl">
      <DialogHeader>
        <DialogTitle class="flex items-center gap-2">
          <BookOpen class="size-4 text-tint" />
          {{ t('quickGuide.title') }}
        </DialogTitle>
        <DialogDescription>
          {{ t('quickGuide.description') }}
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-5 py-1">
        <section class="space-y-2.5">
          <h3 class="text-callout font-semibold">{{ t('quickGuide.workflow.heading') }}</h3>
          <div class="grid gap-2 sm:grid-cols-5">
            <div
              v-for="(step, idx) in workflowSteps"
              :key="step.key"
              class="rounded-xl border border-border bg-muted/30 p-2.5"
            >
              <div class="text-caption font-medium text-tint">{{ idx + 1 }}. {{ step.title }}</div>
              <p class="mt-1 text-caption text-muted-foreground leading-snug">{{ step.desc }}</p>
            </div>
          </div>
        </section>

        <section class="space-y-2.5">
          <h3 class="text-callout font-semibold">{{ t('quickGuide.shortcuts.heading') }}</h3>
          <div class="grid gap-x-6 gap-y-2 sm:grid-cols-2">
            <div
              v-for="item in shortcuts"
              :key="item.key"
              class="flex items-center justify-between gap-2 border-b border-border-muted pb-1.5 text-footnote"
            >
              <span class="text-foreground">{{ item.label }}</span>
              <Kbd>{{ item.keys }}</Kbd>
            </div>
          </div>
        </section>
      </div>

      <DialogFooter class="flex-wrap justify-between gap-2 sm:justify-between">
        <div class="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" @click="handleReopenChecklist">
            <RotateCcw class="size-3.5" />
            {{ t('quickGuide.actions.reopenChecklist') }}
          </Button>
          <Button variant="ghost" size="sm" @click="handleResetHints">
            {{ t('quickGuide.actions.resetHints') }}
          </Button>
        </div>
        <Button size="sm" @click="quickGuideOpen = false">
          {{ t('quickGuide.actions.close') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
