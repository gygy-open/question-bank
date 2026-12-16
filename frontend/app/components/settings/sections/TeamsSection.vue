<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ArrowRight, Plus, Shield, Trash2, UserPlus, Users } from '@lucide/vue'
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
import { confirmAction } from '@/composables/useConfirm'
import { undoToast } from '@/lib/undoToast'
import { getApiErrorDetail } from '@/lib/apiErrors'
import type { TeamItem, TeamMemberItem, TeamRole } from '@/composables/useTeams'

interface UserOption {
  id: number
  username: string
  full_name?: string | null
  is_active?: boolean
}

const { t } = useI18n()
const { $api } = useNuxtApp()
const router = useRouter()
const {
  teams,
  loading: teamsLoading,
  refreshTeams,
  createTeam,
  updateTeam,
  deleteTeam,
  listMembers,
  upsertMember,
  removeMember,
  convertStandalone,
} = useTeams()

const selectedTeamId = ref<number | null>(null)
const selectedTeam = computed<TeamItem | null>(
  () => teams.value.find((item) => item.id === selectedTeamId.value) ?? null,
)
const canManageSelected = computed(() => selectedTeam.value?.my_role === 'manager')

// --- 成员列表 ---
const members = ref<TeamMemberItem[]>([])
const membersLoading = ref(false)
const allUsers = ref<UserOption[]>([])
const addUserId = ref<string>('')
const addRole = ref<TeamRole>('editor')
const savingMember = ref(false)

const roleOptions = computed<{ value: TeamRole; label: string }[]>(() => [
  { value: 'viewer', label: t('teams.roles.viewer') },
  { value: 'editor', label: t('teams.roles.editor') },
  { value: 'manager', label: t('teams.roles.manager') },
])

const candidateUsers = computed(() => {
  const existing = new Set(members.value.map((m) => m.user_id))
  return allUsers.value.filter((u) => u.is_active !== false && !existing.has(u.id))
})

const loadMembers = async (teamId: number) => {
  membersLoading.value = true
  try {
    members.value = await listMembers(teamId)
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
    members.value = []
  } finally {
    membersLoading.value = false
  }
}

const loadUsers = async () => {
  try {
    allUsers.value = await $api<UserOption[]>('/users', { query: { limit: 200 } })
  } catch {
    allUsers.value = []
  }
}

watch(selectedTeamId, (id) => {
  if (id !== null) void loadMembers(id)
  else members.value = []
})

onMounted(async () => {
  await Promise.all([refreshTeams(), loadUsers()])
  if (teams.value.length && selectedTeamId.value === null) {
    selectedTeamId.value = teams.value[0]!.id
  }
})

// --- 创建 / 编辑团队对话框 ---
const dialogOpen = ref(false)
const editingTeam = ref<TeamItem | null>(null)
const formName = ref('')
const formDesc = ref('')
const submittingForm = ref(false)

const openCreate = () => {
  editingTeam.value = null
  formName.value = ''
  formDesc.value = ''
  dialogOpen.value = true
}

const openEdit = (team: TeamItem) => {
  editingTeam.value = team
  formName.value = team.name
  formDesc.value = team.description ?? ''
  dialogOpen.value = true
}

const submitTeamForm = async () => {
  const name = formName.value.trim()
  if (!name) {
    toast.error(t('apiErrors.team.name_required'))
    return
  }
  submittingForm.value = true
  try {
    if (editingTeam.value) {
      await updateTeam(editingTeam.value.id, { name, description: formDesc.value.trim() || null })
      toast.success(t('teams.toast.updated'))
    } else {
      const created = await createTeam({ name, description: formDesc.value.trim() || null })
      selectedTeamId.value = created.id
      toast.success(t('teams.toast.created'))
    }
    dialogOpen.value = false
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  } finally {
    submittingForm.value = false
  }
}

const handleDeleteTeam = async (team: TeamItem) => {
  const ok = await confirmAction({
    title: t('teams.deleteConfirmTitle', { name: team.name }),
    description: t('teams.deleteConfirmDescription'),
    confirmLabel: t('common.delete'),
    destructive: true,
  })
  if (!ok) return
  try {
    await deleteTeam(team.id)
    toast.success(t('teams.toast.deleted'))
    if (selectedTeamId.value === team.id) {
      selectedTeamId.value = teams.value[0]?.id ?? null
    }
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  }
}

const handleConvertStandalone = async (team: TeamItem) => {
  const ok = await confirmAction({
    title: t('teams.convertConfirmTitle', { name: team.name }),
    description: t('teams.convertConfirmDescription'),
    confirmLabel: t('teams.convertStandalone'),
  })
  if (!ok) return
  try {
    await convertStandalone(team.id)
    toast.success(t('teams.toast.converted'))
    await loadMembers(team.id)
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  }
}

