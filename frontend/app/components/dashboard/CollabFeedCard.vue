<script setup lang="ts">
import { ArrowRight, Users } from '@lucide/vue'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { formatRelativeTime } from '@/lib/utils'
import type { HomeCollabItem } from '~/types/dashboard'

// 仅在多人协作模式下展示的“团队与共享动态”卡片，遵循单人模式降噪原则。
defineProps<{
  items: HomeCollabItem[]
}>()

const { t } = useI18n()

const itemPath = (item: HomeCollabItem) =>
  `/compositions/${item.owner_type === 'team' ? 'shared' : 'personal'}/${item.composition_id}`

const metaText = (item: HomeCollabItem): string => {
  const parts: string[] = []
  if (item.owner_kind === 'team') {
    parts.push(item.owner_label || t('dashboard.continue.ownerTeam'))
  } else {
    parts.push(
      item.owner_label
        ? t('dashboard.continue.ownerSharedBy', { name: item.owner_label })
        : t('dashboard.continue.ownerShared'),
    )
  }
  if (item.actor_name) {
    parts.push(t('dashboard.collab.updatedBy', { name: item.actor_name }))
  }
  return parts.join(' · ')
}
</script>

<template>
  <Card class="gap-4">
    <CardHeader class="flex flex-row items-start justify-between gap-4">
      <div class="grid gap-1">
        <CardTitle>{{ t('dashboard.collab.title') }}</CardTitle>
        <CardDescription>{{ t('dashboard.collab.description') }}</CardDescription>
      </div>
      <NuxtLink to="/compositions/shared-with-me" class="inline-flex shrink-0 items-center gap-1 text-callout text-tint hover:underline">
        {{ t('dashboard.collab.viewAll') }}<ArrowRight class="size-3.5" />
      </NuxtLink>
    </CardHeader>
    <CardContent>
      <div v-if="!items.length" class="flex items-center gap-2 py-4 text-callout text-muted-foreground">
        <Users class="size-4" aria-hidden="true" />
        <span>{{ t('dashboard.collab.empty') }}</span>
      </div>
      <ul v-else class="divide-y divide-border-muted">
        <li v-for="item in items" :key="item.composition_id">
          <NuxtLink :to="itemPath(item)" class="flex items-center gap-3 py-2.5 first:pt-0 last:pb-0 hover:text-tint">
            <Users class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            <div class="min-w-0 flex-1">
              <div class="truncate text-body">{{ item.title }}</div>
              <div class="truncate text-footnote text-muted-foreground">{{ metaText(item) }}</div>
            </div>
            <span v-if="item.updated_at" class="shrink-0 text-footnote text-muted-foreground">
              {{ formatRelativeTime(item.updated_at) }}
            </span>
          </NuxtLink>
        </li>
      </ul>
    </CardContent>
  </Card>
</template>
