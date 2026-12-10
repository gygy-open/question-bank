import { describe, expect, it } from 'vitest'
import { optionColumns, optionVisualLength } from '../optionLayout'
import type { RichDoc } from '@/types'

const text = (s: string) => ({ type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'text', text: s }] }] }) as RichDoc
const math = (latex: string) => ({ type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'inlineMath', attrs: { latex } }] }] }) as RichDoc

describe('option layout', () => {
  it('measures formulas by what renders, not by LaTeX source', () => {
    expect(optionVisualLength(math('\\frac{1}{6}'))).toBeLessThan(5)
  })

  it('puts short options four to a line, medium two, long one', () => {
    expect(optionColumns([math('\\frac{1}{6}'), math('\\frac{1}{3}')])).toBe(4)
    expect(optionColumns([text('空集是任何集合的子集'), text('0 是空集')])).toBe(4)
    expect(optionColumns([text('一次函数的图象是一条直线，且经过原点')])).toBe(2)
    expect(optionColumns([text('若两个三角形的两边及其中一边的对角分别相等，则这两个三角形全等')])).toBe(1)
  })
})
