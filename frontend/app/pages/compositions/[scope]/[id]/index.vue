<script setup lang="ts">
import { confirmAction } from '@/composables/useConfirm'
import { undoToast } from '@/lib/undoToast'
import {
  groupDocumentByQuestionType,
  inspectGroupByTypeImpact,
  type GroupTypeKey,
} from '@/lib/compositionGroupByType'
import { Spinner } from '@/components/ui/spinner'
import ExportStudentFieldsItem from '~/components/ExportStudentFieldsItem.vue'
import PageHeader, { type ToolbarCrumb } from '~/components/PageHeader.vue'
import OnboardingHintBanner from '~/components/OnboardingHintBanner.vue'
import { altModKey } from '@/lib/platform'
import { ref, computed, onMounted, onActivated, onBeforeUnmount, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { useDebounceFn } from '@vueuse/core'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Separator } from '@/components/ui/separator'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from '@/components/ui/dialog'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import {
  Download, AlertTriangle, RefreshCw, History, CheckCircle2, ChevronDown, MoreHorizontal, Copy, ClipboardCheck } from '@lucide/vue'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import CompositionDuplicateDialog from '~/components/composition/CompositionDuplicateDialog.vue'
import CompositionSharePanel from '~/components/composition/CompositionSharePanel.vue'
import { ButtonGroup, ButtonGroupSeparator } from '@/components/ui/button-group'
import { toast } from 'vue-sonner'
import CompositionTiptapCanvas from '~/components/composition-next/CompositionTiptapCanvas.vue'
import Inspector from '~/components/Inspector.vue'
import CompositionOutline from '~/components/composition/CompositionOutline.vue'
import CompositionBlockInspector from '~/components/composition/CompositionBlockInspector.vue'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import CompositionNumberingPanel from '~/components/composition/CompositionNumberingPanel.vue'
import CompositionScoringPanel from '~/components/composition/CompositionScoringPanel.vue'
import CompositionQuestionDisplayPanel from '~/components/composition/CompositionQuestionDisplayPanel.vue'
import CompositionHistorySheet from '~/components/composition/CompositionHistorySheet.vue'
import CompositionAiChangesBar from '~/components/composition/CompositionAiChangesBar.vue'
import CompositionQuestionEditDialog from '~/components/composition/CompositionQuestionEditDialog.vue'
import CompositionQuestionConflictDialog from '~/components/composition/CompositionQuestionConflictDialog.vue'
import type { QuestionNodeAction } from '~/components/composition-next/editorContext'
import { useCompositionExport } from '~/composables/useCompositionExport'
import { useCompositions, CompositionConflictError } from '~/composables/useCompositions'
import { useCompositionAiTools } from '~/composables/useCompositionAiTools'
import { canWriteComposition, compositionDetailPath, folderBreadcrumb, normalizeScope } from '~/lib/compositions'
import { getApiErrorDetail } from '~/lib/apiErrors'
import {
  applyQuestionNumbers, collectDocumentIssues, collectStaleQuestionNodeIds, documentFromNodes,
  documentQuestionNodes, documentToReplaceRequest, hasAnyQuestionNumber, normalizeDocument,
  orderedScorableQuestions, patchNode, questionContentSnapshotFromQuestion, questionPropsWithScore,
  questionPropsWithSlot, snapshotDocument, totalScore,
} from '~/lib/compositionDocument'
import type { EditorDocument, EditorNode, NumberingMode } from '~/lib/compositionDocument'
import type { DocumentChange } from '~/lib/compositionDiff'
import type {
  AnswerFieldKey, CompositionDetail, CompositionExportFormat, CompositionFolder, CompositionNode,
  CompositionScope, CompositionVersionSummary, Question, QuestionContentSnapshot, QuestionPage,
  QuestionRevisionStatus, QuestionGroupRevisionStatus,
} from '~/types'


// Document page: full-width canvas, sidebar collapses on entry.
definePageMeta({ documentLayout: true })
const moments = useMoments()
const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const api = useCompositions()
const exportApi = useCompositionExport()
const { $api } = useNuxtApp()
const { currentSubjectId, subjects } = useSubjectContext()

// 组稿接口按稿件 id 寻址，旧签名里的 subjectId 只是占位，不再依赖当前题库。
const API_SUBJECT = 0
// 路由段只区分团队稿/个人稿；加载后以稿件实际归属为准（转移归属后路由可能滞后）。
const scope = computed<CompositionScope>(() => {
  const comp = composition.value
  if (comp) return comp.owner_type === 'team' ? 'shared' : 'personal'
  return normalizeScope(route.params.scope)
})
const compositionId = computed(() => Number(route.params.id))

const composition = ref<CompositionDetail | null>(null)
// 题库内资源（选题、答题区规则、媒体、编辑题目）默认用稿件主题库，没有时用当前题库。
const bankId = computed<number | null>(() => composition.value?.default_subject_id ?? currentSubjectId.value ?? null)
const loading = ref(true)
const savingMeta = ref(false)
const savingNodes = ref(false)
const title = ref('')
const description = ref('')

const document = ref<EditorDocument>({ nodes: [] })
const savedSnapshot = ref('')
const editConflict = ref(false)

// --- 选中块 → Inspector「所选」 ---
const canvasRef = ref<InstanceType<typeof CompositionTiptapCanvas> | null>(null)
const selectedBlockId = ref<string | null>(null)
const inspectorTab = ref<'document' | 'selection' | 'share'>('document')
const rightPane = useRightPane()
const selectedBlock = computed<EditorNode | null>(() => {
  const id = selectedBlockId.value
  if (!id) return null
  for (const root of document.value.nodes) {
    if (root.id === id) return root
    const child = root.nodeType === 'question_group' ? root.children.find((c) => c.id === id) : undefined
    if (child) return child
  }
  return null
})
// 选中块时自动切到“所选”，取消选中回到“文稿”（与 Pages 的格式面板一致）。
watch(() => selectedBlock.value?.id ?? null, (id) => {
  if (id) inspectorTab.value = 'selection'
  else if (inspectorTab.value === 'selection') inspectorTab.value = 'document'
})
function onShowProperties() {
  inspectorTab.value = 'selection'
  rightPane.showInspector()
}
function updateSelectedBlockProps(nextProps: unknown) {
  if (selectedBlockId.value) canvasRef.value?.updateBlockProps(selectedBlockId.value, nextProps)
}

useAiScene().useSceneWhileMounted('composition_editor', () => ({
  composition_id: compositionId.value,
  scope: scope.value,
  title: composition.value?.title ?? null,
  revision: composition.value?.revision ?? null,
}))

// --- AI 待确认改动 ---
// 画布直接切到 after 文档（所见即所得的预览），这里只额外记住 before 快照与变更清单，
// 供「放弃」还原与横幅展示。pending 期间自动保存被挂起，用户点「应用」才真正落库。
const pendingAiEdit = ref<{ before: EditorDocument; changes: DocumentChange[]; summary: string } | null>(null)

function stagePendingAiEdit(next: EditorDocument, changes: DocumentChange[], summary: string) {
  pendingAiEdit.value = { before: document.value, changes, summary }
  document.value = next
}

function applyPendingAiEdit() {
  pendingAiEdit.value = null
  // 交还给自动保存，与用户手动编辑走完全相同的落库路径。
  autosaveNodes()
}

function discardPendingAiEdit() {
  const pending = pendingAiEdit.value
  if (!pending) return
  document.value = pending.before
  pendingAiEdit.value = null
}

useCompositionAiTools({
  getDocument: () => document.value,
  getTitle: () => title.value,
  getQuestionDisplay: () => questionDisplay.value,
  getNumberingEnabled: () => numberingEnabled.value,
  getScoringEnabled: () => scoringEnabled.value,
  canEdit: () => canWriteComposition(composition.value),
  hasPending: () => pendingAiEdit.value != null,
  stagePending: stagePendingAiEdit,
  loadQuestions: async (ids) => {
    // 冻结进节点前必须取实时题目内容（同 useAddQuestionsToComposition 的规则）。
    const page = await $api<QuestionPage>('/questions', { query: { ids, size: ids.length } })
    return page.items
  },
})

