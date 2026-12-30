<script setup lang="ts">
// 还有整叠答卷没核对时的提示。
import { Button } from '@/components/ui/button'
import { stackRoute } from '@/lib/captureStack'

defineProps<{ sessionId: number; pending: { batches: number; pages: number } }>()
const { t } = useI18n()
</script>

<template>
  <div class="flex flex-wrap items-center gap-2 bg-info-soft px-4 py-2 text-callout text-info-soft-foreground" role="status">
    <p class="min-w-0 flex-1 basis-60">{{ t('captureStack.banner.message', pending) }}</p>
    <Button as-child variant="outline" size="sm">
      <NuxtLink :to="stackRoute(sessionId)">{{ t('captureStack.banner.action') }}</NuxtLink>
    </Button>
  </div>
</template>
