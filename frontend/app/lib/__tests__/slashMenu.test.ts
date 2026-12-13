import { describe, it, expect } from 'vitest'
import { pushRecent, rankSlashItems } from '../slashMenu'

const items = [
  { key: 'paragraph', title: '正文', aliases: ['text', 'p'] },
  { key: 'heading2', title: '标题 2', aliases: ['h2', 'heading'] },
  { key: 'question', title: '题目', aliases: ['question', 'timu'] },
  { key: 'answerSpace', title: '作答空间', aliases: ['answer', 'space'] },
  { key: 'answerModule', title: '参考答案', aliases: ['module', 'answer'] },
  { key: 'pageBreak', title: '分页符', aliases: ['page'] },
]
const featured = ['question', 'answerSpace', 'pageBreak']

describe('rankSlashItems', () => {
  it('shows only featured items when nothing is typed, recent ones first', () => {
    expect(rankSlashItems(items, '', { featured }).items.map((i) => i.key)).toEqual(featured)
    expect(rankSlashItems(items, '', { featured, recent: ['heading2', 'pageBreak', 'question'] }).items.map((i) => i.key))
      .toEqual(['heading2', 'pageBreak', 'question', 'answerSpace'])
  })

  it('searches every item, title matches before alias matches', () => {
    const result = rankSlashItems(items, '答案', { featured })
    expect(result.searching).toBe(true)
    expect(result.items.map((i) => i.key)).toEqual(['answerModule'])
    expect(rankSlashItems(items, 'answer', { featured }).items.map((i) => i.key)).toEqual(['answerSpace', 'answerModule'])
    expect(rankSlashItems(items, 'h', { featured }).items.map((i) => i.key)).toEqual(['heading2'])
  })

  it('caps the list so it never needs scrolling', () => {
    const many = Array.from({ length: 20 }, (_, i) => ({ key: `k${i}`, title: `item ${i}` }))
    expect(rankSlashItems(many, 'item', { featured: [], limit: 8 }).items).toHaveLength(8)
  })
})

describe('pushRecent', () => {
  it('moves the key to the front without duplicates and keeps five', () => {
    expect(pushRecent(['a', 'b', 'c', 'd', 'e'], 'c')).toEqual(['c', 'a', 'b', 'd', 'e'])
    expect(pushRecent(['a', 'b', 'c', 'd', 'e'], 'f')).toEqual(['f', 'a', 'b', 'c', 'd'])
  })
})
