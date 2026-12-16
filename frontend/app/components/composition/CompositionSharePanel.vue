<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ArrowRightLeft, Trash2, UserPlus, Users } from '@lucide/vue'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { getApiErrorDetail } from '@/lib/apiErrors'
import type { Composition, CompositionGrant, GrantRole, OwnerType } from '@/types/composition'

const props = defineProps<{
  composition: Composition
}>()
const emit = defineEmits<{
  transferred: [comp: Composition]
}>()

interface UserOption {
  id: number
  username: string
  full_name?: string | null
  is_active?: boolean
}

const { t } = useI18n()
const { $api } = useNuxtApp()
const { user } = useAuth()
const { teams, refreshTeams } = useTeams()
const { listGrants, upsertGrant, deleteGrant, transferComposition } = useCompositions()

const isOwner = computed(() => props.composition.my_role === 'owner' || !!user.value?.is_superuser)

const grants = ref<CompositionGrant[]>([])
const loadingGrants = ref(false)
const users = ref<UserOption[]>([])

const principalType = ref<OwnerType>('user')
const principalId = ref<string>('')
const grantRole = ref<GrantRole>('viewer')
const savingGrant = ref(false)

const transferTarget = ref<string>('')
const transferring = ref(false)
const blockedSummary = ref<string | null>(null)

const loadGrants = async () => {
  loadingGrants.value = true
  try {
    grants.value = await listGrants(props.composition.id)
  } catch {
    grants.value = []
  } finally {
    loadingGrants.value = false
  }
}

const loadOptions = async () => {
  await refreshTeams().catch(() => {})
  try {
    users.value = await $api<UserOption[]>('/users', { query: { limit: 200 } })
  } catch {
    users.value = []
  }
}

watch(() => props.composition.id, () => { void loadGrants() })
onMounted(() => {
  void loadGrants()
  void loadOptions()
})

const handleAddGrant = async () => {
  if (!principalId.value) return
  savingGrant.value = true
  blockedSummary.value = null
  try {
    await upsertGrant(props.composition.id, {
      principal_type: principalType.value,
      principal_id: Number(principalId.value),
      role: grantRole.value,
    })
    principalId.value = ''
    await loadGrants()
    toast.success(t('compositions.share.grantAdded'))
  } catch (e: any) {
    const msg = getApiErrorDetail(e, e.message)
    blockedSummary.value = msg
    toast.error(msg)
  } finally {
    savingGrant.value = false
  }
}

const handleDeleteGrant = async (grant: CompositionGrant) => {
  try {
    await deleteGrant(props.composition.id, grant.id)
    grants.value = grants.value.filter((g) => g.id !== grant.id)
    toast.success(t('compositions.share.grantRemoved'))
  } catch (e: any) {
    toast.error(getApiErrorDetail(e, e.message))
  }
}

const handleTransfer = async () => {
  if (!transferTarget.value) return
  transferring.value = true
  blockedSummary.value = null
  try {
    const isMe = transferTarget.value === 'me'
    const ownerType: OwnerType = isMe ? 'user' : 'team'
    const ownerId = isMe ? (user.value?.id ?? 0) : Number(transferTarget.value.slice(5))
    const updated = await transferComposition(props.composition.id, {
      expected_revision: props.composition.revision,
      owner_type: ownerType,
      owner_id: ownerId,
      target_folder_id: null,
    })
    emit('transferred', updated)
    toast.success(t('compositions.share.transferred'))
  } catch (e: any) {
    const msg = getApiErrorDetail(e, e.message)
    blockedSummary.value = msg
    toast.error(msg)
  } finally {
    transferring.value = false
  }
}
</script>

