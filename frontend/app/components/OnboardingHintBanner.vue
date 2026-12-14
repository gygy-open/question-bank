<script setup lang="ts">
import { Lightbulb, X } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import type { WorkspaceHintKey } from '@/lib/onboardingGuide'

const props = defineProps<{
  hintKey: WorkspaceHintKey
  message: string
}>()

const { t } = useI18n()
const moments = useMoments()

const visible = computed(() => !moments.hasSeen(props.hintKey))

const dismiss = () => {
  moments.markSeen(props.hintKey)
}
</script>

<template>
  <div
    v-if="visible"
    role="note"
    class="flex items-center justify-between gap-2 rounded-lg border border-border/80 bg-muted/40 px-3 py-2 text-footnote text-muted-foreground"
  >
    <div class="flex min-w-0 items-center gap-2">
      <Lightbulb class="size-4 shrink-0 text-tint" />
      <span class="min-w-0 leading-relaxed">{{ message }}</span>
    </div>
    <Button
      variant="ghost"
      size="icon-sm"
      class="size-7 shrink-0 text-muted-foreground"
      :title="t('onboardingGuide.hint.dismiss')"
      :aria-label="t('onboardingGuide.hint.dismiss')"
      @click="dismiss"
    >
      <X class="size-3.5" />
    </Button>
  </div>
</template>
