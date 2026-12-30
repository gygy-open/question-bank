// Picks the desktop installer matching the visitor's device from the latest
// GitHub Release. Asset names come from .github/workflows/release.yml.

export const RELEASES_URL = 'https://github.com/gygy-open/question-bank/releases/latest'
const LATEST_RELEASE_API = 'https://api.github.com/repos/gygy-open/question-bank/releases/latest'

export type Platform = 'windows' | 'macos' | 'linux' | 'mobile'
export type AssetKey = 'windows' | 'macArm' | 'macIntel'

const ASSET_PATTERNS: Record<AssetKey, RegExp> = {
  windows: /^QuestionBank-Setup-.+\.exe$/,
  macArm: /-macos-arm64\.dmg$/,
  macIntel: /-macos-x86_64\.dmg$/
}

export interface Release {
  version: string
  assets: Partial<Record<AssetKey, { url: string; size: number }>>
}

export async function fetchLatestRelease(): Promise<Release | null> {
  try {
    const res = await fetch(LATEST_RELEASE_API)
    if (!res.ok) return null
    const data: {
      tag_name: string
      assets: { name: string; size: number; browser_download_url: string }[]
    } = await res.json()
    const release: Release = { version: data.tag_name, assets: {} }
    for (const [key, pattern] of Object.entries(ASSET_PATTERNS) as [AssetKey, RegExp][]) {
      const asset = data.assets.find((a) => pattern.test(a.name))
      if (asset) release.assets[key] = { url: asset.browser_download_url, size: asset.size }
    }
    return release
  } catch {
    return null
  }
}

export function detectPlatform(userAgent: string, maxTouchPoints: number): Platform {
  if (/android|iphone|ipad|ipod|mobile|harmony/i.test(userAgent)) return 'mobile'
  // iPadOS requests desktop sites with a Mac user agent.
  if (/macintosh/i.test(userAgent)) return maxTouchPoints > 1 ? 'mobile' : 'macos'
  if (/windows/i.test(userAgent)) return 'windows'
  return 'linux'
}

/**
 * Only Chromium exposes the CPU architecture; Safari and Firefox report every Mac
 * as Intel, so they get the Apple silicon build and a visible Intel alternative.
 */
export async function detectMacArch(): Promise<'macArm' | 'macIntel'> {
  try {
    const { architecture } = await (navigator as any).userAgentData.getHighEntropyValues([
      'architecture'
    ])
    return architecture === 'x86' ? 'macIntel' : 'macArm'
  } catch {
    return 'macArm'
  }
}
