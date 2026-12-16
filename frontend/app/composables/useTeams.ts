import { computed, ref } from 'vue'

export type TeamRole = 'viewer' | 'editor' | 'manager'

export interface TeamItem {
  id: number
  name: string
  description: string | null
  member_revision: number
  legacy_subject_id: number | null
  legacy_subject_name: string | null
  is_legacy: boolean
  my_role: TeamRole | null
  member_count: number
  created_by: number | null
  created_at: string
  updated_at: string
}

export interface TeamMemberItem {
  user_id: number
  username: string
  full_name: string | null
  avatar_url: string | null
  is_active: boolean
  role: TeamRole
  created_at: string | null
}

/**
 * 共享团队列表状态：供设置中心团队管理、侧边栏组稿导航和组稿归属选择复用。
 */
export function useTeams() {
  const teams = useState<TeamItem[]>('teams-list', () => [])
  const loaded = useState<boolean>('teams-loaded', () => false)
  const loading = ref(false)
  const { $api } = useNuxtApp()

  const refreshTeams = async () => {
    loading.value = true
    try {
      teams.value = await $api<TeamItem[]>('/teams')
      loaded.value = true
    } finally {
      loading.value = false
    }
  }

  const createTeam = async (payload: { name: string; description?: string | null }) => {
    const created = await $api<TeamItem>('/teams', { method: 'POST', body: payload })
    teams.value = [...teams.value, created]
    return created
  }

  const updateTeam = async (id: number, payload: { name?: string; description?: string | null }) => {
    const updated = await $api<TeamItem>(`/teams/${id}`, { method: 'PATCH', body: payload })
    teams.value = teams.value.map((t) => (t.id === id ? updated : t))
    return updated
  }

  const deleteTeam = async (id: number) => {
    await $api<void>(`/teams/${id}`, { method: 'DELETE' })
    teams.value = teams.value.filter((t) => t.id !== id)
  }

  const listMembers = async (teamId: number) => {
    return await $api<TeamMemberItem[]>(`/teams/${teamId}/members`)
  }

  const upsertMember = async (
    teamId: number,
    userId: number,
    role: TeamRole,
    grantMissingBankViewer = false,
  ) => {
    return await $api<TeamMemberItem>(`/teams/${teamId}/members/${userId}`, {
      method: 'PUT',
      body: { role, grant_missing_bank_viewer: grantMissingBankViewer },
    })
  }

  const removeMember = async (teamId: number, userId: number) => {
    await $api<void>(`/teams/${teamId}/members/${userId}`, { method: 'DELETE' })
  }

  const convertStandalone = async (teamId: number) => {
    const updated = await $api<TeamItem>(`/teams/${teamId}/convert-standalone`, { method: 'POST' })
    teams.value = teams.value.map((t) => (t.id === teamId ? updated : t))
    return updated
  }

  return {
    teams,
    loaded,
    loading,
    hasTeams: computed(() => teams.value.length > 0),
    refreshTeams,
    createTeam,
    updateTeam,
    deleteTeam,
    listMembers,
    upsertMember,
    removeMember,
    convertStandalone,
  }
}
