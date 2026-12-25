import type { HomeworkAttachment } from '@/types/homework'
import { attachmentsPath, itemQuestionPath } from '@/lib/homework'

/** 平时作业数据层:题目原件与题库关联。 */
export function useHomework() {
  const { $api } = useNuxtApp()

  return {
    listAttachments: (sessionId: number) => $api<HomeworkAttachment[]>(attachmentsPath(sessionId)),
    /** 上传一张照片或一份 PDF;PDF 会拆成多页返回。 */
    addAttachment: (sessionId: number, file: Blob, filename: string) => {
      const body = new FormData()
      body.append('file', file, filename)
      return $api<HomeworkAttachment[]>(attachmentsPath(sessionId), { method: 'POST', body })
    },
    deleteAttachment: (sessionId: number, attachmentId: number) =>
      $api<void>(`${attachmentsPath(sessionId)}/${attachmentId}`, { method: 'DELETE' }),
    /** 关联题库题目(null 为取消);返回因此进入错题本的学生数。 */
    linkQuestion: (sessionId: number, itemId: number, questionId: number | null, recordMistakes = true) =>
      $api<{ mistake_student_count: number }>(itemQuestionPath(sessionId, itemId), {
        method: 'PUT',
        body: { question_id: questionId, record_mistakes: recordMistakes },
      }),
  }
}
