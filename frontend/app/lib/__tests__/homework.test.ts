import { describe, expect, it } from 'vitest'
import { changedMarks, cropBetween, fillMarks, mostMissed, numberedLabels, parseQuestionLabels, toggleMark, toMark, type Marks } from '@/lib/homework'

describe('题目编号', () => {
  it('范围、小题连写与中英文标点', () => {
    expect(parseQuestionLabels('1-3, 5').labels).toEqual(['1', '2', '3', '5'])
    expect(parseQuestionLabels('8、9（1），9(2) 10').labels).toEqual(['8', '9(1)', '9(2)', '10'])
    expect(parseQuestionLabels('1 ～ 2；9 (1-3)').labels).toEqual(['1', '2', '9(1)', '9(2)', '9(3)'])
    expect(parseQuestionLabels('9(1)-(2) 10(1)-10(2)').labels).toEqual(['9(1)', '9(2)', '10(1)', '10(2)'])
    expect(parseQuestionLabels('1-2, 附加题').labels).toEqual(['1', '2', '附加题'])
  })

  it('指出看不懂、重复与超量的内容', () => {
    expect(parseQuestionLabels('5-3, 9(, 1-').invalid).toEqual(['5-3', '9(', '1-'])
    expect(parseQuestionLabels('1-4, 3, 4').duplicates).toEqual(['3', '4'])
    expect(parseQuestionLabels('1-150, 201-300').tooMany).toBe(true)
    expect(parseQuestionLabels('1-99999').invalid).toEqual(['1-99999'])
    expect(parseQuestionLabels('  ')).toEqual({ labels: [], invalid: [], duplicates: [], tooMany: false })
  })

  it('按题数编号', () => {
    expect(numberedLabels(3)).toEqual(['1', '2', '3'])
    expect(numberedLabels(Number.NaN)).toEqual([])
    expect(numberedLabels(999)).toHaveLength(200)
  })
})

describe('记错题', () => {
  const blank: Marks = { 1: null, 2: null, 3: null }

  it('第一次点错题时其余算对,之后按 错 → 半对 → 对 循环', () => {
    const wrong = toggleMark(blank, 2)
    expect(wrong).toEqual({ 1: 1, 2: 0, 3: 1 })
    const half = toggleMark(wrong, 2)
    expect(half[2]).toBe(0.5)
    expect(toggleMark(half, 2)).toEqual(fillMarks(blank, 1))
    expect(blank).toEqual({ 1: null, 2: null, 3: null })
  })

  it('只提交变化的题;清除时提交空分', () => {
    const saved = toggleMark(blank, 2)
    expect(changedMarks(toggleMark(saved, 1), saved)).toEqual([{ item_id: 1, score: 0 }])
    expect(changedMarks(fillMarks(saved, null), saved)).toHaveLength(3)
    expect(['1.00', '0.50', '0.00', null].map(toMark)).toEqual([1, 0.5, 0, null])
  })

  it('错得最多的题:半对也算没做对,忽略未批和只有一人错的', () => {
    const rows: Marks[] = [{ 1: 0, 2: 1, 3: 0 }, { 1: 0.5, 2: 0, 3: 1 }, { 1: 0, 2: 1, 3: 0 }, blank]
    expect(mostMissed(rows, [1, 2, 3])).toEqual([{ itemId: 1, count: 3 }, { itemId: 3, count: 2 }])
  })
})

it('框选:方向不限、不超出图片,误点一下不算框选', () => {
  const area = cropBetween({ x: 0.75, y: 1.4 }, { x: 0.25, y: 0.5 })
  expect(area).toEqual({ x: 0.25, y: 0.5, width: 0.5, height: 0.5 })
  expect(cropBetween({ x: 0.3, y: 0.3 }, { x: 0.305, y: 0.9 })).toBeNull()
})
