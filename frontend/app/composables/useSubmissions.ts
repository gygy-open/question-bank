import type { CaptureTicket, SubmissionDetail, SubmissionOverview, SubmissionPage } from '@/types/submission'
import {
  attemptPagesPath,
  captureTicketsPath,
  photoForm,
  submissionPagePath,
  submissionPath,
  submissionsPath,
} from '@/lib/submissions'

/** 老师端答卷数据层:收卷凭证、收卷进度与答卷页。 */
export function useSubmissions() {
  const { $api } = useNuxtApp()

  return {
    createTicket: (sessionId: number) =>
      $api<CaptureTicket>(captureTicketsPath(sessionId), { method: 'POST' }),
    revokeTickets: (sessionId: number) =>
      $api<void>(captureTicketsPath(sessionId), { method: 'DELETE' }),
    getOverview: (sessionId: number) => $api<SubmissionOverview>(submissionsPath(sessionId)),
    clearAll: (sessionId: number) =>
      $api<{ deleted: number }>(submissionsPath(sessionId), { method: 'DELETE' }),
    getSubmission: (attemptId: number) => $api<SubmissionDetail>(submissionPath(attemptId)),
    uploadPage: (attemptId: number, photo: Blob, uploadId: string) =>
      $api<SubmissionPage>(attemptPagesPath(attemptId), { method: 'POST', body: photoForm(photo, uploadId) }),
    updatePage: (pageId: number, body: { attempt_id?: number; position?: number }) =>
      $api<SubmissionPage>(submissionPagePath(pageId), { method: 'PATCH', body }),
    deletePage: (pageId: number) => $api<void>(submissionPagePath(pageId), { method: 'DELETE' }),
  }
}
