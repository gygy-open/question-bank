<script setup lang="ts">
import { computed, onActivated, onMounted, ref, watch } from 'vue'
import { FileText, Plus, Search, Trash2, Users } from '@lucide/vue'
import { toast } from 'vue-sonner'
import PageHeader from '@/components/PageHeader.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/spinner'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { confirmAction } from '@/composables/useConfirm'
import { formatRelativeTime } from '@/lib/utils'
import { getApiErrorDetail } from '@/lib/apiErrors'
import type { Composition, CompositionOwnerFilter, OwnerType } from '@/types/composition'

const props = defineProps<{
  owner: CompositionOwnerFilter
  title: string
  description?: string
  /** 是否允许在该列表页新建组稿（“与我共享”不可直接新建）。 */
  allowCreate?: boolean
}>()

const { t } = useI18n()
const router = useRouter()
const { subjects, currentSubjectId } = useSubjectContext()
const { listCompositionsByOwner, createCompositionForOwner, deleteComposition } = useCompositions()

const items = ref<Composition[]>([])
const loading = ref(false)
const keyword = ref('')
const subjectFilter = ref<string | undefined>(undefined)

const subjectNameMap = computed(() => new Map(subjects.value.map((s) => [s.id, s.name])))
const subjectFilterOptions = computed(() => [
  { label: t('imports.filter.allBanks'), value: '0' },
  ...subjects.value.map((s) => ({ label: s.name, value: String(s.id) })),
])

const load = async () => {
  loading.value = true
  try {
    items.value = await listCompositionsByOwner(props.owner, {
      defaultSubjectId: subjectFilter.value ? Number(subjectFilter.value) : null,
      keyword: keyword.value.trim() || undefined,
    })
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
    items.value = []
  } finally {
    loading.value = false
  }
}

watch([() => props.owner, subjectFilter], () => { void load() })
onMounted(() => { void load() })
onActivated(() => { void load() })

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
    let ownerType: OwnerType = 'user'
    let ownerId: number | null = null
    if (props.owner.startsWith('team:')) {
      ownerType = 'team'
      ownerId = Number(props.owner.slice(5))
    }
    const created = await createCompositionForOwner({
      title,
      description: newDesc.value.trim() || null,
      owner_type: ownerType,
      owner_id: ownerId,
      default_subject_id: newDefaultSubject.value ? Number(newDefaultSubject.value) : null,
    })
    createOpen.value = false
    router.push(`/compositions/${created.owner_type === 'team' ? 'shared' : 'personal'}/${created.id}`)
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  } finally {
    creating.value = false
  }
}

const handleDelete = async (comp: Composition) => {
  const ok = await confirmAction({
    title: t('compositions.deleteConfirm', { title: comp.title }),
    confirmLabel: t('common.delete'),
    destructive: true,
  })
  if (!ok) return
  try {
    await deleteComposition(
      comp.default_subject_id ?? 0,
      comp.owner_type === 'team' ? 'shared' : 'personal',
      comp.id,
      comp.revision,
    )
    items.value = items.value.filter((c) => c.id !== comp.id)
    toast.success(t('compositions.deleted'))
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  }
}

const openDetail = (comp: Composition) => {
  // 复用现有画布路由（兼容 /compositions/[scope]/[id]）
  const seg = comp.owner_type === 'team' ? 'shared' : 'personal'
  router.push(`/compositions/${seg}/${comp.id}`)
}
</script>

<template>
  <PageHeader :title="title" :description="description">
    <template v-if="allowCreate" #actions>
      <Button size="sm" @click="openCreate">
        <Plus class="mr-1.5 size-4" />{{ t('compositions.new') }}
      </Button>
    </template>
  </PageHeader>

  <div class="flex flex-1 flex-col gap-4 px-6 py-5">
    <div class="flex flex-wrap items-center gap-2">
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

    <div v-else-if="!items.length" class="flex flex-1 flex-col items-center justify-center gap-3 py-16 text-center">
      <Users v-if="owner === 'shared-with-me'" class="size-9 text-muted-foreground" />
      <FileText v-else class="size-9 text-muted-foreground" />
      <p class="text-callout text-muted-foreground">{{ t('compositions.emptyList') }}</p>
      <Button v-if="allowCreate" size="sm" @click="openCreate">
        <Plus class="mr-1.5 size-4" />{{ t('compositions.new') }}
      </Button>
    </div>

    <ul v-else class="divide-y divide-border rounded-xl border border-border bg-card">
      <li
        v-for="comp in items"
        :key="comp.id"
        class="group flex items-center justify-between gap-4 px-4 py-3 transition-colors hover:bg-muted/50"
      >
        <button type="button" class="min-w-0 flex-1 text-left" @click="openDetail(comp)">
          <div class="truncate text-body font-medium text-foreground">{{ comp.title }}</div>
          <div class="truncate text-footnote text-muted-foreground">
            {{ formatRelativeTime(comp.updated_at) }}
            <template v-if="comp.default_subject_id && subjectNameMap.get(comp.default_subject_id)">
              · {{ subjectNameMap.get(comp.default_subject_id) }}
            </template>
            <template v-if="comp.my_role"> · {{ t(`compositions.roles.${comp.my_role}`) }}</template>
          </div>
        </button>

        <Button
          v-if="comp.my_role === 'owner' || (comp.owner_type === 'team' && comp.my_role === 'editor')"
          variant="ghost"
          size="icon-sm"
          class="text-muted-foreground opacity-0 transition-opacity hover:text-destructive group-hover:opacity-100 focus-visible:opacity-100"
          :aria-label="t('common.delete')"
          @click="handleDelete(comp)"
        >
          <Trash2 class="size-4" />
        </Button>
      </li>
    </ul>
  </div>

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
</template>
