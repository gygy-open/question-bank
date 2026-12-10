import { describe, expect, it } from 'vitest'
import {
  emptyQuestionFilters, hasQuestionQuery, popoverFilterCount, questionApiParams, questionFilterChips,
  queryToQuestionState, questionStateToQuery, removeQuestionFilter,
} from '../questionFilters'

const lookups = {
  knowledgePointName: (id: string) => ({ '7': '函数' } as Record<string, string>)[id],
  tagName: () => undefined,
  userName: (id: string) => (id === '3' ? '王老师' : undefined),
  typeLabel: (v: string) => `type:${v}`,
  statusLabel: (v: string) => `status:${v}`,
}

describe('question filter URL state', () => {
  it('round-trips filters, pagination and multi-value lists through the query', () => {
    const filters = { ...emptyQuestionFilters(), keyword: '导数', q_type: 'single_choice', knowledge_point_ids: ['7', '9'], tag_ids: ['2'], membership: 'grouped' as const }
    const query = questionStateToQuery(filters, 3, 20)
    expect(query).toEqual({ keyword: '导数', q_type: 'single_choice', kp: ['7', '9'], tag: ['2'], membership: 'grouped', page: '3', size: '20' })
    expect(queryToQuestionState(query as never)).toEqual({ filters, page: 3, size: 20 })
  })

  it('omits defaults and legacy "0" placeholders, and ignores invalid paging', () => {
    expect(questionStateToQuery({ ...emptyQuestionFilters(), status: '0', creator_id: '' }, 1, 10)).toEqual({})
    const state = queryToQuestionState({ kp: '5', page: '-2', size: '33', membership: 'nope' })
    expect(state.filters.knowledge_point_ids).toEqual(['5'])
    expect(state.filters.membership).toBe('all')
    expect([state.page, state.size]).toEqual([1, 10])
  })

  it('detects whether a URL carries list state', () => {
    expect(hasQuestionQuery({ create: 'true' })).toBe(false)
    expect(hasQuestionQuery({ import_task_id: '4' })).toBe(true)
  })
})

describe('question API params', () => {
  it('maps membership to has_stimulus and keeps the subject', () => {
    const params = questionApiParams({ ...emptyQuestionFilters(), membership: 'independent', difficulty: '0' }, 2, 1, 10)
    expect(params).toEqual({ page: 1, size: 10, subject_id: 2, has_stimulus: false })
  })
})

describe('question filter chips', () => {
  it('creates one chip per active value with resolved names', () => {
    const filters = { ...emptyQuestionFilters(), q_type: 'true_false', knowledge_point_ids: ['7', '8'], creator_id: '3', membership: 'independent' as const }
    const chips = questionFilterChips(filters, lookups)
    expect(chips.map((c) => c.key)).toEqual(['q_type', 'kp:7', 'kp:8', 'membership', 'creator_id'])
    expect(chips[0]!.params).toEqual({ value: 'type:true_false' })
    expect(chips[1]!.params).toEqual({ value: '函数' })
    expect(chips[2]!.params).toEqual({ value: '#8' })
    expect(chips[4]!.params).toEqual({ value: '王老师' })
  })

  it('removes exactly the filter a chip represents', () => {
    const filters = { ...emptyQuestionFilters(), keyword: 'x', knowledge_point_ids: ['7', '8'], membership: 'grouped' as const }
    removeQuestionFilter(filters, 'kp:7')
    removeQuestionFilter(filters, 'membership')
    removeQuestionFilter(filters, 'keyword')
    expect(filters).toEqual({ ...emptyQuestionFilters(), knowledge_point_ids: ['8'] })
  })

  it('counts only the filters hidden in the popover', () => {
    expect(popoverFilterCount({ ...emptyQuestionFilters(), keyword: 'x', status: 'draft', tag_ids: ['1', '2'], source: 's' })).toBe(3)
  })
})
