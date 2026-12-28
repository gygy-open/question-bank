<script setup lang="ts">
import { computed, onActivated, onMounted, ref, watch } from 'vue'
import {
  Archive,
  ArchiveRestore,
  Copy,
  FileText,
  FolderInput,
  FolderPlus,
  Home,
  MoreHorizontal,
  Pencil,
  Plus,
  RotateCcw,
  Search,
  Trash,
  Trash2,
  Users,
} from '@lucide/vue'
import { toast } from 'vue-sonner'
import PageHeader from '@/components/PageHeader.vue'
import CompositionFolderTree from '@/components/manager/CompositionFolderTree.vue'
import CompositionDuplicateDialog from '@/components/composition/CompositionDuplicateDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Spinner } from '@/components/ui/spinner'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { confirmAction } from '@/composables/useConfirm'
import { CompositionConflictError } from '@/composables/useCompositions'
import { undoToast } from '@/lib/undoToast'
import { buildFolderTree, collectDescendantIds, compositionDetailPath, folderBreadcrumb } from '@/lib/compositions'
import { formatRelativeTime } from '@/lib/utils'
import { getApiErrorDetail } from '@/lib/apiErrors'
import type {
  Composition,
  CompositionFolder,
  CompositionFolderNode,
  CompositionOwnerFilter,
  OwnerType,
} from '@/types/composition'

const ROOT_SELECT_VALUE = '__root__'

const props = defineProps<{
  owner: CompositionOwnerFilter
  title: string
  description?: string
  /** 是否允许在该列表页新建组稿与管理文件夹（“与我共享”不可直接新建）。 */
  allowCreate?: boolean
}>()

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const { subjects, currentSubjectId } = useSubjectContext()
const api = useCompositions()

const supportsFolders = computed(() => props.owner !== 'shared-with-me')
const ownerTarget = computed<{ owner_type: OwnerType; owner_id: number | null }>(() => {
  if (props.owner.startsWith('team:')) {
    return { owner_type: 'team', owner_id: Number(props.owner.slice(5)) }
  }
  return { owner_type: 'user', owner_id: null }
})

const folders = ref<CompositionFolder[]>([])
const loadingFolders = ref(false)
const expanded = ref<Set<number>>(new Set())
const view = ref<'active' | 'trash'>('active')

const selectedFolderId = computed<number | null>(() => {
  if (!supportsFolders.value) return null
  const raw = route.query.folder
  const value = Array.isArray(raw) ? raw[0] : raw
  const n = Number(value)
  return value != null && value !== '' && Number.isFinite(n) ? n : null
})

const folderTree = computed(() => buildFolderTree(folders.value))
const breadcrumb = computed(() => folderBreadcrumb(folders.value, selectedFolderId.value))
const flatFolderOptions = computed(() => {
  const out: { id: number; label: string }[] = []
  const walk = (nodes: CompositionFolderNode[], depth: number) => {
    for (const n of nodes) {
      out.push({ id: n.id, label: `${'\u00A0\u00A0'.repeat(depth)}${n.name}` })
      walk(n.children, depth + 1)
    }
  }
  walk(folderTree.value, 0)
  return out
})

const items = ref<Composition[]>([])
const loading = ref(false)
const keyword = ref('')
const subjectFilter = ref<string | undefined>(undefined)

const subjectNameMap = computed(() => new Map(subjects.value.map((s) => [s.id, s.name])))
const subjectFilterOptions = computed(() => [
  { label: t('imports.filter.allBanks'), value: '0' },
  ...subjects.value.map((s) => ({ label: s.name, value: String(s.id) })),
])
const activeSubjectFilterId = computed<number | null>(() => {
  const n = subjectFilter.value ? Number(subjectFilter.value) : 0
  return n > 0 ? n : null
})
const hasActiveSearch = computed(() => Boolean(keyword.value.trim()) || activeSubjectFilterId.value !== null)

