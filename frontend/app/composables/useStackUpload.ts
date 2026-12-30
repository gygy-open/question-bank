import { isPdf, naturalCompare } from '@/lib/captureStack'
import { generateNodeId } from '@/lib/compositionDocument'
import { preparePhoto } from '@/lib/submissions'

/** 入口处选好、等核对页接手上传的文件。File 对象不能放进路由或 useState。 */
let pending: File[] = []

export function setPendingStackFiles(files: File[]) {
  pending = files
}

export function takePendingStackFiles(): File[] {
  const files = pending
  pending = []
  return files
}

export interface UploadProgress {
  done: number
  total: number
}

/**
 * 按给定顺序逐张压缩、上传照片到一个新建的批次。失败时保留进度,调用返回的 resume 从断点续传。
 */
export function createPhotoUpload(
  files: Blob[],
  client: {
    create: (expected: number) => Promise<{ id: number }>
    upload: (batchId: number, photo: Blob, uploadId: string, seq: number) => Promise<unknown>
  },
  onProgress: (progress: UploadProgress) => void,
) {
  const ids = files.map(() => generateNodeId())
  let batchId: number | null = null
  let next = 0
  return async function run(): Promise<number> {
    if (batchId == null) batchId = (await client.create(files.length)).id
    onProgress({ done: next, total: files.length })
    for (; next < files.length; next++) {
      await client.upload(batchId, await preparePhoto(files[next]!), ids[next]!, next)
      onProgress({ done: next + 1, total: files.length })
    }
    return batchId
  }
}

/** 电脑上传的文件分组:每个 PDF 单独一叠,图片按文件名合成一叠。 */
export function groupStackFiles(files: File[]): { pdfs: File[]; images: File[] } {
  return {
    pdfs: files.filter(isPdf),
    images: files.filter((f) => !isPdf(f)).sort((a, b) => naturalCompare(a.name, b.name)),
  }
}
