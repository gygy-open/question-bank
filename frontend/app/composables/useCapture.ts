import type { CaptureView, SubmissionPage } from '@/types/submission'
import { photoForm } from '@/lib/submissions'
import { currentLocale } from '@/lib/locale'

/**
 * 手机收卷页的 API 客户端,只带收卷凭证。
 * 不用 $api:它遇到 401 会清除登录状态并跳转登录页,而收卷页本来就没有登录。
 */
export function useCapture(token: () => string) {
  const request = $fetch.create({
    baseURL: '/api/v1/capture',
    onRequest({ options }) {
      const headers = new Headers(options.headers)
      headers.set('X-Capture-Ticket', token())
      headers.set('Accept-Language', currentLocale.value)
      options.headers = headers
    },
  })

  return {
    getView: () => request<CaptureView>('/session'),
    // 照片上传自行控制重试,关闭 ofetch 的默认行为以便界面准确显示失败。
    uploadPage: (attemptId: number, photo: Blob, uploadId: string) =>
      request<SubmissionPage>(`/attempts/${attemptId}/pages`, {
        method: 'POST',
        body: photoForm(photo, uploadId),
        retry: 0,
        timeout: 60_000,
      }),
    deletePage: (pageId: number) => request<void>(`/pages/${pageId}`, { method: 'DELETE' }),
    createBatch: (expectedPages: number) =>
      request<{ id: number }>('/batches', { method: 'POST', body: { expected_pages: expectedPages }, retry: 0 }),
    // 带 client_upload_id,重试不会产生重复页
    uploadBatchPage: (batchId: number, photo: Blob, uploadId: string, sourceSeq: number) => {
      const form = photoForm(photo, uploadId)
      form.append('source_seq', String(sourceSeq))
      return request(`/batches/${batchId}/pages`, { method: 'POST', body: form, retry: 2, timeout: 60_000 })
    },
    submit: (attemptId: number) =>
      request<{ attempt_id: number; submitted_at: string }>(`/attempts/${attemptId}/submit`, { method: 'POST' }),
  }
}