function handleConflict(err: unknown, fallback: string) {
  if (err instanceof CompositionConflictError) {
    if (err.kind === 'revision') toast.error(t('compositions.conflict.revision'))
    else if (err.kind === 'folder-not-empty') toast.error(t('compositions.conflict.folderNotEmpty'))
    else toast.error(t('compositions.conflict.generic'))
    return
  }
  toast.error(getApiErrorDetail(err, fallback))
}

const loadFolders = async () => {
  if (!supportsFolders.value) {
    folders.value = []
    return
  }
  loadingFolders.value = true
  try {
    folders.value = await api.listFoldersByOwner(props.owner)
    if (selectedFolderId.value != null) {
      const chain = folderBreadcrumb(folders.value, selectedFolderId.value)
      expanded.value = new Set([...expanded.value, ...chain.map((f) => f.id)])
    }
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, t('compositions.toast.loadFoldersFailed')))
    folders.value = []
  } finally {
    loadingFolders.value = false
  }
}

const load = async () => {
  loading.value = true
  try {
    if (supportsFolders.value && view.value === 'trash') {
      items.value = await api.listCompositionsByOwner(props.owner, {
        onlyDeleted: true,
      })
    } else if (supportsFolders.value && !hasActiveSearch.value) {
      items.value = await api.listCompositionsByOwner(props.owner, {
        folderId: selectedFolderId.value,
        rootOnly: selectedFolderId.value === null,
      })
    } else {
      items.value = await api.listCompositionsByOwner(props.owner, {
        defaultSubjectId: activeSubjectFilterId.value,
        keyword: keyword.value.trim() || undefined,
      })
    }
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, t('compositions.toast.loadListFailed')))
    items.value = []
  } finally {
    loading.value = false
  }
}

const reloadAll = async () => {
  await Promise.all([loadFolders(), load()])
}

function selectFolder(id: number | null) {
  view.value = 'active'
  const query = { ...route.query }
  if (id === null) delete query.folder
  else query.folder = String(id)
  void router.replace({ query })
}

