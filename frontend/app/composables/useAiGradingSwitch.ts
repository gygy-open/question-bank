import { ref } from 'vue'
import { toast } from 'vue-sonner'
import { formatDestination } from '@/lib/aiDestinations'
import { getApiErrorDetail } from '@/lib/apiErrors'
import { translate } from '@/lib/locale'

/**
 * 一份作业 / 考试的“AI 阅卷”开关。
 * 开启前说明照片会发给哪个 AI 服务;开启后立即识别已收的答卷,之后收卷自动识别。
 */
export function useAiGradingSwitch(sessionId: () => number) {
  const api = useAssessments()
  const submissions = useSubmissions()
  const { effective, refresh } = useAiDestinations()
  const switching = ref(false)

  async function enable(): Promise<boolean> {
    await refresh()
    const vision = effective.value?.vision
    const ok = await confirmAction({
      title: translate('aiGrading.enable.title'),
      description: vision
        ? translate('aiGrading.enable.hint', { destination: formatDestination(vision) })
        : translate('aiGrading.enable.noModelHint'),
      confirmLabel: translate('aiGrading.enable.confirm'),
    })
    if (!ok) return false
    switching.value = true
    try {
      await api.updateSessionSettings(sessionId(), { ai_grading: true })
    } catch (error) {
      toast.error(getApiErrorDetail(error, translate('aiGrading.toast.switchFailed')))
      return false
    } finally {
      switching.value = false
    }
    try {
      await submissions.recognizeAll(sessionId())
    } catch (error) {
      // 开关已打开:没配置模型等问题在这里提示,配置好后可再点识别
      toast.warning(getApiErrorDetail(error, translate('aiGrading.toast.recognizeFailed')))
    }
    return true
  }

  async function disable(): Promise<boolean> {
    switching.value = true
    try {
      await api.updateSessionSettings(sessionId(), { ai_grading: false })
      return true
    } catch (error) {
      toast.error(getApiErrorDetail(error, translate('aiGrading.toast.switchFailed')))
      return false
    } finally {
      switching.value = false
    }
  }

  return { enable, disable, switching }
}
