// 组稿工作台纯函数：URL/查询构建、目录树、面包屑、scope 校验。
// 这些函数不依赖 Nuxt 运行时，便于聚焦单测。

import type {
  CompositionFolder,
  CompositionFolderNode,
  CompositionRole,
  CompositionScope,
  OwnerType,
} from '@/types/composition'

export const COMPOSITION_SCOPES: readonly CompositionScope[] = ['shared', 'personal']

export function isCompositionScope(value: unknown): value is CompositionScope {
  return value === 'shared' || value === 'personal'
}

/** 把任意路由参数规整为合法 scope，非法值回退到 shared。 */
export function normalizeScope(value: unknown): CompositionScope {
  return isCompositionScope(value) ? value : 'shared'
}

/** 顶层 /folders 或 /compositions 基础路径。 */
export function scopedBasePath(
  _subjectId: number | null,
  resource: 'folders' | 'compositions',
): string {
  return `/${resource}`
}

export function folderItemPath(_subjectId: number | null, folderId: number): string {
  return `/folders/${folderId}`
}

export function compositionItemPath(_subjectId: number | null, compositionId: number): string {
  return `/compositions/${compositionId}`
}

export function compositionRestorePath(_subjectId: number | null, compositionId: number): string {
  return `/compositions/${compositionId}/restore`
}

export function compositionDuplicatePath(_subjectId: number | null, compositionId: number): string {
  return `/compositions/${compositionId}/duplicate`
}

export function compositionTransferPath(compositionId: number): string {
  return `/compositions/${compositionId}/transfer`
}

export function compositionGrantsPath(compositionId: number): string {
  return `/compositions/${compositionId}/grants`
}

export function compositionGrantItemPath(compositionId: number, grantId: number): string {
  return `/compositions/${compositionId}/grants/${grantId}`
}

/** 整棵 AST 节点整体替换路径。 */
export function compositionNodesPath(_subjectId: number | null, compositionId: number): string {
  return `/compositions/${compositionId}/nodes`
}

/** question 节点版本状态路径（只读 stale/deleted 检测，不含题目内容）。 */
export function compositionQuestionRevisionsPath(
  _subjectId: number | null,
  compositionId: number,
): string {
  return `/compositions/${compositionId}/question-revisions`
}

/** question 节点同步路径（刷新冻结快照）。 */
export function compositionQuestionNodesSyncPath(
  _subjectId: number | null,
  compositionId: number,
): string {
  return `/compositions/${compositionId}/sync-question-nodes`
}

/** 只改本稿：编辑 question 节点副本路径。 */
export function compositionQuestionNodeEditPath(_subjectId: number | null, compositionId: number): string {
  return `/compositions/${compositionId}/edit-question-node`
}

/** 忽略题库更新路径。 */
export function compositionQuestionNodesAcknowledgePath(
  _subjectId: number | null,
  compositionId: number,
): string {
  return `/compositions/${compositionId}/acknowledge-question-updates`
}

/** question_group 节点来源状态路径。 */
export function compositionQuestionGroupRevisionsPath(
  _subjectId: number | null,
  compositionId: number,
): string {
  return `/compositions/${compositionId}/question-group-revisions`
}

/** question_group 整组同步路径。 */
export function compositionQuestionGroupNodesSyncPath(
  _subjectId: number | null,
  compositionId: number,
): string {
  return `/compositions/${compositionId}/sync-question-group-nodes`
}

/** /compositions/{cid}/versions 版本集合路径（定稿/列表）。 */
export function compositionVersionsPath(_subjectId: number | null, compositionId: number): string {
  return `/compositions/${compositionId}/versions`
}

/** 单个版本路径（按 version_no）。 */
export function compositionVersionItemPath(
  _subjectId: number | null,
  compositionId: number,
  versionNo: number,
): string {
  return `/compositions/${compositionId}/versions/${versionNo}`
}

/** 版本导出路径（DOCX/LaTeX）。 */
export function compositionVersionExportPath(
  _subjectId: number | null,
  compositionId: number,
  versionNo: number,
): string {
  return `/compositions/${compositionId}/versions/${versionNo}/export`
}