const handleAddMember = async () => {
  if (!selectedTeam.value || !addUserId.value) return
  savingMember.value = true
  try {
    await upsertMember(selectedTeam.value.id, Number(addUserId.value), addRole.value)
    addUserId.value = ''
    await Promise.all([loadMembers(selectedTeam.value.id), refreshTeams()])
    toast.success(t('teams.toast.memberAdded'))
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  } finally {
    savingMember.value = false
  }
}

const handleChangeRole = async (member: TeamMemberItem, nextRole: TeamRole) => {
  if (!selectedTeam.value || member.role === nextRole) return
  try {
    await upsertMember(selectedTeam.value.id, member.user_id, nextRole)
    member.role = nextRole
    toast.success(t('teams.toast.roleUpdated'))
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  }
}

const handleRemoveMember = async (member: TeamMemberItem) => {
  if (!selectedTeam.value) return
  const teamId = selectedTeam.value.id
  const previousRole = member.role
  try {
    await removeMember(teamId, member.user_id)
    members.value = members.value.filter((m) => m.user_id !== member.user_id)
    await refreshTeams()
    undoToast(
      t('teams.toast.memberRemoved', { name: member.full_name || member.username }),
      () => upsertMember(teamId, member.user_id, previousRole),
      () => Promise.all([loadMembers(teamId), refreshTeams()]),
    )
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  }
}
</script>