// 题目版本状态（question_id → 实时 revision/可用性），只用于 stale/deleted 标记，不渲染内容。
const questionStatus = ref<Map<number, QuestionRevisionStatus>>(new Map())
const questionGroupStatus = ref<QuestionGroupRevisionStatus[]>([])
const syncingNodes = ref(false)
const syncingQuestionGroups = ref(false)

// 面包屑：仅用于头部路径展示与导航，加载失败静默降级为空路径。
const folders = ref<CompositionFolder[]>([])
const folderBreadcrumbChain = computed(() =>
  folderBreadcrumb(folders.value, composition.value?.folder_id ?? null),
)
const ownerListBasePath = computed(() => {
  const comp = composition.value
  if (comp?.owner_type === 'team') return `/compositions/team/${comp.owner_id}`
  return '/compositions/me'
})
async function loadFolders() {
  const comp = composition.value
  if (!comp) return
  const ownerKey = comp.owner_type === 'team' ? (`team:${comp.owner_id}` as const) : 'me'
  try {
    folders.value = await api.listFoldersByOwner(ownerKey)
  } catch {
    folders.value = []
  }
}

// Toolbar location: Compositions / space / folders… / title (the title is the last crumb).
const { teams: editorTeams, loaded: editorTeamsLoaded, refreshTeams: refreshEditorTeams } = useTeams()
if (!editorTeamsLoaded.value) void refreshEditorTeams().catch(() => {})
const editorCrumbs = computed<ToolbarCrumb[]>(() => {
  const base = ownerListBasePath.value
  const comp = composition.value
  const rootLabel = comp?.owner_type === 'team'
    ? (editorTeams.value.find((team) => team.id === comp.owner_id)?.name ?? t('nav.teams'))
    : t('nav.myCompositions')
  return [
    { label: rootLabel, to: base },
    ...folderBreadcrumbChain.value.map(folder => ({ label: folder.name, to: `${base}?folder=${folder.id}` })),
  ]
})

const saving = computed(() => savingMeta.value || savingNodes.value)
// 最近一次保存失败（非冲突）；下次成功保存后清除。冲突另由 editConflict 表示。
const saveFailed = ref(false)
type SaveState = 'saving' | 'failed' | 'edited' | 'saved'
const saveState = computed<SaveState | null>(() => {
  if (!composition.value) return null
  if (saving.value) return 'saving'
  if (saveFailed.value || editConflict.value) return 'failed'
  return dirty.value ? 'edited' : 'saved'
})

const metaDirty = computed(
  () =>
    !!composition.value &&
    (title.value.trim() !== (composition.value.title ?? '') ||
      (description.value.trim() || '') !== (composition.value.description ?? '')),
)
const nodesDirty = computed(() => snapshotDocument(document.value) !== savedSnapshot.value)
const dirty = computed(() => metaDirty.value || nodesDirty.value)
// 存在过期题目（题库有更新但稿件仍是定格旧内容）。定稿不被阻止，仅提示。
const staleQuestionNodeIds = computed(() => collectStaleQuestionNodeIds(document.value, questionStatus.value))
const hasStaleQuestions = computed(() => staleQuestionNodeIds.value.length > 0)
const staleQuestionGroups = computed(() => questionGroupStatus.value.filter((status) => status.stale))
const hasStaleSources = computed(() => hasStaleQuestions.value || staleQuestionGroups.value.length > 0)
const questionGroupUpdateSummary = computed(() => {
  const statuses = staleQuestionGroups.value
  const stimulus = statuses.filter((status) =>
    !status.stimulus_available || status.stimulus_current_revision !== status.stimulus_pinned_revision)
  const structure = statuses.filter((status) => status.structure_changed)
  const questions = statuses.filter((status) => status.members.some((member) =>
    !member.available || member.current_revision !== member.pinned_revision))
  return {
    stimulus: stimulus.length,
    structure: structure.length,
    questions: questions.length,
  }
})
const staleQuestionGroupsMessage = computed(() => {
  const summary = questionGroupUpdateSummary.value
  const parts: string[] = []
  if (summary.stimulus) parts.push(t('compositionEditor.staleGroups.stimulus', { count: summary.stimulus }))
  if (summary.structure) parts.push(t('compositionEditor.staleGroups.structure', { count: summary.structure }))
  if (summary.questions) parts.push(t('compositionEditor.staleGroups.questions', { count: summary.questions }))
  return t('compositionEditor.staleGroups.message', {
    count: staleQuestionGroups.value.length,
    details: parts.join(t('compositionEditor.staleGroups.separator')),
  })
})
// 「来源有更新」横幅的说明：题目、材料题、未选用的新小题合成一句。
const sourcesNoticeDetail = computed(() => {
  const items: string[] = []
  if (staleQuestionNodeIds.value.length) items.push(t('compositionEditor.sources.questions', { count: staleQuestionNodeIds.value.length }))
  if (staleQuestionGroups.value.length) items.push(staleQuestionGroupsMessage.value)
  if (newStimulusQuestionCount.value) items.push(t('compositionEditor.staleGroups.newQuestions', { count: newStimulusQuestionCount.value }))
  return t('compositionEditor.sources.detail', {
    items: items.join(t('compositionEditor.sources.separator')),
    note: hasStaleSources.value ? t('compositionEditor.sources.frozen') : '',
  }).trim()
})
// 材料下新增了小题但尚未加入稿件：只提示，不算过期；在材料题内“添加小题”手动选用。
const newStimulusQuestionCount = computed(() =>
  questionGroupStatus.value.reduce((sum, status) => sum + status.new_question_ids.length, 0))
const numberingEnabled = computed(() => composition.value?.numbering_enabled ?? false)
const scoringEnabled = computed(() => composition.value?.scoring_enabled ?? false)
const questionDisplay = computed<Record<AnswerFieldKey, boolean>>(
  () => composition.value?.question_display ?? { answer: false, thinking: false, analysis: false, summary: false },
)
const scorableQuestions = computed(() => orderedScorableQuestions(document.value))
const totalScoreValue = computed(() => totalScore(document.value))

// 自动保存：标题/描述与正文节点各自去抖，静默等待到手停顿后再落库，替代手动点击保存。
// 保存中或本就不脏时跳过；标题为空/正文存在校验问题时也跳过，避免每次去抖窗口都弹错误提示。
const autosaveMeta = useDebounceFn(() => {
  if (!composition.value || saving.value || !metaDirty.value) return
  if (!title.value.trim()) return
  saveMeta({ silent: true })
}, 1000)

const autosaveNodes = useDebounceFn(() => {
  if (!composition.value || saving.value || !nodesDirty.value) return
  // AI 改动等着用户确认时绝不能落库 —— 否则「放弃」按钮形同虚设。
  if (pendingAiEdit.value) return
  if (collectDocumentIssues(document.value).length) return
  saveNodes({ silent: true })
}, 1400)

watch([title, description], () => {
  if (loading.value) return
  autosaveMeta()
})
watch(document, () => {
  if (loading.value) return
  autosaveNodes()
})

async function load() {
  loading.value = true
  // 重新加载会整份换掉文档，未确认的 AI 改动随之作废。
  pendingAiEdit.value = null
  try {
    const data = await api.getCompositionById(compositionId.value)
    composition.value = data
    title.value = data.title
    description.value = data.description ?? ''
    document.value = documentFromNodes(data.nodes ?? [])
    savedSnapshot.value = snapshotDocument(document.value)
    editConflict.value = false
    await loadSourceStatus()
  } catch {
    toast.error(t('compositions.toast.loadListFailed'))
    router.push('/compositions/me')
  } finally {
    loading.value = false
  }
}

