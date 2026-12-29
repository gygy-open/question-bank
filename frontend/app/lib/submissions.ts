/** 答卷采集的纯逻辑:路径、收卷状态、二维码地址与照片预处理(docs/specs/assessment-grading.md)。 */

import type { SessionAiProgress } from '@/types/assessment'
import type { AnswerContent, Recognition, StudentAnswer, SubmissionParticipant } from '@/types/submission'

// region 路径

export const captureTicketsPath = (sessionId: number) => `/assessment-sessions/${sessionId}/capture-tickets`
export const submissionsPath = (sessionId: number) => `/assessment-sessions/${sessionId}/submissions`
export const submissionPath = (attemptId: number) => `/assessment-attempts/${attemptId}/submission`
export const attemptPagesPath = (attemptId: number) => `/assessment-attempts/${attemptId}/pages`
export const submissionPagePath = (pageId: number) => `/submission-pages/${pageId}`
export const sessionRecognitionPath = (sessionId: number) => `/assessment-sessions/${sessionId}/recognition`
export const attemptRecognitionPath = (attemptId: number) => `/assessment-attempts/${attemptId}/recognition`
export const confirmSuggestionsPath = (sessionId: number) => `/assessment-sessions/${sessionId}/suggestions/confirm`
export const attemptAnswerPath = (attemptId: number, itemId: number) => `/assessment-attempts/${attemptId}/answers/${itemId}`
/** 供 <img> 直接使用的完整地址(凭 cookie 鉴权,不经 $api)。 */
export const submissionPageContentUrl = (pageId: number) => `/api/v1${submissionPagePath(pageId)}/content`

// endregion

// region 收卷状态

export type CollectState = 'none' | 'partial' | 'done'

/** 没有照片 = 未拍;有照片但没点完成 = 未完成;已点完成 = 已拍。 */
export function collectState(p: { page_count: number; submitted_at: string | null }): CollectState {
  if (p.page_count === 0) return 'none'
  return p.submitted_at ? 'done' : 'partial'
}

/** “下一位”:从当前学生往后找第一个还没拍完且到场的,到末尾后从头找;没有则返回 null。 */
export function nextUncollected<
  T extends { attempt_id: number; page_count: number; submitted_at: string | null; attendance_status: string },
>(participants: T[], currentAttemptId: number): T | null {
  const index = participants.findIndex((p) => p.attempt_id === currentAttemptId)
  const ordered = [...participants.slice(index + 1), ...participants.slice(0, Math.max(index, 0))]
  return ordered.find((p) => p.attendance_status === 'present' && collectState(p) !== 'done') ?? null
}

// endregion

// region 二维码地址

/** 是否为手机收卷页。nginx 等静态服务会把 /capture 重定向为 /capture/,两种写法都要识别。 */
export function isCapturePath(path: string): boolean {
  return path.replace(/\/+$/, '') === '/capture'
}

/** 只有本机能访问的地址;手机扫到这类地址打不开。 */
export function isLoopbackHost(hostname: string): boolean {
  const host = hostname.replace(/^\[|\]$/g, '').toLowerCase()
  return host === 'localhost' || host.endsWith('.localhost') || host === '::1' || /^127\./.test(host)
}

/**
 * 手机可访问的收卷页地址;无法确定时返回 null(需先开启局域网共享)。
 * 凭证放在 URL 片段里,不会随请求发送到服务器,也就不会进入访问日志。
 */
export function captureUrl(
  token: string,
  location: { origin: string; hostname: string },
  lanUrl: string | null,
): string | null {
  const base = isLoopbackHost(location.hostname) ? lanUrl : location.origin
  if (!base) return null
  return `${base.replace(/\/+$/, '')}/capture#${token}`
}

// endregion

// region 照片预处理

/** 长边上限:A4 手写内容在此尺寸下仍清晰,单张通常在 1 MB 以内。 */
const MAX_EDGE = 2400
const JPEG_QUALITY = 0.85

export class PhotoDecodeError extends Error {
  constructor() {
    super('photo cannot be decoded')
    this.name = 'PhotoDecodeError'
  }
}

/** 等比缩小到长边不超过上限;小图不放大。 */
export function fitWithin(width: number, height: number, maxEdge = MAX_EDGE): { width: number; height: number } {
  const scale = Math.min(1, maxEdge / Math.max(width, height))
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) }
}

/**
 * 纠正方向、缩小并转为 JPEG。重新编码会丢弃 EXIF,位置等信息不会上传。
 * 浏览器解不开的格式(如部分 HEIC)抛 PhotoDecodeError。
 */
export async function preparePhoto(file: Blob): Promise<Blob> {
  const url = URL.createObjectURL(file)
  try {
    // 用 <img> 而非 createImageBitmap:前者在各浏览器上都会按 EXIF 自动转正。
    const image = new Image()
    image.src = url
    try {
      await image.decode()
    } catch {
      throw new PhotoDecodeError()
    }
    const size = fitWithin(image.naturalWidth, image.naturalHeight)
    const canvas = document.createElement('canvas')
    canvas.width = size.width
    canvas.height = size.height
    const context = canvas.getContext('2d')
    if (!context) throw new PhotoDecodeError()
    // JPEG 没有透明通道,先铺白底,避免透明 PNG 变黑。
    context.fillStyle = '#fff'
    context.fillRect(0, 0, size.width, size.height)
    context.drawImage(image, 0, 0, size.width, size.height)
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', JPEG_QUALITY))
    if (!blob) throw new PhotoDecodeError()
    return blob
  } finally {
    URL.revokeObjectURL(url)
  }
}