<template>
  <!-- 模板 B 分栏：左侧团队列表 + 右侧成员详情 -->
  <div class="grid gap-6 md:grid-cols-[17rem_minmax(0,1fr)]">
    <section class="flex flex-col gap-3 rounded-xl border border-border bg-card p-3">
      <div class="flex items-center justify-between px-1">
        <span class="text-headline">{{ t('teams.listTitle') }}</span>
        <Button size="sm" @click="openCreate">
          <Plus class="mr-1 size-4" />{{ t('teams.create') }}
        </Button>
      </div>

      <div v-if="teamsLoading && !teams.length" class="flex items-center justify-center py-10">
        <Spinner class="size-5" />
      </div>

      <div v-else-if="!teams.length" class="flex flex-col items-center gap-2 px-3 py-10 text-center">
        <Users class="size-7 text-muted-foreground" />
        <p class="text-callout text-muted-foreground">{{ t('teams.empty') }}</p>
        <Button size="sm" variant="outline" @click="openCreate">{{ t('teams.create') }}</Button>
      </div>

      <ul v-else class="space-y-1">
        <li v-for="team in teams" :key="team.id">
          <button
            type="button"
            class="flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left transition-colors"
            :class="selectedTeamId === team.id ? 'bg-tint-soft text-tint-soft-foreground' : 'hover:bg-muted'"
            @click="selectedTeamId = team.id"
          >
            <div class="min-w-0 flex-1">
              <div class="truncate text-callout font-medium">{{ team.name }}</div>
              <div class="truncate text-footnote text-muted-foreground">
                {{ team.is_legacy ? t('teams.legacyBadge') : t('teams.memberCount', { count: team.member_count }) }}
              </div>
            </div>
          </button>
        </li>
      </ul>
    </section>

    <section class="flex flex-col gap-4 rounded-xl border border-border bg-card p-5">
      <template v-if="selectedTeam">
        <div class="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
          <div class="min-w-0 flex-1 space-y-1">
            <div class="flex items-center gap-2">
              <h3 class="truncate text-title">{{ selectedTeam.name }}</h3>
              <span
                v-if="selectedTeam.is_legacy"
                class="rounded-full bg-info-soft px-2.5 py-0.5 text-caption font-medium text-info"
              >
                {{ t('teams.legacyBadge') }}
              </span>
            </div>
            <p v-if="selectedTeam.description" class="text-callout text-muted-foreground">
              {{ selectedTeam.description }}
            </p>
          </div>
          <div v-if="canManageSelected" class="flex items-center gap-2">
            <Button size="sm" variant="outline" @click="openEdit(selectedTeam)">
              {{ t('common.edit') }}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              class="text-destructive hover:bg-destructive/10 hover:text-destructive"
              @click="handleDeleteTeam(selectedTeam)"
            >
              <Trash2 class="mr-1 size-4" />{{ t('common.delete') }}
            </Button>
          </div>
        </div>

        <!-- 关联题库团队（题库共享区）只读说明与转为独立团队入口 -->
        <div
          v-if="selectedTeam.is_legacy"
          class="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-info/30 bg-info-soft p-3.5 text-callout"
        >
          <div class="min-w-0 flex-1 space-y-0.5">
            <p class="font-medium text-foreground">{{ t('teams.legacyNoticeTitle', { bank: selectedTeam.legacy_subject_name || selectedTeam.name }) }}</p>
            <p class="text-footnote text-muted-foreground">
              {{ t('teams.legacyNoticeDescription') }}
            </p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" @click="router.push('/settings/subjects')">
              {{ t('teams.manageBankMembers') }}
              <ArrowRight class="ml-1 size-3.5" />
            </Button>
            <Button v-if="canManageSelected" size="sm" @click="handleConvertStandalone(selectedTeam)">
              {{ t('teams.convertStandalone') }}
            </Button>
          </div>
        </div>

        <!-- 独立团队添加成员 -->
        <div
          v-else-if="canManageSelected"
          class="flex flex-wrap items-center gap-2 rounded-lg bg-muted/50 p-3"
        >
          <Select v-model="addUserId">
            <SelectTrigger class="min-w-44 flex-1 bg-background">
              <SelectValue :placeholder="t('teams.selectUserPlaceholder')" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="u in candidateUsers" :key="u.id" :value="String(u.id)">
                {{ u.full_name ? `${u.full_name} (${u.username})` : u.username }}
              </SelectItem>
            </SelectContent>
          </Select>
          <Select v-model="addRole">
            <SelectTrigger class="w-32 bg-background">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="opt in roleOptions" :key="opt.value" :value="opt.value">
                {{ opt.label }}
              </SelectItem>
            </SelectContent>
          </Select>
          <Button size="sm" :disabled="!addUserId || savingMember" @click="handleAddMember">
            <Spinner v-if="savingMember" class="mr-1.5 size-3.5" />
            <UserPlus v-else class="mr-1.5 size-4" />
            {{ t('teams.addMember') }}
          </Button>
        </div>

        <!-- 成员列表 -->
        <div v-if="membersLoading" class="flex items-center justify-center py-10">
          <Spinner class="size-5" />
        </div>
        <ul v-else class="divide-y divide-border">
          <li
            v-for="m in members"
            :key="m.user_id"
            class="flex items-center justify-between gap-3 py-2.5"
          >
            <div class="min-w-0 flex-1">
              <div class="truncate text-callout font-medium">{{ m.full_name || m.username }}</div>
              <div class="truncate text-footnote text-muted-foreground">{{ m.username }}</div>
            </div>

            <div class="flex items-center gap-2">
              <Select
                v-if="canManageSelected && !selectedTeam.is_legacy"
                :model-value="m.role"
                @update:model-value="(val) => handleChangeRole(m, val as TeamRole)"
              >
                <SelectTrigger class="h-8 w-28">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem v-for="opt in roleOptions" :key="opt.value" :value="opt.value">
                    {{ opt.label }}
                  </SelectItem>
                </SelectContent>
              </Select>
              <span v-else class="inline-flex items-center gap-1 text-footnote text-muted-foreground">
                <Shield class="size-3.5" />{{ t(`teams.roles.${m.role}`) }}
              </span>

              <Button
                v-if="canManageSelected && !selectedTeam.is_legacy"
                variant="ghost"
                size="icon-sm"
                class="text-muted-foreground hover:text-destructive"
                :aria-label="t('teams.removeMember')"
                @click="handleRemoveMember(m)"
              >
                <Trash2 class="size-4" />
              </Button>
            </div>
          </li>
        </ul>
      </template>

      <div v-else class="flex flex-1 flex-col items-center justify-center gap-2 py-16 text-center text-muted-foreground">
        <Users class="size-8" />
        <p class="text-callout">{{ t('teams.selectHint') }}</p>
      </div>
    </section>
  </div>

  <!-- 新建 / 编辑团队对话框 -->
  <Dialog v-model:open="dialogOpen">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>{{ editingTeam ? t('teams.editTitle') : t('teams.createTitle') }}</DialogTitle>
        <DialogDescription>{{ t('teams.dialogDescription') }}</DialogDescription>
      </DialogHeader>
      <div class="space-y-4 py-2">
        <div class="space-y-1.5">
          <Label>{{ t('teams.nameLabel') }}</Label>
          <Input v-model="formName" :placeholder="t('teams.namePlaceholder')" />
        </div>
        <div class="space-y-1.5">
          <Label>{{ t('teams.descriptionLabel') }}</Label>
          <Input v-model="formDesc" :placeholder="t('teams.descriptionPlaceholder')" />
        </div>
      </div>
      <DialogFooter>
        <Button variant="outline" @click="dialogOpen = false">{{ t('common.cancel') }}</Button>
        <Button :disabled="submittingForm" @click="submitTeamForm">
          <Spinner v-if="submittingForm" class="mr-1.5 size-3.5" />
          {{ t('common.save') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