// 拉取题目版本状态（stale/deleted 标记）；失败静默降级为无状态。
async function loadQuestionStatus() {
  if (!composition.value) return
  try {
    const list = await api.getQuestionRevisions(
      API_SUBJECT,
      scope.value,
      composition.value.id,
    )
    questionStatus.value = new Map(list.map((s) => [s.question_id, s]))
  } catch {
    // 状态获取失败时保持空 Map（不显示过期/删除标记，不影响冻结快照渲染）。
  }
}

async function loadQuestionGroupStatus() {
  if (!composition.value) return
  try {
    questionGroupStatus.value = await api.getQuestionGroupRevisions(
      API_SUBJECT,
      scope.value,
      composition.value.id,
    )
  } catch {
    questionGroupStatus.value = []
  }
}

async function loadSourceStatus() {
  await Promise.all([loadQuestionStatus(), loadQuestionGroupStatus()])
}

// keepalive 缓存下 onMounted 只会触发一次；用 onActivated 覆盖“离开又切回同一稿件”的重新加载。
onActivated(() => {
  load()
  loadFolders()
})
watch(compositionId, load)
watch(() => [composition.value?.owner_type, composition.value?.owner_id] as const, () => {
  void loadFolders()
})

async function saveMeta(opts?: { silent?: boolean }) {
  if (!composition.value || saving.value) return
  if (!title.value.trim()) {
    toast.error(t('compositionEditor.toast.titleRequired'))
    return
  }
  savingMeta.value = true
  try {
    const updated = await api.updateComposition(
      API_SUBJECT,
      scope.value,
      composition.value.id,
      {
        expected_revision: composition.value.revision,
        title: title.value.trim(),
        description: description.value.trim() || null,
      },
    )
    // 合并元数据并同步共享 revision，供后续 block 保存使用。
    composition.value = { ...composition.value, ...updated }
    title.value = updated.title
    description.value = updated.description ?? ''
    saveFailed.value = false
    if (!opts?.silent) toast.success(t('compositionEditor.toast.metaSaved'))
  } catch (err) {
    if (err instanceof CompositionConflictError && err.kind === 'revision') {
      // 与内容保存冲突采用同一策略：保留全部本地修改，由用户决定何时放弃并重载。
      editConflict.value = true
      toast.error(t('compositionEditor.toast.conflictUnsaved'))
    } else {
      saveFailed.value = true
      toast.error(t('common.saveFailed'))
    }
  } finally {
    savingMeta.value = false
  }
}

async function saveNodes(opts?: { silent?: boolean }) {
  if (!composition.value || saving.value) return
  const issues = collectDocumentIssues(document.value)
  if (issues.length) {
    if (!opts?.silent) toast.error(t('compositionEditor.toast.blockIssue', { issue: issues[0] }))
    return
  }
  savingNodes.value = true
  // 快照送存前的规范化形态：静默保存据此更新 savedSnapshot，避免把 await 期间的新输入误判为已保存。
  const sentSnapshot = snapshotDocument(document.value)
  try {
    const batchId = globalThis.crypto?.randomUUID?.()
    const payload = documentToReplaceRequest(document.value, composition.value.revision, batchId)
    const resp = await api.replaceNodes(
      API_SUBJECT,
      scope.value,
      composition.value.id,
      payload,
    )
    // 静默自动保存只回填元数据（revision/快照），不把服务端规范化副本回灌进编辑器——
    // 否则会触发整篇 setContent，打断连续输入并丢失光标。手动保存仍回灌做一次规范化对齐。
    if (opts?.silent) {
      savedSnapshot.value = sentSnapshot
    } else {
      document.value = documentFromNodes(resp.nodes)
      savedSnapshot.value = snapshotDocument(document.value)
    }
    composition.value = { ...composition.value, revision: resp.revision }
    editConflict.value = false
    saveFailed.value = false
    if (!opts?.silent) toast.success(t('compositionEditor.toast.contentSaved'))
    await loadSourceStatus()
  } catch (err) {
    if (err instanceof CompositionConflictError && err.kind === 'revision') {
      // 不静默覆盖本地改动：显示冲突条，由用户决定是否放弃本地重新加载。
      editConflict.value = true
      toast.error(t('compositionEditor.toast.contentConflictUnsaved'))
    } else {
      saveFailed.value = true
      toast.error(t('compositionEditor.toast.saveContentFailed'))
    }
  } finally {
    savingNodes.value = false
  }
}

// 同步 question 节点：刷新冻结快照并立即落库；有未保存修改时先存掉。
async function syncNodes(nodeIds: string[]) {
  if (!composition.value || syncingNodes.value) return
  if (!nodeIds.length || !(await ensureSaved())) return
  syncingNodes.value = true
  try {
    const resp = await api.syncQuestionNodes(
      API_SUBJECT,
      scope.value,
      composition.value.id,
      { expected_revision: composition.value.revision, node_ids: nodeIds },
    )
    document.value = documentFromNodes(resp.nodes)
    composition.value = { ...composition.value, revision: resp.revision }
    savedSnapshot.value = snapshotDocument(document.value)
    toast.success(t('compositionEditor.toast.questionsSynced', { count: nodeIds.length }))
    await loadSourceStatus()
  } catch (err) {
    if (err instanceof CompositionConflictError && err.kind === 'revision') {
      editConflict.value = true
      toast.error(t('compositionEditor.toast.syncConflict'))
    } else {
      toast.error(t('compositionEditor.toast.syncQuestionsFailed'))
    }
  } finally {
    syncingNodes.value = false
  }
}

// 待同步材料题中含本稿修改过的小题时，先让用户选择保留还是覆盖本地修改。
const groupSyncChoiceOpen = ref(false)

function staleGroupsHaveLocalEdits(): boolean {
  const ids = new Set(staleQuestionGroups.value.map((status) => status.node_id))
  return document.value.nodes.some(
    (node) => ids.has(node.id) && node.children.some((child) => child.locallyModified),
  )
}

async function syncQuestionGroups(localEdits?: 'keep' | 'overwrite') {
  if (!composition.value || syncingQuestionGroups.value) return
  const nodeIds = staleQuestionGroups.value.map((status) => status.node_id)
  if (!nodeIds.length || !(await ensureSaved())) return
  if (!localEdits) {
    if (staleGroupsHaveLocalEdits()) {
      groupSyncChoiceOpen.value = true
      return
    }
    if (!await confirmAction({ title: t('compositionEditor.confirm.syncGroups') })) return
  }
  groupSyncChoiceOpen.value = false
  syncingQuestionGroups.value = true
  try {
    const response = await api.syncQuestionGroupNodes(
      API_SUBJECT,
      scope.value,
      composition.value.id,
      {
        expected_revision: composition.value.revision,
        node_ids: nodeIds,
        ...(localEdits ? { local_edits: localEdits } : {}),
      },
    )
    document.value = documentFromNodes(response.nodes)
    composition.value = { ...composition.value, revision: response.revision }
    savedSnapshot.value = snapshotDocument(document.value)
    toast.success(t('compositionEditor.toast.groupsSynced', { count: nodeIds.length }))
    await loadSourceStatus()
  } catch (error) {
    if (error instanceof CompositionConflictError && error.kind === 'revision') {
      editConflict.value = true
      toast.error(t('compositionEditor.toast.syncGroupsConflict'))
    } else {
      toast.error(getApiErrorDetail(error, t('compositionEditor.toast.syncGroupsFailed')))
    }
  } finally {
    syncingQuestionGroups.value = false
  }
}

// 「来源有更新」横幅的“全部同步”：依次同步题目与材料题（各自会先保存未保存的修改）。
async function syncAllSources() {
  if (staleQuestionNodeIds.value.length) await syncNodes(staleQuestionNodeIds.value)
  if (staleQuestionGroups.value.length) await syncQuestionGroups()
}

function reloadFromServer() {
  load()
}

