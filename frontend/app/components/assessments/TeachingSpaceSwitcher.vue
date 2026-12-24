<script setup lang="ts">
// 教学闭环空间切换器:我的 / 团队名。仅当用户加入了团队时显示(单人模式零噪音)。
// 状态由 useTeachingSpace 在“作业与考试”和“班级与学生”两页之间共享并同步到 URL。
import { Users } from '@lucide/vue'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import type { SpaceKey } from '@/types/assessment'

const { t } = useI18n()
const { space, options, hasTeams, setSpace } = useTeachingSpace()

/** Select 只认字符串,这里统一收敛回 SpaceKey。 */
function onChange(value: unknown) {
  if (typeof value === 'string') void setSpace(value as SpaceKey)
}
</script>

<template>
  <Select v-if="hasTeams" :model-value="space" @update:model-value="onChange">
    <SelectTrigger size="sm" class="h-8 w-auto min-w-32 gap-1.5" :aria-label="t('teachingSpace.switcherLabel')">
      <Users class="size-4 text-muted-foreground" aria-hidden="true" />
      <SelectValue />
    </SelectTrigger>
    <SelectContent>
      <SelectItem v-for="opt in options" :key="opt.value" :value="opt.value">{{ opt.label }}</SelectItem>
    </SelectContent>
  </Select>
</template>
