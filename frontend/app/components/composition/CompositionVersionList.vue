<script setup lang="ts">
import { Spinner } from '@/components/ui/spinner'
import { formatDateTime } from '@/lib/locale'
// 历史面板「版本」分段：懒加载，仅展示摘要（不含 snapshot），点击进入只读预览。
import { ref, watch } from 'vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { Download, RefreshCw, ChevronRight, AlertTriangle } from '@lucide/vue'
import ExportStudentFieldsItem from '~/components/ExportStudentFieldsItem.vue'
import { useCompositionExport } from '~/composables/useCompositionExport'
import { useCompositions } from '~/composables/useCompositions'
import type { CompositionExportFormat, CompositionScope, CompositionVersionSummary } from '~/types'

const props = defineProps<{
  subjectId: number
  scope: CompositionScope
  compositionId: number
  /** 所在分段可见：变为 true 时加载（每次切回都刷新）。 */
  active?: boolean
}>()


const { t } = useI18n()
const api = useCompositions()
const exportApi = useCompositionExport()
const loading = ref(false)
const error = ref(false)
const versions = ref<CompositionVersionSummary[]>([])
const loaded = ref(false)

function isRowExporting(versionNo: number): boolean {
  return exportApi.isExporting(props.compositionId, versionNo, 'docx')
    || exportApi.isExporting(props.compositionId, versionNo, 'latex')
}

function download(v: CompositionVersionSummary, format: CompositionExportFormat) {
  exportApi.downloadVersion({
    subjectId: props.subjectId,
    scope: props.scope,
    compositionId: props.compositionId,
    versionNo: v.version_no,
    title: v.title,
    format,
  })
}

async function load() {
  loading.value = true
  error.value = false
  try {
    versions.value = await api.listVersions(props.subjectId, props.scope, props.compositionId)
    loaded.value = true
  } catch {
    error.value = true
  } finally {
    loading.value = false
  }
}

// 打开即加载（含刷新最新定稿结果）。
watch(() => props.active, (isActive) => {
  if (isActive) load()
}, { immediate: true })

// 供外部在定稿成功后强制刷新。
defineExpose({ refresh: load })

function formatTime(iso: string): string {
  return formatDateTime(iso)
}
</script>

<template>
  <div>
    <!-- 加载态 -->
    <div v-if="loading" class="flex justify-center py-16">
      <Spinner class="h-5 w-5 text-muted-foreground" />
    </div>

    <!-- 错误态 -->
    <div
      v-else-if="error"
      class="flex flex-col items-center gap-3 py-12 text-center text-sm text-muted-foreground"
    >
      <AlertTriangle class="h-5 w-5 text-warning" />
      <span>{{ t('compositionVersions.sheet.loadFailed') }}</span>
      <Button size="sm" variant="outline" @click="load">
        <RefreshCw class="mr-2 h-4 w-4" /> {{ t('common.retry') }}
      </Button>
    </div>

    <!-- 空态 -->
    <p
      v-else-if="loaded && versions.length === 0"
      class="py-12 text-center text-sm text-muted-foreground"
    >
      {{ t('compositionVersions.sheet.empty') }}
    </p>

    <!-- 列表（安静列表，非卡片墙） -->
    <ul v-else class="divide-y">
      <li v-for="v in versions" :key="v.id" class="flex items-center gap-1">
        <NuxtLink
          :to="`/compositions/${scope}/${compositionId}/versions/${v.version_no}`"
          class="flex min-w-0 flex-1 items-center gap-3 rounded-md py-3 transition-colors hover:bg-muted/50"
        >
          <Badge variant="outline" class="shrink-0 font-mono">v{{ v.version_no }}</Badge>
          <div class="min-w-0 flex-1">
            <p class="truncate text-sm font-medium">
              {{ v.label || t('compositionVersions.sheet.versionFallback', { version: v.version_no }) }}
            </p>
            <p class="truncate text-xs text-muted-foreground">
              {{ formatTime(v.finalized_at) }}
            </p>
          </div>
          <TooltipProvider :delay-duration="300">
            <Tooltip>
              <TooltipTrigger as-child>
                <span class="text-xs text-muted-foreground">{{ t('compositionVersions.userFallback', { id: v.finalized_by }) }}</span>
              </TooltipTrigger>
              <TooltipContent>{{ t('compositionVersions.sheet.finalizedBy') }}</TooltipContent>
            </Tooltip>
          </TooltipProvider>
          <ChevronRight class="h-4 w-4 shrink-0 text-muted-foreground" />
        </NuxtLink>
        <DropdownMenu>
          <DropdownMenuTrigger as-child>
            <Button :aria-label="t('compositionEditor.download.label')" variant="ghost" size="icon" class="h-8 w-8 shrink-0" :disabled="isRowExporting(v.version_no)">
              <Spinner v-if="isRowExporting(v.version_no)" class="h-4 w-4" />
              <Download v-else class="h-4 w-4" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem @click="download(v, 'docx')">{{ t('compositionEditor.download.word') }}</DropdownMenuItem>
            <DropdownMenuItem @click="download(v, 'latex')">{{ t('compositionEditor.download.latex') }}</DropdownMenuItem>
            <ExportStudentFieldsItem />
          </DropdownMenuContent>
        </DropdownMenu>
      </li>
    </ul>
  </div>
</template>
