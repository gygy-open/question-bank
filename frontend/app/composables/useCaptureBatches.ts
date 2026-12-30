import type { CaptureBatch, CaptureBatchDetail, CapturePage, NamingPreview, ShiftPreview } from '@/types/capture'
import { captureBatchPath, captureBatchesPath, toLayout } from '@/lib/captureStack'
import { submissionsPath } from '@/lib/submissions'

/** 老师端整叠收卷数据层。 */
export function useCaptureBatches() {
  const { $api } = useNuxtApp()

  return {
    list: (sessionId: number) => $api<CaptureBatch[]>(captureBatchesPath(sessionId)),
    get: (batchId: number) => $api<CaptureBatchDetail>(captureBatchPath(batchId)),
    createImages: (sessionId: number, expectedPages: number) =>
      $api<CaptureBatch>(captureBatchesPath(sessionId), { method: 'POST', body: { expected_pages: expectedPages } }),
    createPdf: (sessionId: number, file: File) => {
      const form = new FormData()
      form.append('file', file, file.name)
      return $api<CaptureBatch>(`${captureBatchesPath(sessionId)}/pdf`, { method: 'POST', body: form, retry: 0 })
    },
    uploadPage: (batchId: number, photo: Blob, uploadId: string, sourceSeq: number) => {
      const form = new FormData()
      form.append('client_upload_id', uploadId)
      form.append('source_seq', String(sourceSeq))
      form.append('file', photo, 'page.jpg')
      return $api<CapturePage>(`${captureBatchPath(batchId)}/pages`, { method: 'POST', body: form })
    },
    finish: (batchId: number) => $api<void>(`${captureBatchPath(batchId)}/finish`, { method: 'POST' }),
    saveLayout: (batchId: number, revision: number, pages: CapturePage[]) =>
      $api<{ revision: number }>(`${captureBatchPath(batchId)}/layout`, {
        method: 'PUT',
        body: { revision, pages: toLayout(pages) },
      }),
    merge: (
      batchId: number,
      body: { revision: number; other_batch_id: number | null; other_revision: number | null; back_reversed: boolean },
    ) => $api<{ revision: number }>(`${captureBatchPath(batchId)}/merge`, { method: 'POST', body }),
    confirm: (
      batchId: number,
      body: { revision: number; page_ids: number[]; modes: Record<number, 'append' | 'replace'>; existing: Record<number, number[]> },
    ) =>
      $api<{ confirmed: number; attempt_ids: number[]; completed: boolean }>(`${captureBatchPath(batchId)}/confirm`, {
        method: 'POST',
        body,
      }),
    complete: (batchId: number, revision: number) =>
      $api<void>(`${captureBatchPath(batchId)}/complete`, { method: 'POST', body: { revision } }),
    discard: (batchId: number) => $api<void>(captureBatchPath(batchId), { method: 'DELETE' }),
    namingPreview: (batchId: number) => $api<NamingPreview>(`${captureBatchPath(batchId)}/naming`),
    startNaming: (batchId: number) => $api<void>(`${captureBatchPath(batchId)}/naming`, { method: 'POST' }),
    stopNaming: (batchId: number) => $api<void>(`${captureBatchPath(batchId)}/naming`, { method: 'DELETE' }),
    reassignSheet: (
      sessionId: number,
      body: { from_attempt_id: number; to_attempt_id: number; mode: 'move' | 'swap' | 'append'; expected_from: number[]; expected_to: number[] },
    ) => $api<void>(`${submissionsPath(sessionId)}/reassign`, { method: 'POST', body }),
    shift: (sessionId: number, body: { attempt_id: number; direction: 'forward' | 'backward'; token?: string }) =>
      $api<ShiftPreview>(`${submissionsPath(sessionId)}/shift`, { method: 'POST', body }),
  }
}
