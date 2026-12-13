import { describe, it, expect } from 'vitest'
import { moveInGrid, rankSlashItems } from '../slashMenu'

const items = [
  { title: '正文', aliases: ['text', 'p'] },
  { title: '标题 2', aliases: ['h2', 'heading'] },
  { title: '作答空间', aliases: ['answer', 'space'] },
  { title: '参考答案', aliases: ['module', 'answer'] },
]

describe('rankSlashItems', () => {
  it('returns every item unchanged when nothing is typed', () => {
    expect(rankSlashItems(items, '')).toBe(items)
  })

  it('ranks title matches before alias matches and caps the result', () => {
    expect(rankSlashItems(items, '答案').map((i) => i.title)).toEqual(['参考答案'])
    expect(rankSlashItems(items, 'answer').map((i) => i.title)).toEqual(['作答空间', '参考答案'])
    const many = Array.from({ length: 20 }, (_, i) => ({ title: `item ${i}` }))
    expect(rankSlashItems(many, 'item', 8)).toHaveLength(8)
  })
})

describe('moveInGrid', () => {
  // rows: [0,1] [2] | [3,4] [5,6]
  const groups = ['a', 'a', 'a', 'b', 'b', 'b', 'b']
  it('moves by rows, starting each group on a new row', () => {
    expect(moveInGrid(groups, 1, 'ArrowDown')).toBe(2)
    expect(moveInGrid(groups, 2, 'ArrowDown')).toBe(3)
    expect(moveInGrid(groups, 4, 'ArrowUp')).toBe(2)
    expect(moveInGrid(groups, 6, 'ArrowDown')).toBe(1)
  })
  it('moves left/right in order and wraps', () => {
    expect(moveInGrid(groups, 2, 'ArrowRight')).toBe(3)
    expect(moveInGrid(groups, 0, 'ArrowLeft')).toBe(6)
  })
})
