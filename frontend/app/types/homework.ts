/** 作业的一页题目原件(照片,或 PDF 的一页)。 */
export interface HomeworkAttachment {
  id: number
  position: number
  filename: string
  width: number | null
  height: number | null
  created_at: string
}
