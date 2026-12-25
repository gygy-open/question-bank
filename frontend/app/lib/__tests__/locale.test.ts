import { describe, expect, it } from 'vitest'
import { formatDateTime, parseServerTime } from '@/lib/locale'

describe('后端时间解析', () => {
  it('不带时区的时间按 UTC 解析,与浏览器所在时区无关', () => {
    for (const value of ['2026-12-25T05:54:59', '2026-12-25T05:54:59.123456', '2026-12-25 05:54:59', '2026-12-25T05:54']) {
      expect(parseServerTime(value).toISOString().slice(0, 16)).toBe('2026-12-25T05:54')
    }
  })

  it('已带时区的时间与纯日期保持原义', () => {
    expect(parseServerTime('2026-12-25T05:54:59Z').toISOString()).toBe('2026-12-25T05:54:59.000Z')
    expect(parseServerTime('2026-12-25T13:54:59+08:00').toISOString()).toBe('2026-12-25T05:54:59.000Z')
    expect(parseServerTime('2026-12-25').toISOString()).toBe('2026-12-25T00:00:00.000Z')
  })

  it('formatDateTime 换算到目标时区', () => {
    const text = formatDateTime('2026-12-25T05:54:59', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hour12: false })
    expect(text).toContain('13:54')
    expect(formatDateTime('not a date')).toBe('not a date')
  })
})