// --- 稿件内编辑题目：只改本稿 / 同步到题库 / 另存为新题，以及与题库更新的冲突处理 ---
interface QuestionNodeTarget {
  nodeId: string
  questionId: number
  snapshot: QuestionContentSnapshot
  groupMember: boolean
  // 从冲突框“重新编辑”进入：保存本地副本后还要确认题库最新版本，避免继续提示有更新。
  acknowledgeAfter?: boolean
}
const editTarget = ref<QuestionNodeTarget | null>(null)
const editOpen = ref(false)
const conflictTarget = ref<QuestionNodeTarget | null>(null)
const conflictOpen = ref(false)
const questionActionBusy = ref(false)

function findQuestionNode(nodeId: string): QuestionNodeTarget | null {
  for (const root of document.value.nodes) {
    for (const [node, groupMember] of [[root, false], ...root.children.map((c) => [c, true] as const)] as const) {
      if (node.id === nodeId && node.nodeType === 'question' && node.questionId != null && node.questionContent) {
        return { nodeId, questionId: node.questionId, snapshot: node.questionContent, groupMember }
      }
    }
  }
  return null
}

// 编辑/撤销/冲突处理都会直接落库并 bump revision：先把画布上的未保存修改存掉。
async function ensureSaved(): Promise<boolean> {
  // 自动保存可能正在进行：等它结束再补存剩余改动。
  while (saving.value) await new Promise((resolve) => setTimeout(resolve, 100))
  if (metaDirty.value) await saveMeta({ silent: true })
  if (nodesDirty.value) await saveNodes({ silent: true })
  if (dirty.value || editConflict.value) {
    // 说清楚为什么没存上：标题为空、内容校验问题，其余（冲突/网络）由冲突条或保存失败提示说明。
    const issue = collectDocumentIssues(document.value)[0]
    if (!title.value.trim()) toast.error(t('compositionEditor.toast.titleRequired'))
    else if (issue) toast.error(t('compositionEditor.toast.blockIssue', { issue }))
    else toast.error(t('compositionQuestionEdit.toast.saveFirst'))
    return false
  }
  return true
}

function applyNodesResponse(resp: { revision: number; nodes: CompositionNode[] }) {
  if (!composition.value) return
  document.value = documentFromNodes(resp.nodes)
  composition.value = { ...composition.value, revision: resp.revision }
  savedSnapshot.value = snapshotDocument(document.value)
}

async function runQuestionOp(
  op: (subjectId: number, revision: number) => Promise<{ revision: number; nodes: CompositionNode[] }>,
  successKey: string,
): Promise<boolean> {
  if (!composition.value) return false
  questionActionBusy.value = true
  try {
    applyNodesResponse(await op(API_SUBJECT, composition.value.revision))
    toast.success(t(successKey))
    await loadSourceStatus()
    return true
  } catch (err) {
    if (err instanceof CompositionConflictError && err.kind === 'revision') {
      editConflict.value = true
      toast.error(t('compositionEditor.toast.syncConflict'))
    } else {
      toast.error(getApiErrorDetail(err, t('common.saveFailed')))
    }
    return false
  } finally {
    questionActionBusy.value = false
  }
}

const syncQuestionNode = (nodeId: string, successKey: string) =>
  runQuestionOp(
    (sid, revision) => api.syncQuestionNodes(sid, scope.value, compositionId.value, {
      expected_revision: revision, node_ids: [nodeId],
    }),
    successKey,
  )

async function handleQuestionAction(action: QuestionNodeAction, nodeId: string) {
  const target = findQuestionNode(nodeId)
  if (!target || questionActionBusy.value) return
  if (action === 'revert' && !await confirmAction({ title: t('compositionQuestionEdit.revertConfirm'), confirmLabel: t('confirm.revert'), destructive: true })) return
  if (!(await ensureSaved())) return
  if (action === 'edit') {
    editTarget.value = target
    editOpen.value = true
  } else if (action === 'revert') {
    await syncQuestionNode(nodeId, 'compositionQuestionEdit.toast.reverted')
  } else {
    conflictTarget.value = target
    conflictOpen.value = true
  }
}

async function onEditSaveLocal(content: QuestionContentSnapshot) {
  const target = editTarget.value
  if (!target) return
  const ok = await runQuestionOp(
    (sid, revision) => api.editQuestionNode(sid, scope.value, compositionId.value, {
      expected_revision: revision, node_id: target.nodeId, content,
    }),
    'compositionQuestionEdit.toast.savedLocal',
  )
  if (!ok) return
  editOpen.value = false
  if (target.acknowledgeAfter) {
    await runQuestionOp(
      (sid, revision) => api.acknowledgeQuestionUpdates(sid, scope.value, compositionId.value, {
        expected_revision: revision, node_ids: [target.nodeId],
      }),
      'compositionQuestionEdit.toast.savedLocal',
    )
  }
}

async function onEditSavedToBank() {
  const target = editTarget.value
  if (!target) return
  editOpen.value = false
  // 题库已更新：把本节点刷新为题库最新内容（同时清除本地修改标记）。
  await syncQuestionNode(target.nodeId, 'compositionQuestionEdit.toast.savedToBank')
}

async function onEditSavedAsNew(question: Question) {
  const target = editTarget.value
  if (!target) return
  editOpen.value = false
  // 节点改指新题；question_id 变化时服务端按新题重新冻结内容。
  document.value = {
    nodes: document.value.nodes.map((node) => node.id === target.nodeId
      ? {
          ...node,
          questionId: question.id,
          questionRevision: question.content_revision,
          questionContent: questionContentSnapshotFromQuestion(question),
          locallyModified: false,
        }
      : node),
  }
  await saveNodes()
  if (!dirty.value) toast.success(t('compositionQuestionEdit.toast.savedAsNew'))
}

async function onConflictOverwrite() {
  const target = conflictTarget.value
  if (!target) return
  if (await syncQuestionNode(target.nodeId, 'compositionQuestionEdit.toast.overwritten')) conflictOpen.value = false
}

async function onConflictIgnore() {
  const target = conflictTarget.value
  if (!target) return
  const ok = await runQuestionOp(
    (sid, revision) => api.acknowledgeQuestionUpdates(sid, scope.value, compositionId.value, {
      expected_revision: revision, node_ids: [target.nodeId],
    }),
    'compositionQuestionEdit.toast.ignored',
  )
  if (ok) conflictOpen.value = false
}

function onConflictReEdit(latest: QuestionContentSnapshot) {
  const target = conflictTarget.value
  if (!target) return
  conflictOpen.value = false
  editTarget.value = { ...target, snapshot: latest, acknowledgeAfter: true }
  editOpen.value = true
}

// 题号开关：即时持久化（bump revision）；开启且无题号时本地按全局顺序预填，待“保存内容”落库。
// 关闭题号时若赋分已开启，一并级联关闭（后端同样强制该不变量，此处仅为前端即时反馈）。
async function toggleNumbering(value: boolean) {
  if (!composition.value || saving.value) return
  savingMeta.value = true
  try {
    const updated = await api.updateComposition(
      API_SUBJECT,
      scope.value,
      composition.value.id,
      {
        expected_revision: composition.value.revision,
        numbering_enabled: value,
        ...(!value && scoringEnabled.value ? { scoring_enabled: false } : {}),
      },
    )
    composition.value = { ...composition.value, ...updated }
    if (value && !hasAnyQuestionNumber(document.value)) {
      // 补齐题号后同步重建各 question_details 模块的 answer_item 归属，避免其题号解析对象过期。
      document.value = normalizeDocument(applyQuestionNumbers(document.value, 'global'))
    }
  } catch (err) {
    if (err instanceof CompositionConflictError && err.kind === 'revision') {
      editConflict.value = true
      toast.error(t('compositionEditor.toast.conflictUnsaved'))
    } else {
      toast.error(t('common.saveFailed'))
    }
  } finally {
    savingMeta.value = false
  }
}

