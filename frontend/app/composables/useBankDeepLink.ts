import { onActivated, onDeactivated, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

/**
 * 题库导航组页面的 `?bank=<id>` 深链同步：
 * - 打开页面时若 URL 带 `?bank=<id>` 且在当前用户可访问题库列表内，则自动切换并提示；
 * - 若无权访问该题库，则不切换、给出提示并从 URL 移除该参数；
 * - 页面处于激活态时，URL 始终同步带上当前题库的 `?bank=<id>`，便于直接分享链接。
 */
export function useBankDeepLink() {
  const route = useRoute()
  const router = useRouter()
  const { t } = useI18n()
  const { currentSubjectId, subjects, initialized, setSubject } = useSubjectContext()

  const active = ref(true)
  onActivated(() => { active.value = true })
  onDeactivated(() => { active.value = false })

  const writeBankQuery = (id: number | null) => {
    if (!active.value) return
    const next = id !== null ? String(id) : undefined
    const cur = typeof route.query.bank === 'string' ? route.query.bank : undefined
    if (cur === next) return
    router.replace({ query: { ...route.query, bank: next } })
  }

  const syncFromUrl = async () => {
    if (!active.value || !initialized.value) return
    const raw = route.query.bank
    if (raw === undefined || raw === null || raw === '') {
      // 未传参数时向后兼容，静默补齐当前题库 ID 以便分享。
      writeBankQuery(currentSubjectId.value)
      return
    }
    const parsed = Number(Array.isArray(raw) ? raw[0] : raw)
    const target = Number.isInteger(parsed) ? subjects.value.find((s) => s.id === parsed) : undefined
    if (!target) {
      toast.warning(t('subjectSelector.deepLinkForbidden'))
      writeBankQuery(currentSubjectId.value)
      return
    }
    if (target.id !== currentSubjectId.value) {
      try {
        await setSubject(target.id)
        toast.info(t('subjectSelector.deepLinkSwitched', { name: target.name }))
      } catch {
        toast.error(t('subjectSelector.switchFailed'))
      }
    }
  }

  watch([() => route.query.bank, initialized, active], () => {
    void syncFromUrl()
  }, { immediate: true })

  watch(currentSubjectId, (id) => {
    if (!active.value || !initialized.value) return
    writeBankQuery(id)
  })
}
