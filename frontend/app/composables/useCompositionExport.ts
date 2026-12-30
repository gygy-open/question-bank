// 组稿版本导出下载的共享逻辑：编辑页头部快捷下载、版本历史列表行内下载、
// 版本只读预览页下载按钮共用同一份触发/报错提示/记忆格式逻辑，避免各处各写一遍。
import { ref } from 'vue'
import { toast } from 'vue-sonner'
import { useCompositions } from '@/composables/useCompositions'
import { getApiErrorCodeMessage } from '@/lib/apiErrors'
import { translate } from '@/lib/locale'
import type { CompositionExportFormat, CompositionScope } from '@/types'

const LAST_FORMAT_STORAGE_KEY = 'qb:composition:last-export-format'
const STUDENT_FIELDS_STORAGE_KEY = 'qb:composition:export-student-fields'

/** 导出的卷头是否带姓名、学号栏;各处下载入口共用,记在本机。 */
export const includeStudentFields = ref(
  typeof window !== 'undefined' && window.localStorage.getItem(STUDENT_FIELDS_STORAGE_KEY) === '1',
)

export function setIncludeStudentFields(value: boolean): void {
  includeStudentFields.value = value
  if (typeof window !== 'undefined') window.localStorage.setItem(STUDENT_FIELDS_STORAGE_KEY, value ? '1' : '0')
}

function sanitizeFilename(name: string): string {
  return name.replace(/[\\/:*?"<>|]/g, '_')
}

function readLastFormat(): CompositionExportFormat {
  if (typeof window === 'undefined') return 'docx'
  return window.localStorage.getItem(LAST_FORMAT_STORAGE_KEY) === 'latex' ? 'latex' : 'docx'
}

function rememberFormat(format: CompositionExportFormat): void {
  if (typeof window !== 'undefined') window.localStorage.setItem(LAST_FORMAT_STORAGE_KEY, format)
}

/** 下载接口按 blob 请求,出错时响应体也是 Blob:先还原成 JSON,才能显示失败原因。 */
async function readErrorBody(data: unknown): Promise<Record<string, unknown> | undefined> {
  if (!(data instanceof Blob)) return data as Record<string, unknown> | undefined
  try {
    const body = JSON.parse(await data.text()) as Record<string, unknown>
    // 装配失败时原因嵌套在 detail 对象里
    const flat = body.detail && typeof body.detail === 'object' && !Array.isArray(body.detail)
      ? body.detail as Record<string, unknown>
      : body
    const localized = getApiErrorCodeMessage({ data: body })
    return localized ? { ...flat, detail: localized } : flat
  } catch {
    return undefined
  }
}

async function parseExportError(err: unknown): Promise<{ status?: number; detail?: string; nodeId?: string }> {
  const e = err as { response?: { status?: number; _data?: unknown } }
  const data = await readErrorBody(e?.response?._data) as { detail?: unknown; node_id?: string } | undefined
  return {
    status: e?.response?.status,
    detail: typeof data?.detail === 'string' ? data.detail : undefined,
    nodeId: data?.node_id,
  }
}

export function useCompositionExport() {
  const api = useCompositions()
  const exportingKey = ref<string | null>(null)

  function isExporting(compositionId: number, versionNo: number, format: CompositionExportFormat): boolean {
    return exportingKey.value === `${compositionId}:${versionNo}:${format}`
  }

  async function downloadVersion(params: {
    subjectId: number
    scope: CompositionScope
    compositionId: number
    versionNo: number
    title: string
    format: CompositionExportFormat
    onNotFound?: () => void
  }): Promise<boolean> {
    const { subjectId, scope, compositionId, versionNo, title, format, onNotFound } = params
    const key = `${compositionId}:${versionNo}:${format}`
    exportingKey.value = key
    try {
      const blob = await api.exportVersion(subjectId, scope, compositionId, versionNo, {
        format,
        ...(includeStudentFields.value ? { student_fields: true } : {}),
      })
      const url = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      const suffix = format === 'latex' ? '-latex.zip' : '.docx'
      link.setAttribute('download', sanitizeFilename(`${title}-v${versionNo}${suffix}`))
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
      rememberFormat(format)
      toast.success(translate('compositionVersions.export.success'))
      return true
    } catch (err) {
      const { status, detail, nodeId } = await parseExportError(err)
      if (status === 422) {
        const reason = detail ?? translate('compositionVersions.export.unknownNode')
        toast.error(nodeId
          ? translate('compositionVersions.export.failedWithNode', { reason, nodeId })
          : translate('compositionVersions.export.failedWithReason', { reason }))
      } else if (status === 404) {
        toast.error(translate('compositionVersions.toast.notFound'))
        onNotFound?.()
      } else {
        toast.error(translate('compositionVersions.export.failed'))
      }
      return false
    } finally {
      if (exportingKey.value === key) exportingKey.value = null
    }
  }

  return { downloadVersion, isExporting, lastFormat: readLastFormat }
}