// 赋分开关：即时持久化（bump revision）；要求题号已开启，否则前端直接拦截不发请求。
async function toggleScoring(value: boolean) {
  if (!composition.value || saving.value) return
  if (value && !numberingEnabled.value) {
    toast.error(t('compositionEditor.toast.enableNumberingFirst'))
    return
  }
  savingMeta.value = true
  try {
    const updated = await api.updateComposition(
      API_SUBJECT,
      scope.value,
      composition.value.id,
      { expected_revision: composition.value.revision, scoring_enabled: value },
    )
    composition.value = { ...composition.value, ...updated }
  } catch (err) {
    if (err instanceof CompositionConflictError && err.kind === 'revision') {
      editConflict.value = true
      toast.error(t('compositionEditor.toast.conflictUnsaved'))
    } else {
      toast.error(t('common.saveFailed'))
    }
  } finally {
    savingMeta.value = false
  }
}

// 单题（或选项匹配空位）分值：仅改本地文档 props，经“保存内容”落库（与题号同一持久化路径）。
function updateQuestionScore(nodeId: string, score: number | null, slotId?: string) {
  const node = documentQuestionNodes(document.value).find((n) => n.id === nodeId)
  if (!node) return
  const props = slotId ? questionPropsWithSlot(node, slotId, { score }) : questionPropsWithScore(node, score)
  document.value = patchNode(document.value, nodeId, { props })
}

// 主题库：只影响选题器默认题库与 AI 上下文，不约束跨题库选题；即时持久化。
const NO_BANK = '__none__'
const defaultBankValue = computed(() =>
  composition.value?.default_subject_id != null ? String(composition.value.default_subject_id) : NO_BANK,
)
const ownerLabel = computed(() => {
  const comp = composition.value
  if (!comp) return ''
  if (comp.owner_type === 'team') {
    return editorTeams.value.find((team) => team.id === comp.owner_id)?.name ?? t('nav.teams')
  }
  return comp.my_role === 'owner' ? t('nav.myCompositions') : t('compositionPanels.info.ownerOtherUser')
})
async function changeDefaultBank(value: unknown) {
  if (!composition.value || saving.value) return
  const next = value === NO_BANK || value == null ? null : Number(value)
  if (next === composition.value.default_subject_id) return
  savingMeta.value = true
  try {
    const updated = await api.updateComposition(API_SUBJECT, scope.value, composition.value.id, {
      expected_revision: composition.value.revision,
      default_subject_id: next,
    })
    composition.value = { ...composition.value, ...updated }
  } catch (err) {
    if (err instanceof CompositionConflictError && err.kind === 'revision') {
      editConflict.value = true
      toast.error(t('compositionEditor.toast.conflictUnsaved'))
    } else {
      toast.error(getApiErrorDetail(err, t('common.saveFailed')))
    }
  } finally {
    savingMeta.value = false
  }
}

// 转移归属后整份重新加载（角色、文件夹、受众都可能变化），并换到新归属的路由段。
async function onTransferred(updated: CompositionDetail | { id: number; owner_type: 'user' | 'team' }) {
  await router.replace(compositionDetailPath(updated))
  await load()
  void loadFolders()
}

// --- 创建副本 ---
const duplicateOpen = ref(false)
const hasRestrictedNodes = computed(() => (composition.value?.nodes ?? []).some((node) => node.restricted))
function onDuplicated(result: { id: number; owner_type: 'user' | 'team' }) {
  toast.success(t('compositions.duplicate.copied'), {
    action: { label: t('compositions.duplicate.open'), onClick: () => router.push(compositionDetailPath(result)) },
  })
}

// 题目显示：全局字段开关即时持久化（bump revision）。
async function toggleDisplayField(key: AnswerFieldKey, value: boolean) {
  if (!composition.value || saving.value) return
  savingMeta.value = true
  try {
    const updated = await api.updateComposition(
      API_SUBJECT,
      scope.value,
      composition.value.id,
      {
        expected_revision: composition.value.revision,
        question_display: { ...questionDisplay.value, [key]: value },
      },
    )
    composition.value = { ...composition.value, ...updated }
  } catch (err) {
    if (err instanceof CompositionConflictError && err.kind === 'revision') {
      editConflict.value = true
      toast.error(t('compositionEditor.toast.conflictUnsaved'))
    } else {
      toast.error(t('common.saveFailed'))
    }
  } finally {
    savingMeta.value = false
  }
}

// 自动填充题号（一次性，覆盖已有）：仅改本地文档，经“保存内容”落库。
const groupByTypeLabels = computed<Record<GroupTypeKey, string>>(() => ({
  single_choice: t('questions.types.singleChoice'),
  multiple_choice: t('questions.types.multipleChoice'),
  true_false: t('questions.types.trueFalse'),
  fill_in_the_blank: t('questions.types.fillInTheBlank'),
  option_matching: t('questions.types.optionMatching'),
  free_response: t('questions.types.freeResponse'),
  question_group: t('compositionEditor.groupByType.types.questionGroup'),
  other: t('compositionEditor.groupByType.types.other'),
}))

async function groupByQuestionType() {
  const impact = inspectGroupByTypeImpact(document.value)
  if (!impact.hasQuestions) return

  if (impact.lostMidNodesCount > 0) {
    const details: string[] = []
    if (impact.lostHeadingsCount > 0) {
      details.push(t('compositionEditor.groupByType.lostHeadings', { count: impact.lostHeadingsCount }))
    }
    if (impact.lostRichTextCount > 0) {
      details.push(t('compositionEditor.groupByType.lostRichTexts', { count: impact.lostRichTextCount }))
    }
    if (impact.lostPageBreaksCount > 0) {
      details.push(t('compositionEditor.groupByType.lostPageBreaks', { count: impact.lostPageBreaksCount }))
    }
    const ok = await confirmAction({
      title: t('compositionEditor.groupByType.confirmTitle'),
      description: t('compositionEditor.groupByType.confirmDescription', {
        details: details.join('、'),
      }),
      confirmLabel: t('compositionEditor.groupByType.confirmAction'),
    })
    if (!ok) return
  }

  const previousDocument = document.value
  selectedBlockId.value = null
  document.value = groupDocumentByQuestionType(previousDocument, {
    labels: groupByTypeLabels.value,
    locale: locale.value,
  })
  undoToast(t('compositionEditor.groupByType.done'), async () => {
    selectedBlockId.value = null
    document.value = previousDocument
  })
}

async function autofillNumbers(mode: NumberingMode) {
  if (!composition.value) return
  if (
    hasAnyQuestionNumber(document.value) &&
    !await confirmAction({ title: t('compositionEditor.confirm.autofillNumbers') })
  ) {
    return
  }
  document.value = normalizeDocument(applyQuestionNumbers(document.value, mode))
}

// --- 定稿（冻结当前 revision 为不可变版本） ---
const finalizeOpen = ref(false)
const finalizeLabel = ref('')
const preferredExportFormat = ref<'docx' | 'latex'>('docx')
const finalizing = ref(false)
const historyOpen = ref(false)
const historyTab = ref<'versions' | 'activity'>('versions')
const historySheet = ref<InstanceType<typeof CompositionHistorySheet> | null>(null)

// --- 头部快捷下载：懒加载最新定稿版本摘要（不含 snapshot），避免为下载多拉一份完整快照 ---
const downloadMenuOpen = ref(false)
const latestVersion = ref<CompositionVersionSummary | null>(null)
const latestVersionLoading = ref(false)
const latestVersionLoaded = ref(false)

async function loadLatestVersion() {
  if (!composition.value) return
  latestVersionLoading.value = true
  try {
    const list = await api.listVersions(API_SUBJECT, scope.value, composition.value.id)
    latestVersion.value = list.length ? list[list.length - 1]! : null
    latestVersionLoaded.value = true
  } catch {
    latestVersion.value = null
  } finally {
    latestVersionLoading.value = false
  }
}

