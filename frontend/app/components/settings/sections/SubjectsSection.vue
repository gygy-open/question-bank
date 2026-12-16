<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { BookOpen, ChevronDown, Plus, Trash2, UserPlus, Users } from '@lucide/vue'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import SubjectAvatar from '~/components/SubjectAvatar.vue'
import SubjectAppearancePicker from '~/components/manager/SubjectAppearancePicker.vue'
import { confirmAction } from '@/composables/useConfirm'
import { undoToast } from '@/lib/undoToast'
import { getApiErrorDetail } from '@/lib/apiErrors'
import type { Subject, User } from '~/types'

interface SubjectMemberItem {
  id: number
  user_id: number
  subject_id: number
  role: string
  username?: string
  full_name?: string
}

const { t } = useI18n()
const { $api } = useNuxtApp()
const route = useRoute()
const { can, isAdmin } = usePermissions()
const { refreshSubjects } = useSubjectContext()

// --- 题库列表 ---
const { data: subjects, refresh, status: subjectsStatus } = await useAPI<Subject[]>('/subjects')
const subjectList = computed(() => subjects.value ?? [])
const selectedSubjectId = ref<number | null>(null)
const selectedSubject = computed<Subject | null>(
  () => subjectList.value.find((s) => s.id === selectedSubjectId.value) ?? null,
)
const canManageSelectedMembers = computed(() =>
  selectedSubject.value ? can(Capability.MANAGE_MEMBERS, selectedSubject.value.id) : false,
)

// --- 右侧基本与外观编辑表单 ---
const editName = ref('')
const editSlug = ref('')
const editDescription = ref('')
const editRequiredReviewCount = ref(1)
const editIcon = ref<string | null>(null)
const editColor = ref<string | null>(null)
const showEditAdvanced = ref(false)
const savingEdit = ref(false)

const syncEditForm = (subject: Subject | null) => {
  if (!subject) {
    editName.value = ''
    editSlug.value = ''
    editDescription.value = ''
    editRequiredReviewCount.value = 1
    editIcon.value = null
    editColor.value = null
    return
  }
  editName.value = subject.name
  editSlug.value = subject.slug
  editDescription.value = subject.description ?? ''
  editRequiredReviewCount.value = subject.required_review_count
  editIcon.value = subject.icon ?? null
  editColor.value = subject.color ?? null
  showEditAdvanced.value = false
}

const isEditDirty = computed(() => {
  const s = selectedSubject.value
  if (!s) return false
  return (
    editName.value.trim() !== s.name
    || editSlug.value.trim() !== s.slug
    || editDescription.value.trim() !== (s.description ?? '')
    || Number(editRequiredReviewCount.value) !== s.required_review_count
    || (editIcon.value ?? null) !== (s.icon ?? null)
    || (editColor.value ?? null) !== (s.color ?? null)
  )
})

const saveSelectedSubject = async () => {
  const s = selectedSubject.value
  if (!s || !isAdmin.value) return
  const name = editName.value.trim()
  if (!name) {
    toast.error(t('subjects.validation.nameRequired'))
    return
  }
  const reviewCount = Math.max(1, Number(editRequiredReviewCount.value) || 1)
  savingEdit.value = true
  try {
    await $api(`/subjects/${s.id}`, {
      method: 'PUT',
      body: {
        name,
        slug: editSlug.value.trim() || s.slug,
        description: editDescription.value.trim() || null,
        icon: editIcon.value,
        color: editColor.value,
        required_review_count: reviewCount,
      },
    })
    await Promise.all([refresh(), refreshSubjects()])
    toast.success(t('subjects.toast.updated'))
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, t('subjects.toast.saveFailed')))
  } finally {
    savingEdit.value = false
  }
}

const handleDeleteSubject = async (subject: Subject) => {
  if (!isAdmin.value) return
  const ok = await confirmAction({
    title: t('subjects.deleteConfirmTitle', { name: subject.name }),
    description: t('subjects.deleteConfirmWithImpact'),
    confirmLabel: t('common.delete'),
    destructive: true,
  })
  if (!ok) return
  try {
    await $api(`/subjects/${subject.id}`, { method: 'DELETE' })
    await Promise.all([refresh(), refreshSubjects()])
    toast.success(t('subjects.toast.deleted'))
    if (selectedSubjectId.value === subject.id) {
      selectedSubjectId.value = subjectList.value[0]?.id ?? null
    }
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, t('subjects.toast.deleteFailed')))
  }
}

