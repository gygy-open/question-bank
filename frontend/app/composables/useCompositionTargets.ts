import { computed } from 'vue'
import { translate } from '@/lib/locale'
import { canWriteComposition } from '@/lib/compositions'
import type { Composition, OwnerType } from '@/types/composition'

export interface CompositionTarget {
  composition: Composition
  /** 归属标签：我的 / 团队名 / 与我共享。 */
  ownerLabel: string
}

export interface OwnerChoice {
  /** Select 的取值：'me' 或 'team:{id}'。 */
  value: string
  label: string
  owner_type: OwnerType
  /** 个人归属为 null，由后端注入当前用户。 */
  owner_id: number | null
}

/**
 * 跨归属者列出当前用户可写入的稿件（我的 + 可编辑团队 + 共享给我且可编辑），
 * 以及可作为新稿件/副本目标的归属选项。供加入稿件、插入稿件、导入复核与创建副本共用。
 */
export function useCompositionTargets() {
  const api = useCompositions()
  const { teams, loaded, refreshTeams } = useTeams()
  const { user } = useAuth()

  const writableTeams = computed(() =>
    teams.value.filter((team) => user.value?.is_superuser || team.my_role === 'editor' || team.my_role === 'manager'),
  )

  const ownerChoices = computed<OwnerChoice[]>(() => [
    { value: 'me', label: translate('nav.myCompositions'), owner_type: 'user', owner_id: null },
    ...writableTeams.value.map((team) => ({
      value: `team:${team.id}`,
      label: team.name,
      owner_type: 'team' as const,
      owner_id: team.id,
    })),
  ])

  const ensureTeams = async () => {
    if (!loaded.value) await refreshTeams().catch(() => {})
  }

  const ownerLabelOf = (comp: Composition, viaShare: boolean): string => {
    if (viaShare) return translate('nav.sharedWithMe')
    if (comp.owner_type === 'team') {
      return teams.value.find((team) => team.id === comp.owner_id)?.name ?? translate('nav.teams')
    }
    return translate('nav.myCompositions')
  }

  const loadWritableTargets = async (
    opts: { keyword?: string; access?: 'write' | 'read' } = {},
  ): Promise<CompositionTarget[]> => {
    await ensureTeams()
    const keyword = opts.keyword?.trim() || undefined
    const readOnly = opts.access === 'read'
    const listedTeams = readOnly ? teams.value : writableTeams.value
    const [mine, shared, ...teamLists] = await Promise.all([
      api.listCompositionsByOwner('me', { keyword }),
      api.listCompositionsByOwner('shared-with-me', { keyword }),
      ...listedTeams.map((team) => api.listCompositionsByOwner(`team:${team.id}`, { keyword })),
    ])
    const byId = new Map<number, CompositionTarget>()
    for (const comp of [...mine, ...teamLists.flat()]) {
      byId.set(comp.id, { composition: comp, ownerLabel: ownerLabelOf(comp, false) })
    }
    for (const comp of shared) {
      if (!byId.has(comp.id) && (readOnly || canWriteComposition(comp))) {
        byId.set(comp.id, { composition: comp, ownerLabel: ownerLabelOf(comp, true) })
      }
    }
    return [...byId.values()].sort((a, b) =>
      a.composition.updated_at < b.composition.updated_at ? 1 : -1,
    )
  }

  const choiceFor = (value: string): OwnerChoice =>
    ownerChoices.value.find((choice) => choice.value === value) ?? ownerChoices.value[0]!

  return { writableTeams, ownerChoices, ensureTeams, loadWritableTargets, choiceFor }
}