<template>
  <div class="space-y-5">
    <div v-if="blockedSummary" class="rounded-lg border border-warning/30 bg-warning-soft p-3 text-footnote text-foreground">
      {{ blockedSummary }}
    </div>

    <!-- 协作者授权列表 -->
    <div class="space-y-2.5">
      <div class="flex items-center gap-1.5 text-callout font-medium">
        <Users class="size-4 text-muted-foreground" />
        {{ t('compositions.share.collaborators') }}
      </div>

      <div v-if="isOwner" class="space-y-2 rounded-lg bg-muted/50 p-2.5">
        <div class="grid grid-cols-2 gap-2">
          <Select v-model="principalType">
            <SelectTrigger class="h-8 bg-background text-footnote">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="user">{{ t('compositions.share.userPrincipal') }}</SelectItem>
              <SelectItem value="team">{{ t('compositions.share.teamPrincipal') }}</SelectItem>
            </SelectContent>
          </Select>
          <Select v-model="grantRole">
            <SelectTrigger class="h-8 bg-background text-footnote">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="viewer">{{ t('compositions.roles.viewer') }}</SelectItem>
              <SelectItem value="editor">{{ t('compositions.roles.editor') }}</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <Select v-model="principalId">
          <SelectTrigger class="h-8 w-full bg-background text-footnote">
            <SelectValue :placeholder="t('compositions.share.selectPrincipal')" />
          </SelectTrigger>
          <SelectContent>
            <template v-if="principalType === 'user'">
              <SelectItem v-for="u in users.filter((u) => u.is_active !== false)" :key="u.id" :value="String(u.id)">
                {{ u.full_name || u.username }}
              </SelectItem>
            </template>
            <template v-else>
              <SelectItem v-for="team in teams" :key="team.id" :value="String(team.id)">
                {{ team.name }}
              </SelectItem>
            </template>
          </SelectContent>
        </Select>

        <Button shape="rect" size="sm" class="w-full" :disabled="!principalId || savingGrant" @click="handleAddGrant">
          <Spinner v-if="savingGrant" class="mr-1.5 size-3.5" />
          <UserPlus v-else class="mr-1.5 size-3.5" />
          {{ t('compositions.share.addCollaborator') }}
        </Button>
      </div>

      <div v-if="loadingGrants" class="flex justify-center py-4">
        <Spinner class="size-4" />
      </div>
      <ul v-else-if="grants.length" class="divide-y divide-border rounded-lg border border-border">
        <li v-for="g in grants" :key="g.id" class="flex items-center justify-between gap-2 px-3 py-2 text-footnote">
          <div class="min-w-0 flex-1">
            <div class="truncate font-medium">{{ g.principal_name || `${g.principal_type}:${g.principal_id}` }}</div>
            <div class="text-caption text-muted-foreground">{{ t(`compositions.roles.${g.role}`) }}</div>
          </div>
          <Button
            v-if="isOwner"
            variant="ghost"
            size="icon-sm"
            class="text-muted-foreground hover:text-destructive"
            :aria-label="t('common.delete')"
            @click="handleDeleteGrant(g)"
          >
            <Trash2 class="size-3.5" />
          </Button>
        </li>
      </ul>
      <p v-else class="text-footnote text-muted-foreground">{{ t('compositions.share.noCollaborators') }}</p>
    </div>

    <!-- 转移归属 -->
    <div v-if="isOwner" class="space-y-2 border-t border-border pt-4">
      <Label class="flex items-center gap-1.5 text-callout font-medium">
        <ArrowRightLeft class="size-4 text-muted-foreground" />
        {{ t('compositions.share.transferTitle') }}
      </Label>
      <Select v-model="transferTarget">
        <SelectTrigger class="h-8 w-full text-footnote">
          <SelectValue :placeholder="t('compositions.share.selectTransferTarget')" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="me">{{ t('nav.myCompositions') }}</SelectItem>
          <SelectItem v-for="team in teams" :key="team.id" :value="`team:${team.id}`">
            {{ team.name }}
          </SelectItem>
        </SelectContent>
      </Select>
      <Button
        shape="rect"
        size="sm"
        variant="outline"
        class="w-full"
        :disabled="!transferTarget || transferring"
        @click="handleTransfer"
      >
        <Spinner v-if="transferring" class="mr-1.5 size-3.5" />
        {{ t('compositions.share.transferAction') }}
      </Button>
    </div>
  </div>
</template>