// --- 右侧内嵌成员管理 ---
const members = ref<SubjectMemberItem[]>([])
const membersLoading = ref(false)
const allUsers = ref<User[]>([])
const addUserId = ref('')
const addRole = ref('editor')
const savingMember = ref(false)

const roleOptions = computed(() => [
  { value: 'viewer', label: t('subjectMembers.roles.viewer') },
  { value: 'editor', label: t('subjectMembers.roles.editor') },
  { value: 'manager', label: t('subjectMembers.roles.manager') },
])

const candidateUsers = computed(() => {
  const existing = new Set(members.value.map((m) => m.user_id))
  return allUsers.value.filter((u) => u.is_active !== false && !existing.has(u.id))
})

const loadUsers = async () => {
  try {
    allUsers.value = await $api<User[]>('/users', { query: { limit: 200 } })
  } catch {
    allUsers.value = []
  }
}

const loadMembers = async (subjectId: number) => {
  if (!can(Capability.MANAGE_MEMBERS, subjectId)) {
    members.value = []
    return
  }
  membersLoading.value = true
  try {
    members.value = await $api<SubjectMemberItem[]>(`/subjects/${subjectId}/members`)
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
    members.value = []
  } finally {
    membersLoading.value = false
  }
}

const handleAddMember = async () => {
  const s = selectedSubject.value
  if (!s || !addUserId.value) return
  savingMember.value = true
  try {
    await $api(`/subjects/${s.id}/members/${Number(addUserId.value)}`, {
      method: 'PUT',
      body: { role: addRole.value },
    })
    addUserId.value = ''
    toast.success(t('subjectMembers.roleUpdated'))
    await loadMembers(s.id)
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  } finally {
    savingMember.value = false
  }
}

const handleChangeMemberRole = async (member: SubjectMemberItem, nextRole: string) => {
  const s = selectedSubject.value
  if (!s || nextRole === member.role) return
  try {
    await $api(`/subjects/${s.id}/members/${member.user_id}`, {
      method: 'PUT',
      body: { role: nextRole },
    })
    member.role = nextRole
    toast.success(t('subjectMembers.roleUpdated'))
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
    await loadMembers(s.id)
  }
}

const handleRemoveMember = async (member: SubjectMemberItem) => {
  const s = selectedSubject.value
  if (!s) return
  const subjectId = s.id
  const previousRole = member.role
  try {
    await $api(`/subjects/${subjectId}/members/${member.user_id}`, { method: 'DELETE' })
    members.value = members.value.filter((m) => m.user_id !== member.user_id)
    undoToast(
      t('subjectMembers.removedWithName', { name: member.full_name || member.username || `#${member.user_id}` }),
      () => $api<unknown>(`/subjects/${subjectId}/members/${member.user_id}`, {
        method: 'PUT',
        body: { role: previousRole },
      }),
      () => loadMembers(subjectId),
    )
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  }
}

// --- 监听选中题库变化，同步表单与成员 ---
watch(selectedSubject, (sub) => {
  syncEditForm(sub)
  addUserId.value = ''
  if (sub) void loadMembers(sub.id)
  else members.value = []
}, { immediate: true })

watch(subjectList, (list) => {
  if (selectedSubjectId.value === null && list.length > 0) {
    selectedSubjectId.value = list[0]!.id
  } else if (selectedSubjectId.value !== null && !list.some((s) => s.id === selectedSubjectId.value)) {
    selectedSubjectId.value = list[0]?.id ?? null
  }
}, { immediate: true })

// --- 新建题库对话框 ---
const createDialogOpen = ref(false)
const createName = ref('')
const createSlug = ref('')
const createDescription = ref('')
const createRequiredReviewCount = ref(1)
const createIcon = ref<string | null>(null)
const createColor = ref<string | null>(null)
const showCreateAdvanced = ref(false)
const creating = ref(false)

const openCreateDialog = () => {
  createName.value = ''
  createSlug.value = ''
  createDescription.value = ''
  createRequiredReviewCount.value = 1
  createIcon.value = null
  createColor.value = null
  showCreateAdvanced.value = false
  createDialogOpen.value = true
}