watch(downloadMenuOpen, (isOpen) => {
  if (isOpen && !latestVersionLoaded.value) loadLatestVersion()
})

// 草稿是否已经领先于最新定稿版本（有未保存改动，或已保存但还没重新定稿）——
// 提醒用户："下载"拿到的是冻结的旧内容，不是当前看到的草稿。
const draftAheadOfLatestVersion = computed(() => {
  if (!composition.value || !latestVersion.value) return false
  return dirty.value || composition.value.revision !== latestVersion.value.source_revision
})

function quickDownload(format: CompositionExportFormat) {
  if (!composition.value || !latestVersion.value) return
  exportApi.downloadVersion({
    subjectId: API_SUBJECT,
    scope: scope.value,
    compositionId: latestVersion.value.composition_id,
    versionNo: latestVersion.value.version_no,
    title: latestVersion.value.title,
    format,
  })
}

function goFinalizeFromDownloadMenu() {
  downloadMenuOpen.value = false
  openFinalize()
}

async function openFinalize() {
  // 定稿冻结的是已保存的修订版本：先把正在编辑的内容存掉。
  if (!(await ensureSaved())) return
  finalizeLabel.value = ''
  preferredExportFormat.value = exportApi.lastFormat()
  finalizeOpen.value = true
}

async function doFinalize(downloadFormat?: 'docx' | 'latex') {
  if (!composition.value || finalizing.value) return
  finalizing.value = true
  try {
    const version = await api.finalizeVersion(
      API_SUBJECT,
      scope.value,
      composition.value.id,
      {
        expected_revision: composition.value.revision,
        label: finalizeLabel.value.trim() || null,
      },
    )
    // 定稿不改动本地 revision；仅刷新版本缓存，不强行弹开历史抽屉遮挡画布。
    finalizeOpen.value = false
    latestVersionLoaded.value = false
    const quickFormat = exportApi.lastFormat()
    // Finalizing is a milestone: summarize the result instead of a bare "done".
    const questionCount = scorableQuestions.value.length
    const summary = scoringEnabled.value
      ? t('moments.finalized.summaryWithScore', { count: questionCount, score: totalScoreValue.value })
      : t('moments.finalized.summary', { count: questionCount })
    const firstFinalize = !moments.hasSeen('first-finalize')
    moments.markSeen('first-finalize')
    const finalizedTitle = firstFinalize
      ? t('moments.finalized.firstTitle', { version: version.version_no })
      : t('compositionEditor.toast.finalized', { version: version.version_no })

    if (downloadFormat) {
      exportApi.downloadVersion({
        subjectId: API_SUBJECT,
        scope: scope.value,
        compositionId: composition.value.id,
        versionNo: version.version_no,
        title: version.title,
        format: downloadFormat,
      })
      if (firstFinalize) moments.celebrate(finalizedTitle, { description: summary })
      else toast.success(finalizedTitle, { description: summary })
    } else {
      const finalizedOptions = {
        description: summary,
        action: {
          label: quickFormat === 'latex' ? t('compositionEditor.download.latex') : t('compositionEditor.download.word'),
          onClick: () => {
            if (!composition.value) return
            exportApi.downloadVersion({
              subjectId: API_SUBJECT,
              scope: scope.value,
              compositionId: composition.value.id,
              versionNo: version.version_no,
              title: version.title,
              format: quickFormat,
            })
          },
        },
      }
      if (firstFinalize) moments.celebrate(finalizedTitle, finalizedOptions)
      else toast.success(finalizedTitle, finalizedOptions)
    }
    historyTab.value = 'versions'
    if (historyOpen.value) historySheet.value?.refresh()
  } catch (err) {
    if (err instanceof CompositionConflictError && err.kind === 'revision') {
      // 定稿 revision 冲突：保留本地内容并复用现有冲突条。
      finalizeOpen.value = false
      editConflict.value = true
      toast.error(t('compositionEditor.toast.finalizeConflict'))
    } else {
      toast.error(t('compositionEditor.toast.finalizeFailed'))
    }
  } finally {
    finalizing.value = false
  }
}

// --- 布置:把稿件作为考试 / 作业 / 练习布置给班级或学生 ---
const assigning = ref(false)

/**
 * 从编辑页布置:
 * - 最新定稿与当前草稿一致时,直接带着该定稿进入布置;
 * - 草稿领先于最新定稿(或从未定稿)时,先确认“将定稿为 vN”,定稿后再进入布置,
 *   避免静默生成新版本(docs/specs/teaching-loop.md §7.7)。
 * 团队稿件默认布置到该团队空间。
 */
async function assignFromEditor() {
  if (!composition.value || assigning.value) return
  if (!(await ensureSaved())) return
  assigning.value = true
  try {
    await loadLatestVersion()
    const comp = composition.value
    let versionId = latestVersion.value?.id ?? null
    if (versionId == null || draftAheadOfLatestVersion.value) {
      const nextNo = (latestVersion.value?.version_no ?? 0) + 1
      const ok = await confirmAction({
        title: t('compositionEditor.assign.confirmTitle', { version: nextNo }),
        description: t('compositionEditor.assign.confirmDescription', { version: nextNo }),
        confirmLabel: t('compositionEditor.assign.confirm'),
      })
      if (!ok) return
      const version = await api.finalizeVersion(API_SUBJECT, scope.value, comp.id, {
        expected_revision: comp.revision,
        label: null,
      })
      latestVersionLoaded.value = false
      versionId = version.id
    }
    await router.push({
      path: '/assessments',
      query: {
        compositionVersionId: String(versionId),
        title: comp.title,
        ...(comp.owner_type === 'team' ? { space: `team:${comp.owner_id}` } : {}),
      },
    })
  } catch (err) {
    if (err instanceof CompositionConflictError && err.kind === 'revision') {
      editConflict.value = true
      toast.error(t('compositionEditor.toast.finalizeConflict'))
    } else {
      toast.error(t('compositionEditor.toast.finalizeFailed'))
    }
  } finally {
    assigning.value = false
  }
}

// --- 离开前提示未保存修改 ---
function beforeUnloadHandler(e: BeforeUnloadEvent) {
  if (dirty.value) {
    e.preventDefault()
    e.returnValue = ''
  }
}
onMounted(() => window.addEventListener('beforeunload', beforeUnloadHandler))
onBeforeUnmount(() => window.removeEventListener('beforeunload', beforeUnloadHandler))

onBeforeRouteLeave(async () => {
  if (dirty.value && !await confirmAction({ title: t('compositionEditor.confirm.leaveUnsaved'), confirmLabel: t('confirm.leave'), destructive: true })) {
    return false
  }
  return true
})
</script>

