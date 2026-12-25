import { onBeforeUnmount, ref } from 'vue'
import type { ImportTaskItem } from '@/composables/useImportQueue'
import { extractedItemToDraft, type ExtractedQuestionItem, type ImportDraft } from '@/lib/questionModel'

const POLL_MS = 2000

/**
 * 把一张图片识别成题目草稿。走现有的后台导入队列,识别完取回结果并删除导入记录,
 * 不会留在“导入队列”里等待核对。
 */
export function useQuestionRecognition() {
  const { $api } = useNuxtApp()
  /** 正在进行的识别;失败或暂停时保留,供界面说明原因。 */
  const task = ref<ImportTaskItem | null>(null)
  const busy = ref(false)
  const startedAt = ref(0)
  // 每次开始或取消都换一个编号,旧的轮询据此停下
  let run = 0

  async function discard() {
    const id = task.value?.id
    task.value = null
    if (id != null) await $api(`/imports/${id}`, { method: 'DELETE' }).catch(() => undefined)
  }

  /** 返回识别出的题目;被取消、失败或暂停时返回 null,原因见 task。请求出错时抛出。 */
  async function recognize(image: Blob, options: { subjectId: number; solve: boolean }): Promise<ImportDraft[] | null> {
    await cancel()
    const current = ++run
    busy.value = true
    startedAt.value = Date.now()
    try {
      const form = new FormData()
      form.append('files', image, 'question.jpg')
      const created = await $api<{ items: ImportTaskItem[] }>('/imports', {
        method: 'POST',
        body: form,
        query: { subject_id: options.subjectId, mode: options.solve ? 'solve' : 'extract', method: 'ai' },
      })
      let latest: ImportTaskItem = created.items[0]!
      task.value = latest
      while (latest.status === 'pending' || latest.status === 'processing') {
        await new Promise((resolve) => setTimeout(resolve, POLL_MS))
        if (current !== run) return null
        latest = await $api<ImportTaskItem>(`/imports/${latest.id}`)
        if (current !== run) return null
        task.value = latest
      }
      if (latest.status !== 'review_ready') return null
      const result = await $api<{ questions?: ExtractedQuestionItem[] }>(`/imports/${latest.id}/result`)
      if (current !== run) return null
      await discard()
      return (result.questions ?? []).map((item) => extractedItemToDraft(item, { subjectId: options.subjectId }))
    } finally {
      if (current === run) busy.value = false
    }
  }

  async function cancel() {
    run += 1
    busy.value = false
    await discard()
  }

  onBeforeUnmount(() => void cancel())
  return { task, busy, startedAt, recognize, cancel }
}
