import { ref } from 'vue'
import { toast } from 'vue-sonner'
import { getApiErrorDetail } from '@/lib/apiErrors'
import { translate } from '@/lib/locale'
import { PhotoDecodeError, preparePhoto } from '@/lib/submissions'
import type { HomeworkAttachment } from '@/types/homework'

export const ATTACHMENT_ACCEPT = 'image/*,application/pdf'

/** 一份作业的题目原件:列表、上传与删除。概览卡片与“存进题库”页共用。 */
export function useHomeworkAttachments(sessionId: () => number) {
  const api = useHomework()
  const attachments = ref<HomeworkAttachment[]>([])
  const loading = ref(true)
  const failed = ref(false)
  const uploading = ref(false)

  async function load() {
    failed.value = false
    try {
      attachments.value = await api.listAttachments(sessionId())
    } catch {
      failed.value = true
    } finally {
      loading.value = false
    }
  }

  /** 逐个上传;某个失败时提示并继续其余的。返回新增的页。 */
  async function upload(files: File[]): Promise<HomeworkAttachment[]> {
    const added: HomeworkAttachment[] = []
    uploading.value = true
    for (const file of files) {
      try {
        const isPdf = file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')
        // 照片先转正、缩小;PDF 由服务器拆页
        const rows = await api.addAttachment(sessionId(), isPdf ? file : await preparePhoto(file), file.name)
        attachments.value.push(...rows)
        added.push(...rows)
      } catch (error) {
        toast.error(
          error instanceof PhotoDecodeError
            ? translate('homework.originals.unsupported', { name: file.name })
            : getApiErrorDetail(error, translate('homework.originals.uploadFailed', { name: file.name })),
        )
      }
    }
    uploading.value = false
    return added
  }

  async function remove(attachment: HomeworkAttachment) {
    const ok = await confirmAction({
      title: translate('homework.originals.removeTitle'),
      description: translate('homework.originals.removeHint'),
      confirmLabel: translate('homework.originals.removeConfirm'),
      destructive: true,
    })
    if (!ok) return
    try {
      await api.deleteAttachment(sessionId(), attachment.id)
      attachments.value = attachments.value.filter((a) => a.id !== attachment.id)
    } catch (error) {
      toast.error(getApiErrorDetail(error, translate('homework.originals.removeFailed')))
    }
  }

  return { attachments, loading, failed, uploading, load, upload, remove }
}
