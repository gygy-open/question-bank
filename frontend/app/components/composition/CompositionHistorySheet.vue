<script setup lang="ts">
// 编辑页「历史」：一个侧栏，分段切换「版本」（定稿）与「活动」（谁在何时做了什么）。
import { ref } from 'vue'
import { History } from '@lucide/vue'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import CompositionVersionList from './CompositionVersionList.vue'
import CompositionActivityList from './CompositionActivityList.vue'
import type { CompositionScope } from '~/types'

defineProps<{
  subjectId: number
  scope: CompositionScope
  compositionId: number
}>()

const open = defineModel<boolean>('open', { default: false })
const tab = defineModel<'versions' | 'activity'>('tab', { default: 'versions' })

const { t } = useI18n()
const versionList = ref<InstanceType<typeof CompositionVersionList> | null>(null)

// 定稿成功后刷新版本列表（侧栏已开着时不会重新触发加载）。
defineExpose({ refresh: () => versionList.value?.refresh() })
</script>

<template>
  <Sheet v-model:open="open">
    <SheetContent side="right" class="w-full sm:max-w-md">
      <SheetHeader>
        <SheetTitle class="flex items-center gap-2">
          <History class="h-4 w-4" /> {{ t('compositionEditor.history') }}
        </SheetTitle>
        <SheetDescription>
          {{ tab === 'versions' ? t('compositionVersions.sheet.description') : t('compositionVersions.timeline.description') }}
        </SheetDescription>
      </SheetHeader>

      <div class="px-4">
        <Tabs v-model="tab">
          <TabsList class="w-full">
            <TabsTrigger value="versions" class="flex-1">{{ t('compositionVersions.history.versions') }}</TabsTrigger>
            <TabsTrigger value="activity" class="flex-1">{{ t('compositionVersions.history.activity') }}</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      <div class="flex-1 overflow-y-auto px-4 pb-4">
        <CompositionVersionList
          v-show="tab === 'versions'"
          ref="versionList"
          :active="open && tab === 'versions'"
          :subject-id="subjectId"
          :scope="scope"
          :composition-id="compositionId"
        />
        <CompositionActivityList
          v-show="tab === 'activity'"
          :active="open && tab === 'activity'"
          :subject-id="subjectId"
          :scope="scope"
          :composition-id="compositionId"
        />
      </div>
    </SheetContent>
  </Sheet>
</template>
