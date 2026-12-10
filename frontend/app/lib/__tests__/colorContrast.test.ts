import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

// Guards spec 6.2: text/background token pairs must meet WCAG AA (4.5:1) in light and dark mode.
const css = readFileSync(resolve(process.cwd(), 'app/assets/css/tailwind.css'), 'utf8')

const tokens = (selector: string): Record<string, string> => {
  const start = css.indexOf(selector)
  const body = css.slice(start, css.indexOf('\n}', start))
  return Object.fromEntries([...body.matchAll(/--([a-z0-9-]+):\s*([^;]+);/g)].map((m) => [m[1]!, m[2]!.trim()]))
}

type RGB = [number, number, number]
const toRgb = (value: string, under: RGB): RGB => {
  if (value.startsWith('#')) return [1, 3, 5].map((i) => parseInt(value.slice(i, i + 2), 16)) as RGB
  const m = value.match(/rgb\((\d+) (\d+) (\d+) \/ ([\d.]+)\)/)
  if (!m) throw new Error(`unsupported color ${value}`)
  const a = Number(m[4])
  return [1, 2, 3].map((i, k) => Math.round(a * Number(m[i]) + (1 - a) * under[k]!)) as RGB
}
const luminance = (c: RGB) => {
  const [r, g, b] = c.map((x) => { const v = x / 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 })
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
}
const contrast = (a: RGB, b: RGB) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi! + 0.05) / (lo! + 0.05)
}

const PAIRS: [string, string][] = [
  ['foreground', 'background'], ['muted-foreground', 'background'], ['muted-foreground', 'card'],
  ['muted-foreground', 'muted'], ['tint', 'background'], ['tint', 'card'], ['primary-foreground', 'primary'],
  ['tint-soft-foreground', 'tint-soft'], ['success', 'background'], ['warning', 'background'],
  ['warning-soft-foreground', 'warning-soft'], ['info', 'background'], ['destructive', 'background'],
]

describe.each([['light', ':root {'], ['dark', '.dark {']])('%s theme contrast', (_name, selector) => {
  const t = tokens(selector)
  const page = toRgb(t.background!, [255, 255, 255])
  it.each(PAIRS)('%s on %s meets AA', (fg, bg) => {
    const back = toRgb(t[bg]!, page)
    expect(contrast(toRgb(t[fg]!, back), back)).toBeGreaterThanOrEqual(4.5)
  })
})
