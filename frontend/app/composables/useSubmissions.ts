import type { AnswerContent, AnswerSetResult, CaptureTicket, SubmissionDetail, SubmissionOverview, SubmissionPage } from '@/types/submission'
import {
  attemptAnswerPath,
  attemptPagesPath,
  attemptRecognitionPath,
  captureTicketsPath,
  confirmSuggestionsPath,
  photoForm,
  sessionRecognitionPath,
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
    updatePage: (pageId: number, body: { attempt_id?: number; position?: number; rotation?: number }) =>
      $api<SubmissionPage>(submissionPagePath(pageId), { method: 'PATCH', body }),
    recognizeAll: (sessionId: number) =>
      $api<{ queued: number }>(sessionRecognitionPath(sessionId), { method: 'POST' }),
    /** 停止排队中的识别;正在识别的会完成,已有结果保留。 */
    stopRecognition: (sessionId: number) =>
      $api<{ stopped: number }>(sessionRecognitionPath(sessionId), { method: 'DELETE' }),
    recognizeAttempt: (attemptId: number) =>
      $api<{ queued: number }>(attemptRecognitionPath(attemptId), { method: 'POST' }),
    /** attemptId 为空表示全部已识别的答卷;throughId 之后才出现的建议不会被确认。 */
    confirmSuggestions: (sessionId: number, throughId: number, attemptId: number | null = null) =>
      $api<{ attempts: number; items: number }>(confirmSuggestionsPath(sessionId), {
        method: 'POST',
        body: { through_id: throughId, attempt_id: attemptId },
      }),
    deletePage: (pageId: number) => $api<void>(submissionPagePath(pageId), { method: 'DELETE' }),
    /**
     * 更正一道题的作答;answer 为 null 表示撤销更正、恢复识别结果。
     * 不传 score 时客观题按新作答自动改分;传了 score(包括 null)则按它写分,用于撤销。
     */
    setAnswer: (
      attemptId: number,
      itemId: number,
      body: { expected_revision: number; answer: AnswerContent | null; score?: number | null },
    ) => $api<AnswerSetResult>(attemptAnswerPath(attemptId, itemId), { method: 'PUT', body }),
  }
}
