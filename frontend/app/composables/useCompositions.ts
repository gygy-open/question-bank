import type {
  Composition,
  CompositionCreatePayload,
  CompositionEventPage,
  CompositionExportPayload,
  CompositionNodesReplaceRequest,
  CompositionNodesReplaceResponse,
  CompositionDetail,
  CompositionDuplicatePayload,
  CompositionFolder,
  CompositionGrant,
  CompositionGrantUpsertPayload,
  CompositionMetaUpdatePayload,
  CompositionMoveToSharedPayload,
  CompositionOwnerFilter,
  CompositionPrivateItems,
  CompositionQuestionNodesSyncRequest,
  CompositionQuestionNodesSyncResponse,
  CompositionQuestionGroupNodesSyncRequest,
  CompositionQuestionGroupNodesSyncResponse,
  CompositionQuestionNodeEditRequest,
  CompositionQuestionUpdatesAcknowledgeRequest,
  CompositionScope,
  CompositionTransferPayload,
  CompositionVersionCreatePayload,
  CompositionVersionDetail,
  CompositionVersionSummary,
  FolderCreatePayload,
  FolderUpdatePayload,
  QuestionRevisionStatus,
  QuestionGroupRevisionStatus,
} from '@/types/composition'
import {
  compositionDuplicatePath,
  compositionEventsPath,
  compositionGrantItemPath,
  compositionGrantsPath,
  compositionNodesPath,
  compositionItemPath,
  compositionListQuery,
  compositionMoveToSharedPath,
  compositionQuestionNodesSyncPath,
  compositionQuestionNodeEditPath,
  compositionQuestionNodesAcknowledgePath,
  compositionQuestionGroupNodesSyncPath,
  compositionQuestionGroupRevisionsPath,
  compositionQuestionRevisionsPath,
  compositionRestorePath,
  compositionTransferPath,
  compositionVersionExportPath,
  compositionVersionItemPath,
  compositionVersionsPath,
  folderItemPath,
  scopedBasePath,
} from '@/lib/compositions'

/**
 * 409 冲突的可识别错误：
 * - kind='revision'：乐观锁失败（组稿被他人改动），code 为 composition.revision_mismatch
 * - kind='folder-not-empty'：删除非空目录
 * - kind='other'：其它 409
 */
export class CompositionConflictError extends Error {
  readonly status = 409
  readonly kind: 'revision' | 'folder-not-empty' | 'other'
  readonly detail: string

  constructor(detail: string, code?: string) {
    super(detail || 'conflict')
    this.name = 'CompositionConflictError'
    this.detail = detail
    // 优先按错误码判断；detail 可能已被本地化，文本匹配只作为没有 code 时的回退。
    if (code === 'composition.revision_mismatch' || (!code && /revision/i.test(detail))) this.kind = 'revision'
    else if (code === 'composition.folder_not_empty' || (!code && /not empty/i.test(detail))) this.kind = 'folder-not-empty'
    else this.kind = 'other'
  }
}

function extractStatus(err: unknown): number | undefined {
  const e = err as { status?: number; statusCode?: number; response?: { status?: number } }
  return e?.status ?? e?.statusCode ?? e?.response?.status
}

function extractDetail(err: unknown): string {
  const e = err as {
    data?: { detail?: string }
    response?: { _data?: { detail?: string } }
  }
  return e?.data?.detail ?? e?.response?._data?.detail ?? ''
}

function extractCode(err: unknown): string | undefined {
  const e = err as {
    data?: { code?: string }
    response?: { _data?: { code?: string } }
  }
  return e?.data?.code ?? e?.response?._data?.code
}

function mapConflict(err: unknown): never {
  if (extractStatus(err) === 409) {
    throw new CompositionConflictError(extractDetail(err), extractCode(err))
  }
  throw err
}

