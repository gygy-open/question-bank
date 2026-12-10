import type { LocationQuery, LocationQueryRaw } from 'vue-router'

export type Membership = 'all' | 'independent' | 'grouped'

/** Question list filters; the subject comes from the global subject context, not from here. */
export interface QuestionFilters {
  keyword?: string
  id?: string
  q_type?: string
  difficulty?: string
  status?: string
  knowledge_point_ids: string[]
  tag_ids: string[]
  membership: Membership
  source?: string
  import_task_id?: string
  import_task_name?: string
  review_count?: string
  creator_id?: string
  reviewer_id?: string
}

export const emptyQuestionFilters = (): QuestionFilters => ({
  keyword: undefined,
  id: undefined,
  q_type: undefined,
  difficulty: undefined,
  status: undefined,
  knowledge_point_ids: [],
  tag_ids: [],
  membership: 'all',
  source: undefined,
  import_task_id: undefined,
  import_task_name: undefined,
  review_count: undefined,
  creator_id: undefined,
  reviewer_id: undefined,
})

const SCALAR_KEYS = [
  'keyword', 'id', 'q_type', 'difficulty', 'status', 'source',
  'import_task_id', 'import_task_name', 'review_count', 'creator_id', 'reviewer_id',
] as const
type ScalarKey = typeof SCALAR_KEYS[number]

/** Query keys owned by the question list (other keys, e.g. `create`, are left alone). */
export const QUESTION_QUERY_KEYS = [...SCALAR_KEYS, 'kp', 'tag', 'membership', 'page', 'size'] as const

/** Rows per page when the URL doesn't say otherwise. */
export const DEFAULT_QUESTION_PAGE_SIZE = 20

// Legacy selects used '0' to mean "any".
const isSet = (v: string | undefined): v is string => v !== undefined && v !== '' && v !== '0'

const first = (v: LocationQuery[string] | undefined): string | undefined => {
  const value = Array.isArray(v) ? v[0] : v
  return value == null || value === '' ? undefined : String(value)
}
const list = (v: LocationQuery[string] | undefined): string[] =>
  (Array.isArray(v) ? v : v == null ? [] : [v]).filter((x): x is string => !!x)

export function hasQuestionQuery(query: LocationQuery): boolean {
  return QUESTION_QUERY_KEYS.some((k) => k in query)
}

export function queryToQuestionState(query: LocationQuery): { filters: QuestionFilters; page: number; size: number } {
  const filters = emptyQuestionFilters()
  for (const key of SCALAR_KEYS) filters[key] = first(query[key])
  filters.knowledge_point_ids = list(query.kp)
  filters.tag_ids = list(query.tag)
  const membership = first(query.membership)
  filters.membership = membership === 'independent' || membership === 'grouped' ? membership : 'all'
  const page = Number(first(query.page))
  const size = Number(first(query.size))
  return {
    filters,
    page: Number.isInteger(page) && page > 0 ? page : 1,
    size: [10, 20, 50, 100].includes(size) ? size : DEFAULT_QUESTION_PAGE_SIZE,
  }
}

/** Serializes only non-default values so the URL stays short and shareable. */
export function questionStateToQuery(filters: QuestionFilters, page: number, size: number): LocationQueryRaw {
  const query: LocationQueryRaw = {}
  for (const key of SCALAR_KEYS) {
    const value = filters[key]
    if (isSet(value)) query[key] = value
  }
  if (filters.knowledge_point_ids.length) query.kp = [...filters.knowledge_point_ids]
  if (filters.tag_ids.length) query.tag = [...filters.tag_ids]
  if (filters.membership !== 'all') query.membership = filters.membership
  if (page > 1) query.page = String(page)
  if (size !== DEFAULT_QUESTION_PAGE_SIZE) query.size = String(size)
  return query
}

