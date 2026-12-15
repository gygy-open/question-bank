<script setup lang="ts">
import { ArrowRight, BookOpen } from '@lucide/vue'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'
import SubjectAvatar from '~/components/SubjectAvatar.vue'
import { formatNumber } from '@/lib/locale'
import type { HomeBankSummary } from '~/types/dashboard'

// 首页“我的题库概览”：按行展示每个可访问题库的题量、近7天新增、待审核数与知识点覆盖率。
const props = defineProps<{
  banks: HomeBankSummary[]
  hasCollaboration: boolean
}>()

const { t, te } = useI18n()

const roleLabel = (role: string): string => {
  const key = `dashboard.banks.roles.${role}`
  return te(key) ? t(key) : role
}

const coveragePercent = (bank: HomeBankSummary): number => {
  if (!bank.knowledge_points_total) return 0
  return Math.round((bank.knowledge_points_covered / bank.knowledge_points_total) * 100)
}
</script>

<template>
  <Card class="gap-4">
    <CardHeader class="flex flex-row items-start justify-between gap-4">
      <div class="grid gap-1">
        <CardTitle>{{ t('dashboard.banks.title') }}</CardTitle>
        <CardDescription>{{ t('dashboard.banks.description') }}</CardDescription>
      </div>
      <NuxtLink to="/settings/subject" class="inline-flex shrink-0 items-center gap-1 text-callout text-tint hover:underline">
        {{ t('dashboard.banks.manage') }}<ArrowRight class="size-3.5" />
      </NuxtLink>
    </CardHeader>
    <CardContent>
      <div v-if="!banks.length" class="flex flex-col items-center gap-2 py-6 text-callout text-muted-foreground">
        <BookOpen class="size-5" aria-hidden="true" />
        <span>{{ t('dashboard.banks.empty') }}</span>
      </div>
      <ul v-else class="divide-y divide-border-muted">
        <li
          v-for="bank in banks"
          :key="bank.id"
          class="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:gap-4"
        >
          <NuxtLink
            :to="`/questions?bank=${bank.id}`"
            class="flex min-w-0 flex-1 items-center gap-3 rounded-lg hover:text-tint"
          >
            <SubjectAvatar :id="bank.id" :name="bank.name" :icon="bank.icon" :color="bank.color" size="md" />
            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-2">
                <span class="truncate text-body font-medium">{{ bank.name }}</span>
                <span v-if="hasCollaboration" class="shrink-0 text-caption text-muted-foreground">
                  {{ roleLabel(bank.role) }}
                </span>
              </div>
              <div class="flex flex-wrap items-center gap-x-2 text-footnote text-muted-foreground tabular-nums">
                <span>{{ t('dashboard.banks.questionCount', { count: formatNumber(bank.total_questions) }) }}</span>
                <span v-if="bank.new_questions_7d > 0" class="text-success">
                  {{ t('dashboard.banks.newRecent', { count: formatNumber(bank.new_questions_7d) }) }}
                </span>
              </div>
            </div>
          </NuxtLink>

          <!-- 待我审核快捷入口（仅当前用户有该题库审题权限且存在待审题时展示） -->
          <NuxtLink
            v-if="bank.can_review && bank.pending_questions > 0"
            :to="`/questions?bank=${bank.id}&status=pending`"
            class="shrink-0 text-footnote font-medium text-warning hover:underline tabular-nums"
          >
            {{ t('dashboard.banks.pendingCount', { count: formatNumber(bank.pending_questions) }) }}
          </NuxtLink>

          <!-- 知识点覆盖率迷你进度条 -->
          <div class="flex w-full shrink-0 items-center gap-2 sm:w-36">
            <template v-if="bank.knowledge_points_total > 0">
              <Progress :model-value="coveragePercent(bank)" class="h-1.5 flex-1" />
              <span class="w-10 text-right text-footnote text-muted-foreground tabular-nums">
                {{ coveragePercent(bank) }}%
              </span>
            </template>
            <span v-else class="ml-auto text-footnote text-muted-foreground">
              {{ t('dashboard.banks.noCoverage') }}
            </span>
          </div>
        </li>
      </ul>
    </CardContent>
  </Card>
</template>