<template>
  <!-- 稿件名只用于文件名、列表与面包屑，不在纸面上：在工具栏就地改名（检查器“信息”里也可改） -->
  <PageHeader
    :title="title.trim() || composition?.title || t('compositionEditor.fallbackTitle')"
    :breadcrumbs="editorCrumbs"
    :title-editable="!!composition"
    @rename="title = $event"
  >
    <template #leading>
      <!-- 平时安静（灰色）；只有真的没存上时才用警告色 -->
      <span class="hidden shrink-0 items-center gap-1.5 text-footnote sm:flex" :class="saveState === 'failed' ? 'text-warning' : 'text-muted-foreground'" role="status">
        <template v-if="saveState === 'saving'"><Spinner class="size-3" />{{ t('compositionEditor.saving') }}</template>
        <template v-else-if="saveState === 'failed'"><AlertTriangle class="size-3.5" />{{ t('compositionEditor.saveFailed') }}</template>
        <template v-else-if="saveState === 'edited'">{{ t('compositionEditor.edited') }}</template>
        <template v-else-if="saveState === 'saved'">{{ t('common.saved') }}</template>
      </span>
    </template>
    <template #actions>
    <Button variant="ghost" size="sm" :disabled="!composition" :title="t('compositionEditor.history')" :aria-label="t('compositionEditor.history')" @click="historyOpen = true">
      <History class="h-4 w-4 sm:mr-1.5" />
      <span class="hidden sm:inline">{{ t('compositionEditor.history') }}</span>
    </Button>
    <DropdownMenu>
      <DropdownMenuTrigger as-child>
        <Button variant="ghost" size="icon-sm" :disabled="!composition" :aria-label="t('common.moreActions')">
          <MoreHorizontal class="size-4" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem @click="duplicateOpen = true">
          <Copy class="mr-2 size-4" />{{ t('compositions.actions.duplicate') }}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
    <DropdownMenu v-model:open="downloadMenuOpen">
      <DropdownMenuTrigger as-child>
        <Button size="sm" variant="outline" :disabled="!composition">
          <Download class="mr-2 h-4 w-4" /> {{ t('compositionEditor.download.label') }}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuLabel v-if="latestVersionLoading" class="text-xs text-muted-foreground">{{ t('common.loading') }}</DropdownMenuLabel>
        <template v-else-if="latestVersion">
          <DropdownMenuLabel class="text-xs text-muted-foreground">{{ t('compositionEditor.download.latestVersion', { version: latestVersion.version_no }) }}</DropdownMenuLabel>
          <div
            v-if="draftAheadOfLatestVersion"
            class="flex items-start gap-1.5 px-2 py-1.5 text-xs text-warning"
          >
            <AlertTriangle class="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>{{ t('compositionEditor.download.draftAhead') }}</span>
          </div>
          <DropdownMenuItem
            :disabled="exportApi.isExporting(latestVersion.composition_id, latestVersion.version_no, 'docx')"
            @click="quickDownload('docx')"
          >
            <Spinner
              v-if="exportApi.isExporting(latestVersion.composition_id, latestVersion.version_no, 'docx')"
              class="mr-2 h-4 w-4"
            />
            {{ t('compositionEditor.download.word') }}
          </DropdownMenuItem>
          <DropdownMenuItem
            :disabled="exportApi.isExporting(latestVersion.composition_id, latestVersion.version_no, 'latex')"
            @click="quickDownload('latex')"
          >
            <Spinner
              v-if="exportApi.isExporting(latestVersion.composition_id, latestVersion.version_no, 'latex')"
              class="mr-2 h-4 w-4"
            />
            {{ t('compositionEditor.download.latex') }}
          </DropdownMenuItem>
          <ExportStudentFieldsItem />
          <template v-if="draftAheadOfLatestVersion">
            <DropdownMenuSeparator />
            <DropdownMenuItem @click="goFinalizeFromDownloadMenu">
              <CheckCircle2 class="mr-2 h-4 w-4" /> {{ t('compositionEditor.download.finalizeFirst') }}
            </DropdownMenuItem>
          </template>
        </template>
        <DropdownMenuLabel v-else class="text-xs text-muted-foreground">{{ t('compositionEditor.download.noVersion') }}</DropdownMenuLabel>
      </DropdownMenuContent>
    </DropdownMenu>
    <Button
      v-if="scoringEnabled"
      size="sm"
      variant="outline"
      :disabled="!composition || finalizing || assigning"
      @click="assignFromEditor"
    >
      <Spinner v-if="assigning" class="mr-2 h-4 w-4" />
      <ClipboardCheck v-else class="mr-2 h-4 w-4" />
      {{ t('compositionEditor.assign.button') }}
    </Button>
    <TooltipProvider :delay-duration="300">
      <Tooltip>
        <TooltipTrigger as-child>
          <Button size="sm" :disabled="!composition || finalizing" @click="openFinalize">
            <CheckCircle2 class="mr-2 h-4 w-4" /> {{ t('compositionEditor.finalize.button') }}
          </Button>
        </TooltipTrigger>
        <TooltipContent>{{ t('compositionEditor.finalize.tooltip') }}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
    </template>
  </PageHeader>

  <div class="flex flex-1 flex-col">
    <div v-if="loading" class="flex justify-center py-16">
      <Spinner class="h-6 w-6 text-muted-foreground" />
    </div>

    <template v-else-if="composition">
      <OnboardingHintBanner
        hint-key="hint-composition-editor"
        :message="t('onboardingGuide.hint.composition', { inspectorKey: altModKey('I') })"
        class="mx-4 mt-3"
      />
      <CompositionTiptapCanvas
        class="flex-1"
        ref="canvasRef"
        v-model:document="document"
        v-model:selected-block-id="selectedBlockId"
        :subject-id="bankId"
        :scope="scope"
        :composition-id="compositionId"
        :numbering-enabled="numberingEnabled"
        :scoring-enabled="scoringEnabled"
        :global-display-fields="questionDisplay"
      :question-status="questionStatus"
      :syncing="syncingNodes || questionActionBusy"
      @sync="syncNodes"
      @question-action="handleQuestionAction"
      @show-properties="onShowProperties"
    >
      <!-- 编辑器提示：固定在纸面上方，顺序 冲突 → AI 改动 → 来源更新，样式一致 -->
      <template #notices>
        <div
          v-if="editConflict"
          class="flex items-center gap-3 rounded-md border border-warning/30 bg-warning-soft px-4 py-3 text-sm"
          role="alert"
        >
          <AlertTriangle class="h-4 w-4 shrink-0 text-warning" />
          <span class="flex-1">{{ t('compositionEditor.conflictBanner') }}</span>
          <Button size="sm" variant="outline" @click="reloadFromServer">
            <RefreshCw class="mr-2 h-4 w-4" /> {{ t('compositionEditor.reloadDiscardLocal') }}
          </Button>
        </div>

        <CompositionAiChangesBar
          v-if="pendingAiEdit"
          :summary="pendingAiEdit.summary"
          :changes="pendingAiEdit.changes"
          @apply="applyPendingAiEdit"
          @discard="discardPendingAiEdit"
        />

        <div
          v-if="hasStaleSources || newStimulusQuestionCount"
          class="flex flex-wrap items-center gap-3 rounded-md border border-warning/30 bg-warning-soft px-4 py-3 text-sm"
        >
          <RefreshCw class="h-4 w-4 shrink-0 text-warning" />
          <div class="flex min-w-0 flex-1 flex-col">
            <span class="font-medium">{{ t('compositionEditor.sources.title') }}</span>
            <span class="text-footnote text-muted-foreground">{{ sourcesNoticeDetail }}</span>
          </div>
          <Button v-if="hasStaleSources" size="sm" variant="outline" :disabled="syncingNodes || syncingQuestionGroups || questionActionBusy" @click="syncAllSources">
            <Spinner v-if="syncingNodes || syncingQuestionGroups" class="mr-2 h-4 w-4" />
            <RefreshCw v-else class="mr-2 h-4 w-4" />{{ t('compositionEditor.sources.syncAll') }}
          </Button>
        </div>
      </template>
    </CompositionTiptapCanvas>
    </template>
  </div>

  <!-- 页面自己的 Inspector：“文稿”是整稿设置，“所选”是当前选中块的属性。 -->
  <Inspector v-if="composition" :title="t('compositionPanels.inspectorTitle')">
    <div class="space-y-4 p-4">
      <Tabs v-model="inspectorTab">
        <TabsList class="w-full">
          <TabsTrigger value="document" class="flex-1">{{ t('compositionPanels.tabs.document') }}</TabsTrigger>
          <TabsTrigger value="selection" class="flex-1" :disabled="!selectedBlock">{{ t('compositionPanels.tabs.selection') }}</TabsTrigger>
          <TabsTrigger value="share" class="flex-1">{{ t('compositionPanels.tabs.share') }}</TabsTrigger>
        </TabsList>
      </Tabs>
      <CompositionSharePanel
        v-if="inspectorTab === 'share'"
        :composition="composition"
        @transferred="onTransferred"
      />
      <CompositionBlockInspector
        v-else-if="inspectorTab === 'selection' && selectedBlock"
        :node="selectedBlock"
        :global-fields="questionDisplay"
        :disabled="!!pendingAiEdit"
        @update:props="updateSelectedBlockProps"
      />
      <template v-else>
        <section class="space-y-3" :aria-label="t('compositionPanels.info.title')">
          <div class="space-y-1.5">
            <Label for="composition-name" class="text-callout font-medium">{{ t('compositionPanels.info.name') }}</Label>
            <Input
              id="composition-name"
              v-model="title"
              :placeholder="t('compositions.form.titlePlaceholder')"
              maxlength="200"
              @blur="title = title.trim() || composition.title"
            />
          </div>
          <div class="space-y-1.5">
            <Label for="composition-description" class="text-callout font-medium">{{ t('compositionPanels.info.description') }}</Label>
            <Textarea
              id="composition-description"
              v-model="description"
              :placeholder="t('compositionPanels.info.descriptionPlaceholder')"
              rows="3"
              class="resize-none"
            />
          </div>
          <p class="text-footnote text-muted-foreground">{{ t('compositionPanels.info.hint') }}</p>
          <div class="flex items-center justify-between gap-3 text-callout">
            <span class="font-medium">{{ t('compositionPanels.info.owner') }}</span>
            <span class="truncate text-muted-foreground">{{ ownerLabel }}</span>
          </div>
          <div class="space-y-1.5">
            <Label class="text-callout font-medium">{{ t('compositionPanels.info.defaultBank') }}</Label>
            <Select
              :model-value="defaultBankValue"
              :disabled="saving || !canWriteComposition(composition)"
              @update:model-value="changeDefaultBank"
            >
              <SelectTrigger class="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem :value="NO_BANK">{{ t('compositions.noDefaultBank') }}</SelectItem>
                <SelectItem v-for="s in subjects" :key="s.id" :value="String(s.id)">{{ s.name }}</SelectItem>
              </SelectContent>
            </Select>
            <p class="text-footnote text-muted-foreground">{{ t('compositionPanels.info.defaultBankHint') }}</p>
          </div>
        </section>
        <Separator />
        <CompositionOutline :document="document" @group-by-type="groupByQuestionType" />
        <Separator />
        <CompositionNumberingPanel
          :enabled="numberingEnabled"
          :disabled="saving"
          @update:enabled="toggleNumbering"
          @autofill="autofillNumbers"
        />
        <Separator />
        <CompositionScoringPanel
          :enabled="scoringEnabled"
          :numbering-enabled="numberingEnabled"
          :disabled="saving"
          :items="scorableQuestions"
          @update:enabled="toggleScoring"
          @update-score="updateQuestionScore"
        />
        <Separator />
        <CompositionQuestionDisplayPanel
          :fields="questionDisplay"
          :disabled="saving"
          @toggle="toggleDisplayField"
        />
      </template>
    </div>
  </Inspector>

  <CompositionQuestionEditDialog
    v-if="editTarget"
    v-model:open="editOpen"
    :subject-id="bankId"
    :composition-scope="scope"
    :question-id="editTarget.questionId"
    :snapshot="editTarget.snapshot"
    :group-member="editTarget.groupMember"
    @save-local="onEditSaveLocal"
    @saved-to-bank="onEditSavedToBank"
    @saved-as-new="onEditSavedAsNew"
  />
  <CompositionQuestionConflictDialog
    v-if="conflictTarget"
    v-model:open="conflictOpen"
    :question-id="conflictTarget.questionId"
    :local="conflictTarget.snapshot"
    :busy="questionActionBusy"
    @overwrite="onConflictOverwrite"
    @ignore="onConflictIgnore"
    @re-edit="onConflictReEdit"
  />

  <!-- 材料题同步：含本稿修改过的小题时选择保留或覆盖 -->
  <Dialog v-model:open="groupSyncChoiceOpen">
    <DialogContent>
      <DialogHeader>
        <DialogTitle>{{ t('compositionQuestionEdit.groupSync.title') }}</DialogTitle>
        <DialogDescription>{{ t('compositionQuestionEdit.groupSync.description') }}</DialogDescription>
      </DialogHeader>
      <DialogFooter class="gap-2">
        <Button variant="outline" @click="groupSyncChoiceOpen = false">{{ t('common.cancel') }}</Button>
        <Button variant="outline" :disabled="syncingQuestionGroups" @click="syncQuestionGroups('overwrite')">
          {{ t('compositionQuestionEdit.groupSync.overwrite') }}
        </Button>
        <Button :disabled="syncingQuestionGroups" @click="syncQuestionGroups('keep')">
          {{ t('compositionQuestionEdit.groupSync.keep') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>

  <!-- 定稿对话框 -->
  <Dialog v-model:open="finalizeOpen">
    <DialogContent>
      <DialogHeader>
        <DialogTitle>{{ t('compositionEditor.finalize.dialogTitle') }}</DialogTitle>
        <DialogDescription>
          {{ t('compositionEditor.finalize.dialogDescription') }}
        </DialogDescription>
      </DialogHeader>
      <div class="space-y-2">
        <Label>{{ t('compositionEditor.finalize.labelLabel') }}</Label>
        <Input v-model="finalizeLabel" :placeholder="t('compositionEditor.finalize.labelPlaceholder')" maxlength="200" />
      </div>
      <div
        v-if="hasStaleSources"
        class="flex items-start gap-2 rounded-md border border-warning/30 bg-warning-soft px-3 py-2 text-xs"
      >
        <AlertTriangle class="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
        <span>{{ t('compositionEditor.finalize.staleWarning') }}</span>
      </div>
      <DialogFooter class="flex-wrap justify-between gap-2 sm:justify-between">
        <Button variant="ghost" :disabled="finalizing" @click="finalizeOpen = false">{{ t('common.cancel') }}</Button>
        <div class="flex items-center gap-2">
          <Button variant="outline" :disabled="finalizing" @click="doFinalize()">
            <CheckCircle2 class="mr-2 h-4 w-4" />
            {{ t('compositionEditor.finalize.onlyFinalize') }}
          </Button>
          <ButtonGroup>
            <Button :disabled="finalizing" class="pr-2.5" @click="doFinalize(preferredExportFormat)">
              <Spinner v-if="finalizing" class="mr-2 h-4 w-4" />
              <Download v-else class="mr-2 h-4 w-4" />
              {{ preferredExportFormat === 'latex' ? t('compositionEditor.finalize.finalizeAndLatex') : t('compositionEditor.finalize.finalizeAndWord') }}
            </Button>
            <ButtonGroupSeparator class="bg-primary-foreground/30" />
            <DropdownMenu>
              <DropdownMenuTrigger as-child>
                <Button
                  size="icon"
                  class="w-8 px-0 pr-0.5"
                  :disabled="finalizing"
                  :aria-label="t('compositionEditor.finalize.moreFormats')"
                  :title="t('compositionEditor.finalize.moreFormats')"
                >
                  <ChevronDown class="h-4 w-4" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem @click="doFinalize('docx')">
                  <Download class="mr-2 h-4 w-4" />
                  {{ t('compositionEditor.finalize.finalizeAndWord') }}
                </DropdownMenuItem>
                <DropdownMenuItem @click="doFinalize('latex')">
                  <Download class="mr-2 h-4 w-4" />
                  {{ t('compositionEditor.finalize.finalizeAndLatex') }}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </ButtonGroup>
        </div>
      </DialogFooter>
    </DialogContent>
  </Dialog>

  <CompositionDuplicateDialog
    v-model:open="duplicateOpen"
    :composition="composition"
    :has-restricted="hasRestrictedNodes"
    @done="onDuplicated"
  />

  <!-- 历史：版本 | 活动 -->
  <CompositionHistorySheet
    v-if="composition"
    ref="historySheet"
    v-model:open="historyOpen"
    v-model:tab="historyTab"
    :subject-id="API_SUBJECT"
    :scope="scope"
    :composition-id="composition.id"
  />
</template>