/** /compositions/{cid}/events 时间线路径。 */
export function compositionEventsPath(_subjectId: number | null, compositionId: number): string {
  return `/compositions/${compositionId}/events`
}

/** 稿件编辑器前端路由。路由段沿用 shared/personal，仅用于区分团队稿与个人稿，详情按 id 加载。 */
export function compositionDetailPath(comp: { id: number; owner_type: OwnerType }): string {
  return `/compositions/${comp.owner_type === 'team' ? 'shared' : 'personal'}/${comp.id}`
}

/** 稿件所属归属者的列表页路由（个人 → 我的，团队 → 团队页）。 */
export function compositionOwnerListPath(comp: { owner_type: OwnerType; owner_id: number }): string {
  return comp.owner_type === 'team' ? `/compositions/team/${comp.owner_id}` : '/compositions/me'
}

/** 当前用户能否修改稿件内容（后端 composition_role 为 owner/editor；超管由后端返回 owner）。 */
export function canWriteComposition(comp: { my_role?: CompositionRole | null } | null | undefined): boolean {
  return comp?.my_role === 'owner' || comp?.my_role === 'editor'
}

/** 把顶层过滤器渲染为组稿列表的 query（省略空值）。 */
export function compositionListQuery(params: {
  owner?: string
  scope?: CompositionScope
  defaultSubjectId?: number | null
  folderId?: number | null
  rootOnly?: boolean
  onlyDeleted?: boolean
  includeDeleted?: boolean
  keyword?: string
}): Record<string, string | number | boolean> {
  const query: Record<string, string | number | boolean> = {
    owner: params.owner ?? 'me',
  }
  if (params.defaultSubjectId != null) query.default_subject_id = params.defaultSubjectId
  if (params.folderId != null) query.folder_id = params.folderId
  if (params.rootOnly) query.root_only = true
  if (params.onlyDeleted) query.only_deleted = true
  if (params.includeDeleted) query.include_deleted = true
  if (params.keyword) query.q = params.keyword
  return query
}

/** 折叠平铺目录为树；孤儿（父不存在）挂到根。按 name 排序。 */
export function buildFolderTree(folders: CompositionFolder[]): CompositionFolderNode[] {
  const nodes = new Map<number, CompositionFolderNode>()
  for (const f of folders) {
    nodes.set(f.id, { ...f, children: [] })
  }
  const roots: CompositionFolderNode[] = []
  for (const node of nodes.values()) {
    const parent = node.parent_id != null ? nodes.get(node.parent_id) : undefined
    if (parent) parent.children.push(node)
    else roots.push(node)
  }
  const sortRec = (list: CompositionFolderNode[]) => {
    list.sort((a, b) => a.name.localeCompare(b.name))
    list.forEach((n) => sortRec(n.children))
  }
  sortRec(roots)
  return roots
}

/** 从根到指定目录的面包屑路径（含目标自身）。目录不存在时返回空数组。 */
export function folderBreadcrumb(
  folders: CompositionFolder[],
  folderId: number | null,
): CompositionFolder[] {
  if (folderId == null) return []
  const byId = new Map(folders.map((f) => [f.id, f]))
  const chain: CompositionFolder[] = []
  const seen = new Set<number>()
  let current: CompositionFolder | undefined = byId.get(folderId)
  while (current && !seen.has(current.id)) {
    seen.add(current.id)
    chain.unshift(current)
    current = current.parent_id != null ? byId.get(current.parent_id) : undefined
  }
  return chain
}

/** 收集某目录的全部后代 id（不含自身），用于移动时排除非法目标。 */
export function collectDescendantIds(
  folders: CompositionFolder[],
  folderId: number,
): Set<number> {
  const childrenOf = new Map<number, number[]>()
  for (const f of folders) {
    if (f.parent_id != null) {
      const arr = childrenOf.get(f.parent_id) ?? []
      arr.push(f.id)
      childrenOf.set(f.parent_id, arr)
    }
  }
  const out = new Set<number>()
  const stack = [...(childrenOf.get(folderId) ?? [])]
  while (stack.length) {
    const id = stack.pop()!
    if (out.has(id)) continue
    out.add(id)
    stack.push(...(childrenOf.get(id) ?? []))
  }
  return out
}
