import type { CompositionExportFormat } from '@/types'
import type { SessionComposition } from '@/types/assessment'

/** 从作业 / 考试下载原卷:始终是布置时引用的那一版定稿,稿件之后的修改不影响。 */
export function usePaperDownload() {
  const exportApi = useCompositionExport()

  // 组稿接口按稿件 id 寻址,subjectId 与 scope 只是旧签名的占位
  const downloadPaper = (paper: SessionComposition, format: CompositionExportFormat) =>
    exportApi.downloadVersion({
      subjectId: 0,
      scope: 'personal',
      compositionId: paper.id,
      versionNo: paper.version_no,
      title: paper.title,
      format,
    })

  const isDownloading = (paper: SessionComposition) =>
    exportApi.isExporting(paper.id, paper.version_no, 'docx') || exportApi.isExporting(paper.id, paper.version_no, 'latex')

  return { downloadPaper, isDownloading }
}