export function photoForm(photo: Blob, uploadId: string): FormData {
  const form = new FormData()
  form.append('client_upload_id', uploadId)
  form.append('file', photo, 'page.jpg')
  return form
}

// endregion

// region AI 阅卷汇总

export interface AiGradingSummary {
  /** 到场但还没收完答卷的学生数。 */
  uncollected: number
  /** 排队中、还没开始识别的答卷数。 */
  queued: number
  /** 正在识别的答卷数。 */
  processing: number
  paused: number
  /** 已收但还没有有效识别结果的答卷数(含失败)。 */
  waiting: number
  failed: number
  pausedReason: Recognition['paused_reason']
  confirmableItems: number
  confirmableStudents: number
  reviewItems: number
}

export function summarizeAiGrading(participants: SubmissionParticipant[]): AiGradingSummary {
  const summary: AiGradingSummary = {
    uncollected: 0, queued: 0, processing: 0, paused: 0, waiting: 0, failed: 0, pausedReason: null, confirmableItems: 0, confirmableStudents: 0, reviewItems: 0,
  }
  for (const p of participants) {
    // 缺考 / 请假的学生不需要打分,也不会被确认
    if (p.attendance_status !== 'present') continue
    if (collectState(p) !== 'done') summary.uncollected += 1
    const status = p.recognition?.status
    if (status === 'pending') summary.queued += 1
    else if (status === 'processing') summary.processing += 1
    else if (status === 'paused') {
      summary.paused += 1
      summary.pausedReason = p.recognition!.paused_reason ?? 'unavailable'
    }
    else if (collectState(p) === 'done' && status !== 'completed') summary.waiting += 1
    if (status === 'failed') summary.failed += 1
    summary.confirmableItems += p.confirmable_count
    summary.confirmableStudents += p.confirmable_count > 0 ? 1 : 0
    summary.reviewItems += p.review_count
  }
  return summary
}

export interface AiProgressLabel {
  key: 'paused' | 'recognizing' | 'review' | 'confirm' | 'failed'
  count: number
}

/** 作业列表里只显示最需要老师知道的一项:先是卡住的,再是进行中的,最后是等老师处理的。 */
export function aiProgressLabel(progress: SessionAiProgress | null): AiProgressLabel | null {
  if (!progress) return null
  if (progress.paused) return { key: 'paused', count: progress.paused }
  const recognizing = progress.queued + progress.processing
  if (recognizing) return { key: 'recognizing', count: recognizing }
  if (progress.review_count) return { key: 'review', count: progress.review_count }
  if (progress.confirmable_count) return { key: 'confirm', count: progress.confirmable_count }
  return progress.failed ? { key: 'failed', count: progress.failed } : null
}

/** 从当前学生往后找下一个有题目需要单独处理的;只剩当前学生时返回他自己。 */
export function nextNeedingReview(participants: SubmissionParticipant[], currentAttemptId: number | null): SubmissionParticipant | null {
  const index = participants.findIndex((p) => p.attempt_id === currentAttemptId)
  const ordered = [...participants.slice(index + 1), ...participants.slice(0, index + 1)]
  return ordered.find((p) => p.attendance_status === 'present' && p.review_count > 0) ?? null
}

// endregion

// region 给分校验

/** 空(清除)或 0 ~ 满分且最多两位小数。 */
export function isScoreInputValid(raw: string, maxScore: number): boolean {
  const value = raw.trim()
  if (value === '') return true
  return /^\d+(\.\d{1,2})?$/.test(value) && Number(value) <= maxScore
}

// endregion

// region 学生作答

/** 更正作答时的输入方式。 */
export type AnswerInputKind = 'single' | 'multiple' | 'truth' | 'parts' | 'text'

export function answerInputKind(itemType: string): AnswerInputKind {
  if (itemType === 'single_choice') return 'single'
  if (itemType === 'multiple_choice') return 'multiple'
  if (itemType === 'true_false') return 'truth'
  if (itemType === 'fill_in_the_blank' || itemType === 'option_matching') return 'parts'
  return 'text'
}

/** 显示用的作答文本;未作答返回 null,由调用方显示“未作答”。 */
export function formatAnswer(answer: AnswerContent): string | null {
  if (answer.state === 'blank') return null
  if (answer.choices.length) return answer.choices.join(' ')
  if (answer.parts.length > 1) return answer.parts.map((part, i) => `(${i + 1}) ${part.trim() || '—'}`).join('  ')
  if (answer.parts.length === 1) return answer.parts[0]!.trim() || '—'
  return answer.text.trim() || '—'
}

/**
 * AI 识别的作答按标准答案应得的分数与已给的分数不同时返回应得分:
 * 可能是识别错了,提示老师核对作答。老师更正过的作答不再提示。
 */
export function answerScoreMismatch(answer: StudentAnswer, saved: string): number | null {
  if (answer.source !== 'recognition' || answer.expected_score == null || saved.trim() === '') return null
  const expected = Number(answer.expected_score)
  return expected === Number(saved) ? null : expected
}

// endregion
