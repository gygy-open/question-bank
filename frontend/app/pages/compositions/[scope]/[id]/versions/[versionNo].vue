<script setup lang="ts">
import { Spinner } from '@/components/ui/spinner'
import PageHeader from '~/components/PageHeader.vue'
// 组稿版本只读预览：加载 GET version detail，仅消费不可变 snapshot 渲染，绝不提供编辑入口。
import { ref, computed, onMounted, watch } from 'vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Separator } from '@/components/ui/separator'
import { Download, AlertTriangle, ClipboardCheck } from '@lucide/vue'
import { toast } from 'vue-sonner'
import SnapshotRenderer from '~/components/composition/SnapshotRenderer.vue'
import { useCompositionExport } from '~/composables/useCompositionExport'
import { useCompositions } from '~/composables/useCompositions'
import { compositionDetailPath, compositionOwnerListPath, normalizeScope } from '~/lib/compositions'
import { formatDateTime } from '~/lib/locale'
import type { Composition, CompositionExportFormat, CompositionScope, CompositionVersionDetail } from '~/types'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const api = useCompositions()
const exportApi = useCompositionExport()
const { teams, loaded: teamsLoaded, refreshTeams } = useTeams()

// 组稿接口按稿件 id 寻址，旧签名里的 subjectId 只是占位。
const API_SUBJECT = 0
const composition = ref<Composition | null>(null)
const scope = computed<CompositionScope>(() => {
  if (composition.value) return composition.value.owner_type === 'team' ? 'shared' : 'personal'
  return normalizeScope(route.params.scope)
})
const compositionId = computed(() => Number(route.params.id))
const versionNo = computed(() => Number(route.params.versionNo))

const version = ref<CompositionVersionDetail | null>(null)
const loading = ref(true)

const editorPath = computed(() =>
  composition.value ? compositionDetailPath(composition.value) : `/compositions/${scope.value}/${compositionId.value}`,
)
const ownerCrumb = computed(() => {
  const comp = composition.value
  if (!comp) return { label: t('nav.myCompositions'), to: '/compositions/me' }
  const label = comp.owner_type === 'team'
    ? (teams.value.find((team) => team.id === comp.owner_id)?.name ?? t('nav.teams'))
    : t('nav.myCompositions')
  return { label, to: compositionOwnerListPath(comp) }
})

function formatTime(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : formatDateTime(d)
}

async function load() {
  loading.value = true
  if (!teamsLoaded.value) void refreshTeams().catch(() => {})
  try {
    const [detail, comp] = await Promise.all([
      api.getVersion(API_SUBJECT, scope.value, compositionId.value, versionNo.value),
      api.getCompositionById(compositionId.value).catch(() => null),
    ])
    version.value = detail
    composition.value = comp
  } catch {
    // 不存在/越权：退回编辑页并提示。
    toast.error(t('compositionVersions.toast.notFound'))
    router.push(editorPath.value)
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch([compositionId, versionNo], load)

function backToEditor() {
  router.push(editorPath.value)
}

function doExport(format: CompositionExportFormat) {
  if (!version.value) return
  exportApi.downloadVersion({
    subjectId: API_SUBJECT,
    scope: scope.value,
    compositionId: compositionId.value,
    versionNo: versionNo.value,
    title: version.value.title,
    format,
    onNotFound: () => router.push(editorPath.value),
  })
}

/** 布置该定稿:跳到“作业与考试”并锁定该版本;团队稿件默认布置到该团队空间。 */
function goCreateAssessment() {
  if (!version.value) return
  const comp = composition.value
  router.push({
    path: '/assessments',
    query: {
      compositionVersionId: String(version.value.id),
      title: version.value.title,
      ...(comp?.owner_type === 'team' ? { space: `team:${comp.owner_id}` } : {}),
    },
  })
}
</script>

<template>
  <PageHeader
    :title="version ? `v${version.version_no}` : t('compositionVersions.previewTitle')"
    :breadcrumbs="[
      ownerCrumb,
      { label: version?.title || t('compositionVersions.backToEditor'), to: editorPath },
    ]"
  >
    <template #actions>
      <Button
        v-if="version && version.snapshot?.scoring_enabled"
        size="sm"
        @click="goCreateAssessment"
      >
        <ClipboardCheck class="mr-2 h-4 w-4" />
        {{ t('compositionVersions.createAssessment') }}
      </Button>
      <Button
        v-if="version" size="sm" variant="outline"
        :disabled="exportApi.isExporting(compositionId, versionNo, 'docx') || exportApi.isExporting(compositionId, versionNo, 'latex')"
        @click="doExport('docx')"
      >
        <Spinner v-if="exportApi.isExporting(compositionId, versionNo, 'docx')" class="mr-2 h-4 w-4" />
        <Download v-else class="mr-2 h-4 w-4" />
        {{ t('compositionVersions.export.word') }}
      </Button>
      <Button
        v-if="version" size="sm" variant="outline"
        :disabled="exportApi.isExporting(compositionId, versionNo, 'docx') || exportApi.isExporting(compositionId, versionNo, 'latex')"
        @click="doExport('latex')"
      >
        <Spinner v-if="exportApi.isExporting(compositionId, versionNo, 'latex')" class="mr-2 h-4 w-4" />
        <Download v-else class="mr-2 h-4 w-4" />
        {{ t('compositionVersions.export.latex') }}
      </Button>
    </template>
  </PageHeader>

  <div class="flex flex-1 flex-col px-4 py-6">
    <div v-if="loading" class="flex justify-center py-16">
      <Spinner class="h-6 w-6 text-muted-foreground" />
    </div>

    <div v-else-if="version" class="mx-auto flex w-full max-w-4xl flex-col gap-6">
      <!-- 版本元信息（只读，无任何编辑入口） -->
      <div class="space-y-2">
        <div class="flex flex-wrap items-center gap-2">
          <h1 class="text-xl font-semibold">{{ version.title }}</h1>
          <Badge variant="secondary">{{ t('compositionVersions.readonlyBadge') }}</Badge>
        </div>
        <p v-if="version.label" class="text-sm text-muted-foreground">{{ version.label }}</p>
        <p class="text-xs text-muted-foreground">
          {{ t('compositionVersions.snapshotNotice') }}
        </p>
        <div class="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <span>{{ t('compositionVersions.meta.versionNo', { version: version.version_no }) }}</span>
          <span>{{ t('compositionVersions.meta.finalizedAt', { time: formatTime(version.finalized_at) }) }}</span>
          <span>{{ t('compositionVersions.meta.sourceRevision', { revision: version.source_revision }) }}</span>
          <span>{{ t('compositionVersions.meta.finalizedBy', { user: version.finalized_by }) }}</span>
        </div>
      </div>

      <Separator />

      <SnapshotRenderer :snapshot="version.snapshot" />
    </div>

    <div v-else class="flex flex-col items-center gap-3 py-16 text-center text-sm text-muted-foreground">
      <AlertTriangle class="h-5 w-5 text-warning" />
      <span>{{ t('compositionVersions.loadFailed') }}</span>
      <Button size="sm" variant="outline" @click="backToEditor">{{ t('compositionVersions.backToEditor') }}</Button>
    </div>
  </div>
</template>