const submitCreate = async () => {
  const name = createName.value.trim()
  if (!name) {
    toast.error(t('subjects.validation.nameRequired'))
    return
  }
  creating.value = true
  try {
    const created = await $api<Subject>('/subjects', {
      method: 'POST',
      body: {
        name,
        slug: createSlug.value.trim() || undefined,
        description: createDescription.value.trim() || null,
        icon: createIcon.value,
        color: createColor.value,
        required_review_count: Math.max(1, Number(createRequiredReviewCount.value) || 1),
      },
    })
    await Promise.all([refresh(), refreshSubjects()])
    selectedSubjectId.value = created.id
    createDialogOpen.value = false
    toast.success(t('subjects.toast.created'))
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, t('subjects.toast.saveFailed')))
  } finally {
    creating.value = false
  }
}

onMounted(() => {
  void loadUsers()
  if (route.query.create === 'true' && isAdmin.value) {
    openCreateDialog()
  }
})
</script>

<template>
  <!-- 模板 B 分栏：左侧题库列表 + 右侧外观/基础设置与内嵌成员管理 -->
  <div class="grid gap-6 md:grid-cols-[17rem_minmax(0,1fr)]">
    <!-- 左侧：题库列表 -->
    <section class="flex flex-col gap-3 rounded-xl border border-border bg-card p-3">
      <div class="flex items-center justify-between px-1">
        <span class="text-headline">{{ t('subjects.listTitle') }}</span>
        <Button v-if="isAdmin" size="sm" @click="openCreateDialog">
          <Plus class="mr-1 size-4" />{{ t('subjects.create') }}
        </Button>
      </div>

      <div v-if="subjectsStatus === 'pending' && !subjectList.length" class="flex items-center justify-center py-10">
        <Spinner class="size-5" />
      </div>

      <div v-else-if="!subjectList.length" class="flex flex-col items-center gap-2 px-3 py-10 text-center">
        <BookOpen class="size-7 text-muted-foreground" />
        <p class="text-callout text-muted-foreground">{{ t('subjects.empty') }}</p>
        <Button v-if="isAdmin" size="sm" variant="outline" @click="openCreateDialog">
          {{ t('subjects.createNew') }}
        </Button>
      </div>

      <ul v-else class="space-y-1">
        <li v-for="subject in subjectList" :key="subject.id">
          <button
            type="button"
            class="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors"
            :class="selectedSubjectId === subject.id ? 'bg-tint-soft text-tint-soft-foreground' : 'hover:bg-muted'"
            @click="selectedSubjectId = subject.id"
          >
            <SubjectAvatar
              :id="subject.id"
              :name="subject.name"
              :icon="subject.icon"
              :color="subject.color"
              size="md"
            />
            <div class="min-w-0 flex-1">
              <div class="truncate text-callout font-medium">{{ subject.name }}</div>
              <div class="truncate text-footnote text-muted-foreground">
                {{ subject.description || t('subjects.reviewCountBadge', { count: subject.required_review_count }) }}
              </div>
            </div>
          </button>
        </li>
      </ul>
    </section>

    <!-- 右侧：选中题库详情 -->
    <section class="flex flex-col gap-6 rounded-xl border border-border bg-card p-5">
      <template v-if="selectedSubject">
        <!-- 头部 -->
        <div class="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
          <div class="flex min-w-0 flex-1 items-center gap-3">
            <SubjectAvatar
              :id="selectedSubject.id"
              :name="selectedSubject.name"
              :icon="editIcon"
              :color="editColor"
              size="md"
            />
            <div class="min-w-0 flex-1">
              <h3 class="truncate text-title">{{ selectedSubject.name }}</h3>
              <p v-if="selectedSubject.description" class="truncate text-callout text-muted-foreground">
                {{ selectedSubject.description }}
              </p>
            </div>
          </div>
          <Button
            v-if="isAdmin"
            size="sm"
            variant="ghost"
            class="text-destructive hover:bg-destructive/10 hover:text-destructive"
            @click="handleDeleteSubject(selectedSubject)"
          >
            <Trash2 class="mr-1 size-4" />{{ t('common.delete') }}
          </Button>
        </div>

        <!-- 外观与基本设置 -->
        <div class="grid gap-5">
          <div class="text-headline">{{ t('subjects.sections.general') }}</div>

          <SubjectAppearancePicker
            :subject-id="selectedSubject.id"
            :name="editName || selectedSubject.name"
            :icon="editIcon"
            :color="editColor"
            :disabled="!isAdmin"
            @update:icon="editIcon = $event"
            @update:color="editColor = $event"
          />

          <div class="grid gap-4 sm:grid-cols-2">
            <div class="grid gap-1.5">
              <Label for="subject-edit-name">{{ t('common.name') }}</Label>
              <Input
                id="subject-edit-name"
                v-model="editName"
                :disabled="!isAdmin"
                :placeholder="t('subjects.namePlaceholderFull')"
              />
            </div>

            <div class="grid gap-1.5">
              <Label for="subject-edit-review">{{ t('subjects.requiredReviewCount') }}</Label>
              <Input
                id="subject-edit-review"
                v-model.number="editRequiredReviewCount"
                type="number"
                min="1"
                :disabled="!isAdmin"
              />
            </div>
          </div>

          <div class="grid gap-1.5">
            <Label for="subject-edit-desc">{{ t('subjects.description') }}</Label>
            <Input
              id="subject-edit-desc"
              v-model="editDescription"
              :disabled="!isAdmin"
              :placeholder="t('subjects.descriptionPlaceholderOptional')"
            />
          </div>

          <!-- 次要高级设置：URL 标识（slug） -->
          <div>
            <button
              type="button"
              class="inline-flex items-center gap-1 text-footnote text-muted-foreground hover:text-foreground"
              @click="showEditAdvanced = !showEditAdvanced"
            >
              <ChevronDown class="size-3.5 transition-transform" :class="showEditAdvanced ? 'rotate-180' : ''" />
              {{ t('subjects.advancedSettings') }}
            </button>
            <div v-if="showEditAdvanced" class="mt-2 grid gap-1.5 rounded-lg bg-muted/40 p-3">
              <Label for="subject-edit-slug">{{ t('subjects.slugLabel') }}</Label>
              <Input
                id="subject-edit-slug"
                v-model="editSlug"
                :disabled="!isAdmin"
                :placeholder="t('subjects.slugPlaceholderFull')"
              />
              <p class="text-caption text-muted-foreground">{{ t('subjects.slugHint') }}</p>
            </div>
          </div>

          <div v-if="isAdmin" class="flex items-center justify-end gap-2">
            <Button
              v-if="isEditDirty"
              variant="ghost"
              size="sm"
              :disabled="savingEdit"
              @click="syncEditForm(selectedSubject)"
            >
              {{ t('common.cancel') }}
            </Button>
            <Button
              size="sm"
              :disabled="!isEditDirty || savingEdit"
              @click="saveSelectedSubject"
            >
              {{ savingEdit ? t('common.saving') : t('subjects.saveChanges') }}
            </Button>
          </div>
        </div>

        <!-- 成员管理（内嵌，替代旧弹窗） -->
        <div v-if="canManageSelectedMembers" class="grid gap-4 border-t border-border pt-5">
          <div class="flex items-center justify-between gap-2">
            <div>
              <h4 class="text-headline">{{ t('subjects.members') }}</h4>
              <p class="text-footnote text-muted-foreground">{{ t('subjectMembers.description') }}</p>
            </div>
            <span class="text-footnote text-muted-foreground tabular-nums">
              {{ t('subjects.memberCount', { count: members.length }) }}
            </span>
          </div>

          <!-- 添加成员 -->
          <div class="flex flex-wrap items-center gap-2 rounded-lg bg-muted/50 p-3">
            <Select v-model="addUserId">
              <SelectTrigger class="min-w-44 flex-1 bg-background">
                <SelectValue :placeholder="t('subjectMembers.selectTeacher')" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-for="u in candidateUsers" :key="u.id" :value="String(u.id)">
                  {{ t('subjectMembers.userDisplay', { name: u.full_name || u.username, username: u.username }) }}
                </SelectItem>
              </SelectContent>
            </Select>
            <Select v-model="addRole">
              <SelectTrigger class="w-36 bg-background">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-for="opt in roleOptions" :key="opt.value" :value="opt.value">
                  {{ opt.label }}
                </SelectItem>
              </SelectContent>
            </Select>
            <Button size="sm" :disabled="!addUserId || savingMember" @click="handleAddMember">
              <UserPlus class="mr-1 size-4" />{{ t('subjectMembers.add') }}
            </Button>
          </div>

          <div v-if="membersLoading" class="flex items-center justify-center py-6">
            <Spinner class="size-5" />
          </div>

          <div v-else-if="!members.length" class="flex items-center gap-2 py-4 text-callout text-muted-foreground">
            <Users class="size-4" aria-hidden="true" />
            <span>{{ t('subjectMembers.empty') }}</span>
          </div>

          <ul v-else class="divide-y divide-border-muted">
            <li v-for="m in members" :key="m.id" class="flex items-center justify-between gap-3 py-2.5">
              <div class="min-w-0 flex-1">
                <div class="truncate text-body font-medium">{{ m.full_name || m.username || `#${m.user_id}` }}</div>
                <div v-if="m.username" class="truncate text-footnote text-muted-foreground">@{{ m.username }}</div>
              </div>
              <Select :model-value="m.role" @update:model-value="(v) => handleChangeMemberRole(m, String(v))">
                <SelectTrigger class="h-8 w-32">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem v-for="opt in roleOptions" :key="opt.value" :value="opt.value">
                    {{ opt.label }}
                  </SelectItem>
                </SelectContent>
              </Select>
              <Button
                variant="ghost"
                size="icon-sm"
                class="text-muted-foreground hover:text-destructive"
                :aria-label="t('common.delete')"
                @click="handleRemoveMember(m)"
              >
                <Trash2 class="size-4" />
              </Button>
            </li>
          </ul>
        </div>
      </template>

      <div v-else class="flex flex-1 flex-col items-center justify-center gap-2 py-16 text-center text-muted-foreground">
        <BookOpen class="size-8" />
        <p class="text-callout">{{ t('subjects.selectHint') }}</p>
      </div>
    </section>
  </div>

  <!-- 新建题库对话框 -->
  <Dialog v-model:open="createDialogOpen">
    <DialogContent class="sm:max-w-lg">
      <DialogHeader>
        <DialogTitle>{{ t('subjects.createNew') }}</DialogTitle>
        <DialogDescription>{{ t('subjects.dialogDescription') }}</DialogDescription>
      </DialogHeader>

      <div class="grid gap-4 py-2">
        <SubjectAppearancePicker
          :subject-id="subjectList.length + 1"
          :name="createName"
          :icon="createIcon"
          :color="createColor"
          @update:icon="createIcon = $event"
          @update:color="createColor = $event"
        />

        <div class="grid gap-1.5">
          <Label for="subject-create-name">{{ t('common.name') }}</Label>
          <Input
            id="subject-create-name"
            v-model="createName"
            :placeholder="t('subjects.namePlaceholderFull')"
            @keydown.enter.prevent="submitCreate"
          />
        </div>

        <div class="grid gap-1.5">
          <Label for="subject-create-desc">{{ t('subjects.description') }}</Label>
          <Input
            id="subject-create-desc"
            v-model="createDescription"
            :placeholder="t('subjects.descriptionPlaceholderOptional')"
          />
        </div>

        <div>
          <button
            type="button"
            class="inline-flex items-center gap-1 text-footnote text-muted-foreground hover:text-foreground"
            @click="showCreateAdvanced = !showCreateAdvanced"
          >
            <ChevronDown class="size-3.5 transition-transform" :class="showCreateAdvanced ? 'rotate-180' : ''" />
            {{ t('subjects.advancedSettings') }}
          </button>
          <div v-if="showCreateAdvanced" class="mt-2 grid gap-3 rounded-lg bg-muted/40 p-3 sm:grid-cols-2">
            <div class="grid gap-1.5">
              <Label for="subject-create-slug">{{ t('subjects.slugLabel') }}</Label>
              <Input
                id="subject-create-slug"
                v-model="createSlug"
                :placeholder="t('subjects.slugAutoPlaceholder')"
              />
            </div>
            <div class="grid gap-1.5">
              <Label for="subject-create-review">{{ t('subjects.requiredReviewCount') }}</Label>
              <Input
                id="subject-create-review"
                v-model.number="createRequiredReviewCount"
                type="number"
                min="1"
              />
            </div>
          </div>
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" :disabled="creating" @click="createDialogOpen = false">
          {{ t('common.cancel') }}
        </Button>
        <Button :disabled="creating" @click="submitCreate">
          {{ creating ? t('common.saving') : t('subjects.create') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
