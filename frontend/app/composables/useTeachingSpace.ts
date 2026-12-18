import { computed, watch } from 'vue'
import { translate } from '@/lib/locale'
import { normalizeSpace, PERSONAL_SPACE, spaceTeamId, teamSpace } from '@/lib/assessments'
import type { SpaceKey } from '@/types/assessment'

/** 空间切换器的一个选项。 */
export interface TeachingSpaceOption {
  value: SpaceKey
  label: string
}

/**
 * 教学闭环(任务与批改 / 班级与学生)当前所在空间。
 *
 * - 空间取值:个人空间 `me` 或已加入团队 `team:{id}`,与题库选择器无关;
 * - 在“任务与批改”和“班级与学生”两页之间共享(useState),并同步到 URL `?space=`,
 *   便于分享链接与刷新后保持;
 * - 只有加入了团队时才需要展示切换器(`hasTeams`),单人模式零噪音;
 * - 能力判定与后端 assessment_authz 一致:个人空间本人全权;团队 viewer 只读,
 *   editor / manager 可录分、布置与维护名册;超管全权。
 */
export function useTeachingSpace() {
  const route = useRoute()
  const router = useRouter()
  const { teams, loaded, refreshTeams } = useTeams()
  const { user } = useAuth()
  const space = useState<SpaceKey>('teaching-space', () => normalizeSpace(route.query.space))

  // 首次进入时以 URL 为准;之后 URL 变化(如浏览器前进后退)也同步回状态
  watch(
    () => route.query.space,
    (raw) => {
      if (raw !== undefined) space.value = normalizeSpace(raw)
    },
  )

  /** 当前用户已加入的团队(含只读角色)。 */
  const memberTeams = computed(() => teams.value.filter((team) => team.my_role != null))

  const hasTeams = computed(() => memberTeams.value.length > 0)

  const options = computed<TeachingSpaceOption[]>(() => [
    { value: PERSONAL_SPACE, label: translate('teachingSpace.personal') },
    ...memberTeams.value.map((team) => ({ value: teamSpace(team.id), label: team.name })),
  ])

  const currentTeam = computed(() => {
    const id = spaceTeamId(space.value)
    return id == null ? null : (teams.value.find((team) => team.id === id) ?? null)
  })

  const currentLabel = computed(
    () => options.value.find((opt) => opt.value === space.value)?.label ?? translate('teachingSpace.personal'),
  )

  /** 能否维护名册、布置 / 再布置任务、修改任务设置(MANAGE)。 */
  const canManage = computed(() => {
    if (user.value?.is_superuser || space.value === PERSONAL_SPACE) return true
    const role = currentTeam.value?.my_role
    return role === 'editor' || role === 'manager'
  })

  /** 能否录分 / 导分 / 改错题状态(EDIT);本轮与 MANAGE 门槛相同。 */
  const canGrade = canManage

  /**
   * 按实体归属(而非当前空间)判断写权限:用于任务详情、学生错题本等按 id 打开的页面。
   * 个人空间实体只有本人能打开,因此直接视为可写。
   */
  const canManageOwner = (entity: { owner_type: string; owner_id: number } | null | undefined): boolean => {
    if (!entity) return false
    if (user.value?.is_superuser || entity.owner_type !== 'team') return true
    const role = teams.value.find((team) => team.id === entity.owner_id)?.my_role
    return role === 'editor' || role === 'manager'
  }

  const setSpace = async (next: SpaceKey) => {
    space.value = next
    const query = { ...route.query }
    if (next === PERSONAL_SPACE) delete query.space
    else query.space = next
    await router.replace({ query })
  }

  const ensureTeams = async () => {
    if (!loaded.value) await refreshTeams().catch(() => {})
    // 已退出 / 被删除的团队空间回落到个人空间
    const id = spaceTeamId(space.value)
    if (id != null && !memberTeams.value.some((team) => team.id === id) && !user.value?.is_superuser) {
      await setSpace(PERSONAL_SPACE)
    }
  }

  return {
    space,
    options,
    hasTeams,
    currentTeam,
    currentLabel,
    canManage,
    canGrade,
    canManageOwner,
    setSpace,
    ensureTeams,
  }
}
