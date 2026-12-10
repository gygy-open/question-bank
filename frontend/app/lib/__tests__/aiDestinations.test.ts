import { describe, expect, it } from 'vitest'
import { destinationLabels } from '../aiDestinations'
import type { AiDestination } from '@/types/ai-config'

const dest = (provider_name: string, model_name: string, host: string | null = null): AiDestination => ({
  provider_name, model_name, host, interface_type: 'openai', source: 'global',
})

describe('destinationLabels', () => {
  it('lists each provider/model once across purposes', () => {
    const same = dest('DeepSeek', 'deepseek-chat', 'api.deepseek.com')
    expect(destinationLabels({ text: same, vision: same }, ['text', 'vision'])).toEqual(['DeepSeek · deepseek-chat · api.deepseek.com'])
  })

  it('keeps distinct destinations and skips unconfigured purposes', () => {
    expect(destinationLabels({ text: dest('A', 'a1'), vision: dest('B', 'b1') }, ['text', 'vision'])).toEqual(['A · a1', 'B · b1'])
    expect(destinationLabels({ text: null, vision: dest('B', 'b1') }, ['text', 'vision'])).toEqual(['B · b1'])
    expect(destinationLabels(null, ['text'])).toEqual([])
  })
})
