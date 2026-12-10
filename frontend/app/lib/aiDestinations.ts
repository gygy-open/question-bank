import type { AiDestination, EffectiveAiDestinations } from '@/types/ai-config'

/** "Provider · model · host" labels for the given purposes, without duplicates. */
export function destinationLabels(
  effective: EffectiveAiDestinations | null,
  purposes: (keyof EffectiveAiDestinations)[],
): string[] {
  if (!effective) return []
  const labels: string[] = []
  for (const purpose of purposes) {
    const d = effective[purpose]
    if (!d) continue
    const label = formatDestination(d)
    if (!labels.includes(label)) labels.push(label)
  }
  return labels
}

export function formatDestination(d: Pick<AiDestination, 'provider_name' | 'model_name' | 'host'>): string {
  return [d.provider_name, d.model_name, d.host].filter(Boolean).join(' · ')
}