/** 复制/移动被私有题目或材料阻止时返回其清单；其它错误返回 null。 */
export function extractPrivateItems(err: unknown): CompositionPrivateItems | null {
  if (extractCode(err) !== 'composition.private_items_in_target') return null
  const e = err as {
    data?: { params?: CompositionPrivateItems }
    response?: { _data?: { params?: CompositionPrivateItems } }
  }
  const params = e?.data?.params ?? e?.response?._data?.params
  if (!params) return null
  return {
    count: params.count ?? 0,
    questions: params.questions ?? [],
    stimuli: params.stimuli ?? [],
  }
}

/**
 * 组稿工作台数据层：封装 folder / composition 的 CRUD 与软删除/恢复。
 * scope 决定共享/个人；subject_id 来自全局学科上下文，由调用方传入当前学科。
 * personal owner_id 永远由后端依据鉴权注入，前端不构造、不传递。
 */
export function useCompositions() {
  const { $api } = useNuxtApp()

  // ---------------------------------------------------------------- Folders //
  const listFolders = (subjectId: number, scope: CompositionScope) =>
    $api<CompositionFolder[]>(scopedBasePath(subjectId, 'folders'), {
      query: { scope },
    })

  const createFolder = (
    subjectId: number,
    scope: CompositionScope,
    payload: FolderCreatePayload,
  ) =>
    $api<CompositionFolder>(scopedBasePath(subjectId, 'folders'), {
      method: 'POST',
      query: { scope },
      body: payload,
    }).catch(mapConflict)

  const updateFolder = (
    subjectId: number,
    scope: CompositionScope,
    folderId: number,
    payload: FolderUpdatePayload,
  ) =>
    $api<CompositionFolder>(folderItemPath(subjectId, folderId), {
      method: 'PATCH',
      query: { scope },
      body: payload,
    }).catch(mapConflict)

  const deleteFolder = (
    subjectId: number,
    scope: CompositionScope,
    folderId: number,
  ) =>
    $api(folderItemPath(subjectId, folderId), {
      method: 'DELETE',
      query: { scope },
    }).catch(mapConflict)

  // ----------------------------------------------------------- Compositions //
  const listCompositions = (
    subjectId: number,
    scope: CompositionScope,
    opts: {
      folderId?: number | null
      rootOnly?: boolean
      onlyDeleted?: boolean
      includeDeleted?: boolean
      keyword?: string
    } = {},
  ) =>
    $api<Composition[]>(scopedBasePath(subjectId, 'compositions'), {
      query: compositionListQuery({ scope, ...opts }),
    })

  const getComposition = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    opts: { includeDeleted?: boolean } = {},
  ) =>
    $api<CompositionDetail>(compositionItemPath(subjectId, compositionId), {
      query: opts.includeDeleted ? { scope, include_deleted: true } : { scope },
    })

  const createComposition = (
    subjectId: number,
    scope: CompositionScope,
    payload: CompositionCreatePayload,
  ) =>
    $api<Composition>(scopedBasePath(subjectId, 'compositions'), {
      method: 'POST',
      query: { scope },
      body: payload,
    }).catch(mapConflict)

  const updateComposition = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    payload: CompositionMetaUpdatePayload,
  ) =>
    $api<Composition>(compositionItemPath(subjectId, compositionId), {
      method: 'PATCH',
      query: { scope },
      body: payload,
    }).catch(mapConflict)

  const deleteComposition = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    expectedRevision: number,
  ) =>
    $api(compositionItemPath(subjectId, compositionId), {
      method: 'DELETE',
      query: { scope, expected_revision: expectedRevision },
    }).catch(mapConflict)

  const restoreComposition = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    expectedRevision: number,
  ) =>
    $api<Composition>(compositionRestorePath(subjectId, compositionId), {
      method: 'POST',
      query: { scope, expected_revision: expectedRevision },
    }).catch(mapConflict)

  // 创建副本：整份克隆为新稿件（新 id/revision，不影响源稿件），可指定目标空间/目录/名称。
  const duplicateComposition = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    payload?: CompositionDuplicatePayload,
  ) =>
    $api<Composition>(compositionDuplicatePath(subjectId, compositionId), {
      method: 'POST',
      query: { scope },
      body: payload,
    }).catch(mapConflict)

  // 个人稿原地移入共享空间（保留版本与时间线）。
  const moveToShared = (
    subjectId: number,
    compositionId: number,
    payload: CompositionMoveToSharedPayload,
  ) =>
    $api<Composition>(compositionMoveToSharedPath(subjectId, compositionId), {
      method: 'POST',
      query: { scope: 'personal' },
      body: payload,
    }).catch(mapConflict)

  // 画布：整棵 AST 节点整体替换。乐观锁经 expected_revision；409 复用冲突映射。
  const replaceNodes = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    payload: CompositionNodesReplaceRequest,
  ) =>
    $api<CompositionNodesReplaceResponse>(
      compositionNodesPath(subjectId, compositionId),
      {
        method: 'PUT',
        query: { scope },
        body: payload,
      },
    ).catch(mapConflict)

  // 题目版本状态：批量返回稿件内每 question_id 的当前 revision 与可用性（不含题目内容）。
  const getQuestionRevisions = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
  ) =>
    $api<QuestionRevisionStatus[]>(
      compositionQuestionRevisionsPath(subjectId, compositionId),
      { query: { scope } },
    )

  // 同步 question 节点：刷新冻结快照并立即落库。乐观锁经 expected_revision；409 复用冲突映射。
  const syncQuestionNodes = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    payload: CompositionQuestionNodesSyncRequest,
  ) =>
    $api<CompositionQuestionNodesSyncResponse>(
      compositionQuestionNodesSyncPath(subjectId, compositionId),
      {
        method: 'POST',
        query: { scope },
        body: payload,
      },
    ).catch(mapConflict)

  const getQuestionGroupRevisions = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
  ) =>
    $api<QuestionGroupRevisionStatus[]>(
      compositionQuestionGroupRevisionsPath(subjectId, compositionId),
      { query: { scope } },
    )

  const syncQuestionGroupNodes = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    payload: CompositionQuestionGroupNodesSyncRequest,
  ) =>
    $api<CompositionQuestionGroupNodesSyncResponse>(
      compositionQuestionGroupNodesSyncPath(subjectId, compositionId),
      { method: 'POST', query: { scope }, body: payload },
    ).catch(mapConflict)

  // 只改本稿：替换题目节点副本；忽略题库更新：推进确认版本。409 复用冲突映射。
  const editQuestionNode = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    payload: CompositionQuestionNodeEditRequest,
  ) =>
    $api<CompositionQuestionNodesSyncResponse>(
      compositionQuestionNodeEditPath(subjectId, compositionId),
      { method: 'POST', query: { scope }, body: payload },
    ).catch(mapConflict)

  const acknowledgeQuestionUpdates = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    payload: CompositionQuestionUpdatesAcknowledgeRequest,
  ) =>
    $api<CompositionQuestionNodesSyncResponse>(
      compositionQuestionNodesAcknowledgePath(subjectId, compositionId),
      { method: 'POST', query: { scope }, body: payload },
    ).catch(mapConflict)

  // ------------------------------------------------------------- Versions //
  // 定稿：冻结当前 revision 为不可变版本。不修改 composition.revision；409 复用冲突映射。
  const finalizeVersion = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    payload: CompositionVersionCreatePayload,
  ) =>
    $api<CompositionVersionDetail>(
      compositionVersionsPath(subjectId, compositionId),
      {
        method: 'POST',
        query: { scope },
        body: payload,
      },
    ).catch(mapConflict)

  // 版本列表：不含 snapshot，按 version_no 排列。
  const listVersions = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
  ) =>
    $api<CompositionVersionSummary[]>(
      compositionVersionsPath(subjectId, compositionId),
      { query: { scope } },
    )

  // 单版本只读 detail：含不可变 snapshot。
  const getVersion = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    versionNo: number,
  ) =>
    $api<CompositionVersionDetail>(
      compositionVersionItemPath(subjectId, compositionId, versionNo),
      { query: { scope } },
    )

  // 版本导出（DOCX/LaTeX）：返回二进制 Blob，调用方负责触发浏览器下载。
  const exportVersion = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    versionNo: number,
    payload: CompositionExportPayload,
  ) =>
    $api<Blob>(
      compositionVersionExportPath(subjectId, compositionId, versionNo),
      { method: 'POST', query: { scope }, body: payload, responseType: 'blob' },
    )

  // ---------------------------------------------------------------- Events //
  // 时间线：游标分页（beforeId + limit），按 id 倒序（最新在前）。
  const listEvents = (
    subjectId: number,
    scope: CompositionScope,
    compositionId: number,
    params?: { beforeId?: number; limit?: number },
  ) =>
    $api<CompositionEventPage>(
      compositionEventsPath(subjectId, compositionId),
      {
        query: {
          scope,
          before_id: params?.beforeId,
          limit: params?.limit,
        },
      },
    )

  // ------------------------------------------------ New Polymorphic APIs //
  const listFoldersByOwner = (owner: CompositionOwnerFilter) =>
    $api<CompositionFolder[]>('/folders', { query: { owner } })

  const createFolderForOwner = (payload: FolderCreatePayload) =>
    $api<CompositionFolder>('/folders', { method: 'POST', body: payload }).catch(mapConflict)

  const listCompositionsByOwner = (
    owner: CompositionOwnerFilter,
    params?: {
      folderId?: number | null
      rootOnly?: boolean
      onlyDeleted?: boolean
      defaultSubjectId?: number | null
      keyword?: string
    },
  ) =>
    $api<Composition[]>('/compositions', {
      query: compositionListQuery({
        owner,
        folderId: params?.folderId,
        rootOnly: params?.rootOnly,
        onlyDeleted: params?.onlyDeleted,
        defaultSubjectId: params?.defaultSubjectId,
        keyword: params?.keyword,
      }),
    })

  const createCompositionForOwner = (payload: CompositionCreatePayload) =>
    $api<Composition>('/compositions', { method: 'POST', body: payload }).catch(mapConflict)

  const getCompositionById = (compositionId: number) =>
    $api<CompositionDetail>(`/compositions/${compositionId}`)

  const transferComposition = (compositionId: number, payload: CompositionTransferPayload) =>
    $api<Composition>(compositionTransferPath(compositionId), {
      method: 'POST',
      body: payload,
    }).catch(mapConflict)

  const deleteVersion = (compositionId: number, versionNo: number) =>
    $api<void>(compositionVersionItemPath(null, compositionId, versionNo), {
      method: 'DELETE',
    }).catch(mapConflict)

  const listGrants = (compositionId: number) =>
    $api<CompositionGrant[]>(compositionGrantsPath(compositionId))

  const upsertGrant = (compositionId: number, payload: CompositionGrantUpsertPayload) =>
    $api<CompositionGrant>(compositionGrantsPath(compositionId), {
      method: 'PUT',
      body: payload,
    }).catch(mapConflict)

  const deleteGrant = (compositionId: number, grantId: number) =>
    $api<void>(compositionGrantItemPath(compositionId, grantId), {
      method: 'DELETE',
    }).catch(mapConflict)

  return {
    listFolders,
    listFoldersByOwner,
    createFolder,
    createFolderForOwner,
    updateFolder,
    deleteFolder,
    listCompositions,
    listCompositionsByOwner,
    createCompositionForOwner,
    getCompositionById,
    transferComposition,
    deleteVersion,
    listGrants,
    upsertGrant,
    deleteGrant,
    getComposition,
    createComposition,
    updateComposition,
    deleteComposition,
    restoreComposition,
    duplicateComposition,
    moveToShared,
    replaceNodes,
    getQuestionRevisions,
    syncQuestionNodes,
    getQuestionGroupRevisions,
    syncQuestionGroupNodes,
    editQuestionNode,
    acknowledgeQuestionUpdates,
    finalizeVersion,
    listVersions,
    getVersion,
    exportVersion,
    listEvents,
  }
}