/** API query parameters for GET /questions. */
export function questionApiParams(filters: QuestionFilters, subjectId: number | null, page: number, size: number) {
  const params: Record<string, string | number | boolean | string[]> = { page, size }
  if (subjectId != null) params.subject_id = subjectId
  for (const key of SCALAR_KEYS) {
    const value = filters[key]
    if (isSet(value)) params[key] = value
  }
  if (filters.knowledge_point_ids.length) params.knowledge_point_ids = filters.knowledge_point_ids
  if (filters.tag_ids.length) params.tag_ids = filters.tag_ids
  if (filters.membership !== 'all') params.has_stimulus = filters.membership === 'grouped'
  return params
}

export interface FilterChipSpec {
  /** Stable chip key; pass back to removeQuestionFilter. */
  key: string
  /** i18n key and params for the label; translated at render time. */
  labelKey: string
  params: Record<string, string | number>
}

export interface FilterLookups {
  knowledgePointName: (id: string) => string | undefined
  tagName: (id: string) => string | undefined
  userName: (id: string) => string | undefined
  /** Translated option labels for the enum filters. */
  typeLabel: (value: string) => string
  statusLabel: (value: string) => string
}

/** One chip per active filter, in the order the filter controls appear. */
export function questionFilterChips(filters: QuestionFilters, lookups: FilterLookups): FilterChipSpec[] {
  const chips: FilterChipSpec[] = []
  const add = (key: string, labelKey: string, value: string | number) => chips.push({ key, labelKey, params: { value } })
  if (isSet(filters.keyword)) add('keyword', 'questions.chips.keyword', filters.keyword)
  if (isSet(filters.q_type)) add('q_type', 'questions.chips.type', lookups.typeLabel(filters.q_type))
  if (isSet(filters.difficulty)) add('difficulty', 'questions.chips.difficulty', filters.difficulty)
  if (isSet(filters.status)) add('status', 'questions.chips.status', lookups.statusLabel(filters.status))
  if (isSet(filters.id)) add('id', 'questions.chips.id', filters.id)
  for (const id of filters.knowledge_point_ids) add(`kp:${id}`, 'questions.chips.knowledgePoint', lookups.knowledgePointName(id) ?? `#${id}`)
  for (const id of filters.tag_ids) add(`tag:${id}`, 'questions.chips.tag', lookups.tagName(id) ?? `#${id}`)
  if (filters.membership !== 'all') {
    chips.push({ key: 'membership', labelKey: `questions.chips.membership.${filters.membership}`, params: {} })
  }
  if (isSet(filters.source)) add('source', 'questions.chips.source', filters.source)
  if (isSet(filters.import_task_id)) add('import_task_id', 'questions.chips.importTask', filters.import_task_id)
  if (isSet(filters.import_task_name)) add('import_task_name', 'questions.chips.importTaskName', filters.import_task_name)
  if (isSet(filters.review_count)) add('review_count', 'questions.chips.reviewCount', filters.review_count)
  if (isSet(filters.creator_id)) add('creator_id', 'questions.chips.creator', lookups.userName(filters.creator_id) ?? `#${filters.creator_id}`)
  if (isSet(filters.reviewer_id)) add('reviewer_id', 'questions.chips.reviewer', lookups.userName(filters.reviewer_id) ?? `#${filters.reviewer_id}`)
  return chips
}

export function removeQuestionFilter(filters: QuestionFilters, chipKey: string): void {
  if (chipKey.startsWith('kp:')) {
    filters.knowledge_point_ids = filters.knowledge_point_ids.filter((id) => id !== chipKey.slice(3))
  } else if (chipKey.startsWith('tag:')) {
    filters.tag_ids = filters.tag_ids.filter((id) => id !== chipKey.slice(4))
  } else if (chipKey === 'membership') {
    filters.membership = 'all'
  } else if ((SCALAR_KEYS as readonly string[]).includes(chipKey)) {
    filters[chipKey as ScalarKey] = undefined
  }
}

/** Filters that live in the "Filter" popover (everything except search, type, difficulty and status). */
export function popoverFilterCount(filters: QuestionFilters): number {
  let n = filters.knowledge_point_ids.length + filters.tag_ids.length
  if (filters.membership !== 'all') n++
  for (const key of ['id', 'source', 'import_task_id', 'import_task_name', 'review_count', 'creator_id', 'reviewer_id'] as const) {
    if (isSet(filters[key])) n++
  }
  return n
}