function toggleFolder(id: number) {
  const next = new Set(expanded.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expanded.value = next
}

watch(() => props.owner, () => {
  view.value = 'active'
  void reloadAll()
})
watch([selectedFolderId, view, subjectFilter], () => { void load() })
onMounted(() => { void reloadAll() })
onActivated(() => { void reloadAll() })

// --- 文件夹弹窗 ---
const folderDialogOpen = ref(false)
const folderDialogMode = ref<'create' | 'rename'>('create')
const folderParentId = ref<number | null>(null)
const folderEditing = ref<CompositionFolder | null>(null)
const folderName = ref('')
const folderSubmitting = ref(false)

function openCreateFolder(parentId: number | null) {
  folderDialogMode.value = 'create'
  folderParentId.value = parentId
  folderEditing.value = null
  folderName.value = ''
  folderDialogOpen.value = true
}

function openRenameFolder(folder: CompositionFolderNode) {
  folderDialogMode.value = 'rename'
  folderEditing.value = folder
  folderParentId.value = folder.parent_id
  folderName.value = folder.name
  folderDialogOpen.value = true
}

async function submitFolder() {
  const name = folderName.value.trim()
  if (!name) {
    toast.error(t('compositions.toast.folderNameRequired'))
    return
  }
  folderSubmitting.value = true
  try {
    if (folderDialogMode.value === 'create') {
      await api.createFolderForOwner({
        name,
        owner_type: ownerTarget.value.owner_type,
        owner_id: ownerTarget.value.owner_id,
        parent_id: folderParentId.value,
      })
      if (folderParentId.value != null) {
        expanded.value = new Set([...expanded.value, folderParentId.value])
      }
    } else if (folderEditing.value) {
      await api.updateFolder(0, 'personal', folderEditing.value.id, { name })
    }
    folderDialogOpen.value = false
    await loadFolders()
    toast.success(t('common.saved'))
  } catch (err) {
    handleConflict(err, t('compositions.toast.saveFolderFailed'))
  } finally {
    folderSubmitting.value = false
  }
}

async function handleDeleteFolder(folder: CompositionFolderNode) {
  const ok = await confirmAction({
    title: t('compositions.confirm.deleteFolder', { name: folder.name }),
    confirmLabel: t('common.delete'),
    destructive: true,
  })
  if (!ok) return
  try {
    await api.deleteFolder(0, 'personal', folder.id)
    if (selectedFolderId.value === folder.id) selectFolder(folder.parent_id)
    await loadFolders()
    toast.success(t('compositions.toast.folderDeleted'))
  } catch (err) {
    handleConflict(err, t('compositions.toast.deleteFolderFailed'))
  }
}

// --- 移动（文件夹 / 稿件）弹窗 ---
const moveDialogOpen = ref(false)
const moveKind = ref<'folder' | 'composition'>('composition')
const moveFolderTarget = ref<CompositionFolder | null>(null)
const moveCompTarget = ref<Composition | null>(null)
const moveTargetValue = ref<string>(ROOT_SELECT_VALUE)
const moveSubmitting = ref(false)

const moveFolderOptions = computed(() => {
  if (moveKind.value !== 'folder' || !moveFolderTarget.value) return flatFolderOptions.value
  const forbidden = collectDescendantIds(folders.value, moveFolderTarget.value.id)
  return flatFolderOptions.value.filter((opt) => !forbidden.has(opt.id))
})

function openMoveFolder(folder: CompositionFolderNode) {
  moveKind.value = 'folder'
  moveFolderTarget.value = folder
  moveCompTarget.value = null
  moveTargetValue.value = folder.parent_id != null ? String(folder.parent_id) : ROOT_SELECT_VALUE
  moveDialogOpen.value = true
}

function openMoveComposition(comp: Composition) {
  moveKind.value = 'composition'
  moveCompTarget.value = comp
  moveFolderTarget.value = null
  moveTargetValue.value = comp.folder_id != null ? String(comp.folder_id) : ROOT_SELECT_VALUE
  moveDialogOpen.value = true
}

async function submitMove() {
  const targetId = moveTargetValue.value === ROOT_SELECT_VALUE ? null : Number(moveTargetValue.value)
  moveSubmitting.value = true
  try {
    if (moveKind.value === 'folder' && moveFolderTarget.value) {
      await api.updateFolder(0, 'personal', moveFolderTarget.value.id, { parent_id: targetId })
      await loadFolders()
    } else if (moveKind.value === 'composition' && moveCompTarget.value) {
      await api.updateComposition(0, 'personal', moveCompTarget.value.id, {
        expected_revision: moveCompTarget.value.revision,
        folder_id: targetId,
      })
      await load()
    }
    moveDialogOpen.value = false
    toast.success(t('compositions.toast.moved'))
  } catch (err) {
    handleConflict(err, t('compositions.toast.moveFailed'))
  } finally {
    moveSubmitting.value = false
  }
}

// --- 新建组稿 ---
const createOpen = ref(false)
const newTitle = ref('')
const newDesc = ref('')
const newDefaultSubject = ref<string>('')
const creating = ref(false)

const openCreate = () => {
  newTitle.value = ''
  newDesc.value = ''
  newDefaultSubject.value = currentSubjectId.value ? String(currentSubjectId.value) : ''
  createOpen.value = true
}

const submitCreate = async () => {
  const title = newTitle.value.trim()
  if (!title) return
  creating.value = true
  try {
    const created = await api.createCompositionForOwner({
      title,
      description: newDesc.value.trim() || null,
      owner_type: ownerTarget.value.owner_type,
      owner_id: ownerTarget.value.owner_id,
      default_subject_id: newDefaultSubject.value ? Number(newDefaultSubject.value) : null,
      folder_id: supportsFolders.value ? selectedFolderId.value : null,
    })
    createOpen.value = false
    router.push(compositionDetailPath(created))
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  } finally {
    creating.value = false
  }
}

// --- 编辑组稿标题/描述 ---
const editOpen = ref(false)
const editTarget = ref<Composition | null>(null)
const editTitle = ref('')
const editDesc = ref('')
const editSubmitting = ref(false)

function openEditComposition(comp: Composition) {
  editTarget.value = comp
  editTitle.value = comp.title
  editDesc.value = comp.description ?? ''
  editOpen.value = true
}

async function submitEditComposition() {
  if (!editTarget.value || !editTitle.value.trim()) {
    toast.error(t('compositions.toast.titleRequired'))
    return
  }
  editSubmitting.value = true
  try {
    await api.updateComposition(0, 'personal', editTarget.value.id, {
      expected_revision: editTarget.value.revision,
      title: editTitle.value.trim(),
      description: editDesc.value.trim() || null,
    })
    editOpen.value = false
    await load()
    toast.success(t('common.saved'))
  } catch (err) {
    handleConflict(err, t('common.saveFailed'))
  } finally {
    editSubmitting.value = false
  }
}

async function toggleArchive(comp: Composition) {
  const next = comp.status === 'archived' ? 'draft' : 'archived'
  try {
    await api.updateComposition(0, 'personal', comp.id, {
      expected_revision: comp.revision,
      status: next,
    })
    toast.success(next === 'archived' ? t('compositions.toast.archived') : t('compositions.toast.unarchived'))
    await load()
  } catch (err) {
    handleConflict(err, t('common.operationFailed'))
  }
}

const canManageComp = (comp: Composition) =>
  comp.my_role === 'owner' || (comp.owner_type === 'team' && comp.my_role === 'editor')

const handleDelete = async (comp: Composition) => {
  const scopeSeg = comp.owner_type === 'team' ? 'shared' : 'personal'
  try {
    await api.deleteComposition(comp.default_subject_id ?? 0, scopeSeg, comp.id, comp.revision)
    await load()
    undoToast(
      t('compositions.toast.movedToTrash'),
      () => api.restoreComposition(comp.default_subject_id ?? 0, scopeSeg, comp.id, comp.revision + 1),
      load,
    )
  } catch (err) {
    handleConflict(err, t('common.deleteFailed'))
  }
}

const handleRestore = async (comp: Composition) => {
  const scopeSeg = comp.owner_type === 'team' ? 'shared' : 'personal'
  try {
    await api.restoreComposition(comp.default_subject_id ?? 0, scopeSeg, comp.id, comp.revision)
    toast.success(t('compositions.toast.restored'))
    await load()
  } catch (err) {
    handleConflict(err, t('compositions.toast.restoreFailed'))
  }
}

const openDetail = (comp: Composition) => {
  router.push(compositionDetailPath(comp))
}

// --- 创建副本 ---
const duplicateOpen = ref(false)
const duplicateSource = ref<Composition | null>(null)

function openDuplicate(comp: Composition) {
  duplicateSource.value = comp
  duplicateOpen.value = true
}

async function onDuplicated(result: Composition) {
  toast.success(t('compositions.duplicate.copied'), {
    action: { label: t('compositions.duplicate.open'), onClick: () => router.push(compositionDetailPath(result)) },
  })
  await load()
}
</script>

<template>
  <PageHeader :title="title" :description="description">
    <template v-if="allowCreate && view === 'active'" #actions>
      <Button size="sm" @click="openCreate">
        <Plus class="mr-1.5 size-4" />{{ t('compositions.new') }}
      </Button>
    </template>
  </PageHeader>

  <div class="flex flex-1 flex-col gap-4 px-6 py-5">
    <div
      class="grid flex-1 gap-4"
      :class="supportsFolders ? 'md:grid-cols-[240px_1fr]' : ''"
    >
      <!-- 文件夹导航（仅个人与团队空间；“与我共享”无文件夹树） -->
      <aside v-if="supportsFolders" class="flex flex-col gap-2 rounded-xl border border-border bg-card p-2">
        <div class="flex items-center justify-between px-1.5">
          <span class="text-caption font-medium text-muted-foreground">{{ t('compositions.folders') }}</span>
          <TooltipProvider v-if="allowCreate">
            <Tooltip>
              <TooltipTrigger as-child>
                <Button
                  :aria-label="t('compositions.newRootFolder')"
                  variant="ghost"
                  size="icon-sm"
                  @click="openCreateFolder(null)"
                >
                  <FolderPlus class="size-4" />
                </Button>
              </TooltipTrigger>
              <TooltipContent>{{ t('compositions.newRootFolder') }}</TooltipContent>
            </Tooltip>
          </TooltipProvider>
        </div>

        <button
          type="button"
          class="flex items-center gap-1.5 rounded px-2 py-1 text-sm hover:bg-accent"
          :class="selectedFolderId === null && view === 'active' ? 'bg-accent font-medium text-accent-foreground' : ''"
          @click="selectFolder(null)"
        >
          <Home class="size-4 text-muted-foreground" />
          <span>{{ t('compositions.root') }}</span>
        </button>

        <div v-if="loadingFolders" class="flex justify-center py-4">
          <Spinner class="size-4 text-muted-foreground" />
        </div>
        <CompositionFolderTree
          v-else-if="folderTree.length"
          :nodes="folderTree"
          :selected-id="view === 'active' ? selectedFolderId : null"
          :expanded="expanded"
          :can-write="Boolean(allowCreate)"
          @select="selectFolder"
          @toggle="toggleFolder"
          @create-child="openCreateFolder"
          @rename="openRenameFolder"
          @move="openMoveFolder"
          @delete="handleDeleteFolder"
        />
        <p v-else class="px-2 py-2 text-footnote text-muted-foreground">{{ t('compositions.noFolders') }}</p>

        <div class="mt-auto border-t border-border pt-2">
          <Button
            shape="rect"
            variant="ghost"
            size="sm"
            class="w-full justify-start"
            :class="view === 'trash' ? 'bg-accent font-medium text-accent-foreground' : ''"
            @click="view = 'trash'"
          >
            <Trash class="mr-2 size-4" />{{ t('compositions.trash') }}
          </Button>
        </div>
      </aside>

      <!-- 主区：筛选 + 面包屑 + 列表 -->
      <section class="flex min-w-0 flex-col gap-3">
        <!-- 面包屑 / 回收站标题 -->
        <div v-if="supportsFolders && view === 'active'" class="flex flex-wrap items-center gap-1 text-callout text-muted-foreground">
          <button type="button" class="hover:text-foreground" @click="selectFolder(null)">
            {{ t('compositions.root') }}
          </button>
          <template v-for="f in breadcrumb" :key="f.id">
            <span>/</span>
            <button type="button" class="hover:text-foreground" @click="selectFolder(f.id)">
              {{ f.name }}
            </button>
          </template>
        </div>
        <div v-else-if="supportsFolders && view === 'trash'" class="flex items-center gap-2 text-callout">
          <span class="font-medium">{{ t('compositions.trash') }}</span>
          <Button variant="ghost" size="sm" class="h-7" @click="view = 'active'">
            {{ t('common.back') }}
          </Button>
        </div>

        <div v-if="view === 'active'" class="flex flex-wrap items-center gap-2">
          <div class="relative w-full max-w-xs">
            <Search class="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              v-model="keyword"
              class="h-8 rounded-full pl-9 text-callout"
              :placeholder="t('compositions.searchPlaceholder')"
              @keyup.enter="load"
            />
          </div>
          <FilterPill
            v-if="subjects.length > 0"
            v-model="subjectFilter"
            :label="t('compositions.defaultBank')"
            :options="subjectFilterOptions"
          />
        </div>

        <div v-if="loading && !items.length" class="flex flex-1 items-center justify-center py-16">
          <Spinner class="size-6" />
        </div>

        <!-- 回收站 -->
        <template v-else-if="supportsFolders && view === 'trash'">
          <div v-if="!items.length" class="flex flex-1 flex-col items-center justify-center gap-2 py-16 text-center text-muted-foreground">
            <Trash class="size-8 opacity-50" />
            <p class="text-callout">{{ t('compositions.trashEmpty') }}</p>
          </div>
          <ul v-else class="divide-y divide-border rounded-xl border border-border bg-card">
            <li
              v-for="comp in items"
              :key="comp.id"
              class="flex items-center justify-between gap-4 px-4 py-3"
            >
              <div class="min-w-0 flex-1">
                <div class="truncate text-body font-medium text-foreground">{{ comp.title }}</div>
                <div class="truncate text-footnote text-muted-foreground">
                  {{ t('compositions.deletedAt', { time: comp.deleted_at ? formatRelativeTime(comp.deleted_at) : '' }) }}
                </div>
              </div>
              <Button v-if="canManageComp(comp)" variant="outline" size="sm" @click="handleRestore(comp)">
                <RotateCcw class="mr-1.5 size-4" />{{ t('compositions.restore') }}
              </Button>
            </li>
          </ul>
        </template>

        <!-- 活动列表空态 -->
        <div v-else-if="!items.length" class="flex flex-1 flex-col items-center justify-center gap-3 py-16 text-center">
          <Users v-if="owner === 'shared-with-me'" class="size-9 text-muted-foreground" />
          <FileText v-else class="size-9 text-muted-foreground" />
          <p class="text-callout text-muted-foreground">
            {{ selectedFolderId != null && !hasActiveSearch ? t('compositions.folderEmpty') : t('compositions.emptyList') }}
          </p>
          <Button v-if="allowCreate" size="sm" @click="openCreate">
            <Plus class="mr-1.5 size-4" />{{ t('compositions.new') }}
          </Button>
        </div>

        <!-- 活动列表 -->
        <ul v-else class="divide-y divide-border rounded-xl border border-border bg-card">
          <li
            v-for="comp in items"
            :key="comp.id"
            class="group flex items-center justify-between gap-4 px-4 py-3 transition-colors hover:bg-muted/50"
          >
            <button type="button" class="min-w-0 flex-1 text-left" @click="openDetail(comp)">
              <div class="flex items-center gap-2">
                <span class="truncate text-body font-medium text-foreground">{{ comp.title }}</span>
                <Badge v-if="comp.status === 'archived'" variant="secondary" class="shrink-0">
                  {{ t('compositions.archived') }}
                </Badge>
              </div>
              <div class="truncate text-footnote text-muted-foreground">
                {{ formatRelativeTime(comp.updated_at) }}
                <template v-if="comp.default_subject_id && subjectNameMap.get(comp.default_subject_id)">
                  · {{ subjectNameMap.get(comp.default_subject_id) }}
                </template>
                <template v-if="comp.my_role"> · {{ t(`compositions.roles.${comp.my_role}`) }}</template>
              </div>
            </button>

            <DropdownMenu>
              <DropdownMenuTrigger as-child>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  class="text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100 data-[state=open]:opacity-100 [@media(hover:none)]:size-10 [@media(hover:none)]:opacity-100"
                  :aria-label="t('common.moreActions')"
                >
                  <MoreHorizontal class="size-4" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <template v-if="canManageComp(comp)">
                  <DropdownMenuItem @click="openEditComposition(comp)">
                    <Pencil class="mr-2 size-4" />{{ t('compositions.actions.editInfo') }}
                  </DropdownMenuItem>
                  <DropdownMenuItem v-if="supportsFolders" @click="openMoveComposition(comp)">
                    <FolderInput class="mr-2 size-4" />{{ t('compositions.actions.move') }}
                  </DropdownMenuItem>
                </template>
                <DropdownMenuItem @click="openDuplicate(comp)">
                  <Copy class="mr-2 size-4" />{{ t('compositions.actions.duplicate') }}
                </DropdownMenuItem>
                <template v-if="canManageComp(comp)">
                  <DropdownMenuItem @click="toggleArchive(comp)">
                    <component :is="comp.status === 'archived' ? ArchiveRestore : Archive" class="mr-2 size-4" />
                    {{ comp.status === 'archived' ? t('compositions.actions.unarchive') : t('compositions.actions.archive') }}
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem class="text-destructive" @click="handleDelete(comp)">
                    <Trash2 class="mr-2 size-4" />{{ t('common.delete') }}
                  </DropdownMenuItem>
                </template>
              </DropdownMenuContent>
            </DropdownMenu>
          </li>
        </ul>
      </section>
    </div>
  </div>

  <CompositionDuplicateDialog
    v-model:open="duplicateOpen"
    :composition="duplicateSource"
    @done="onDuplicated"
  />

  <!-- 新建组稿弹窗 -->
  <Dialog v-model:open="createOpen">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>{{ t('compositions.new') }}</DialogTitle>
        <DialogDescription>{{ t('compositions.createDialogDescription') }}</DialogDescription>
      </DialogHeader>
      <div class="space-y-4 py-2">
        <div class="space-y-1.5">
          <Label>{{ t('compositions.titleLabel') }}</Label>
          <Input v-model="newTitle" :placeholder="t('compositions.titlePlaceholder')" />
        </div>
        <div v-if="subjects.length > 0" class="space-y-1.5">
          <Label>{{ t('compositions.defaultBankOptional') }}</Label>
          <Select v-model="newDefaultSubject">
            <SelectTrigger class="w-full">
              <SelectValue :placeholder="t('compositions.noDefaultBank')" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="s in subjects" :key="s.id" :value="String(s.id)">
                {{ s.name }}
              </SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>
      <DialogFooter>
        <Button variant="outline" @click="createOpen = false">{{ t('common.cancel') }}</Button>
        <Button :disabled="!newTitle.trim() || creating" @click="submitCreate">
          <Spinner v-if="creating" class="mr-1.5 size-3.5" />
          {{ t('common.create') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>

  <!-- 编辑组稿标题/描述 -->
  <Dialog v-model:open="editOpen">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>{{ t('compositions.form.editTitle') }}</DialogTitle>
      </DialogHeader>
      <div class="space-y-4 py-2">
        <div class="space-y-1.5">
          <Label>{{ t('compositions.form.title') }}</Label>
          <Input v-model="editTitle" :placeholder="t('compositions.form.titlePlaceholder')" />
        </div>
        <div class="space-y-1.5">
          <Label>{{ t('compositions.form.description') }}</Label>
          <Textarea v-model="editDesc" :placeholder="t('compositions.form.descriptionPlaceholder')" rows="3" />
        </div>
      </div>
      <DialogFooter>
        <Button variant="outline" @click="editOpen = false">{{ t('common.cancel') }}</Button>
        <Button :disabled="!editTitle.trim() || editSubmitting" @click="submitEditComposition">
          <Spinner v-if="editSubmitting" class="mr-1.5 size-3.5" />
          {{ t('common.save') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>

  <!-- 新建 / 重命名文件夹 -->
  <Dialog v-model:open="folderDialogOpen">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>
          {{ folderDialogMode === 'create' ? t('compositions.folderDialog.createTitle') : t('compositions.folderDialog.renameTitle') }}
        </DialogTitle>
      </DialogHeader>
      <div class="py-2">
        <Input
          v-model="folderName"
          :placeholder="t('compositions.folderDialog.namePlaceholder')"
          @keyup.enter="submitFolder"
        />
      </div>
      <DialogFooter>
        <Button variant="outline" @click="folderDialogOpen = false">{{ t('common.cancel') }}</Button>
        <Button :disabled="!folderName.trim() || folderSubmitting" @click="submitFolder">
          <Spinner v-if="folderSubmitting" class="mr-1.5 size-3.5" />
          {{ t('common.save') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>

  <!-- 移动到文件夹 -->
  <Dialog v-model:open="moveDialogOpen">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>{{ t('compositions.moveDialog.title') }}</DialogTitle>
        <DialogDescription>{{ t('compositions.moveDialog.description') }}</DialogDescription>
      </DialogHeader>
      <div class="py-2">
        <Select v-model="moveTargetValue">
          <SelectTrigger class="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem :value="ROOT_SELECT_VALUE">{{ t('compositions.root') }}</SelectItem>
            <SelectItem v-for="opt in moveFolderOptions" :key="opt.id" :value="String(opt.id)">
              {{ opt.label }}
            </SelectItem>
          </SelectContent>
        </Select>
      </div>
      <DialogFooter>
        <Button variant="outline" @click="moveDialogOpen = false">{{ t('common.cancel') }}</Button>
        <Button :disabled="moveSubmitting" @click="submitMove">
          <Spinner v-if="moveSubmitting" class="mr-1.5 size-3.5" />
          {{ t('common.save') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
