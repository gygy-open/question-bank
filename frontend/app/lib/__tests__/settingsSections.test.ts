import { describe, expect, it } from 'vitest'
import { visibleSettingsSections } from '../settingsSections'

const keys = (access: Parameters<typeof visibleSettingsSections>[0]) => visibleSettingsSections(access).map((s) => s.key)

describe('visibleSettingsSections', () => {
  it('shows only personal/team sections plus LAN/about to a regular member', () => {
    expect(keys({ isAdmin: false, isManagerSomewhere: false, canViewActivityLogs: false }))
      .toEqual(['account', 'appearance', 'my-ai', 'mcp', 'teams', 'lan-share', 'about'])
  })

  it('adds subject sections for subject managers but no system administration', () => {
    const visible = keys({ isAdmin: false, isManagerSomewhere: true, canViewActivityLogs: false })
    expect(visible).toContain('subjects')
    expect(visible).toContain('prompts')
    expect(visible).not.toContain('users')
    expect(visible).not.toContain('general')
  })

  it('hides activity logs from admins without the dedicated permission', () => {
    expect(keys({ isAdmin: true, isManagerSomewhere: false, canViewActivityLogs: false })).not.toContain('activity-logs')
    expect(keys({ isAdmin: true, isManagerSomewhere: false, canViewActivityLogs: true })).toContain('activity-logs')
  })
})
