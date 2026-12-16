import type { Component } from 'vue'
import {
  Activity, Archive, Cpu, Info, Library, MessageSquareText, Palette, Plug, Settings, Sparkles, UserPlus, UserRound, Users, Wifi,
} from '@lucide/vue'

export type SettingsGroupKey = 'personal' | 'subject' | 'team' | 'system'

export interface SettingsAccess {
  isAdmin: boolean
  isManagerSomewhere: boolean
  canViewActivityLogs: boolean
}

export interface SettingsSection {
  key: string
  group: SettingsGroupKey
  icon: Component
  /** Decorative tile color (macOS system colors); never used for text. */
  tile: string
  /** i18n keys; translate at render time. */
  labelKey: string
  descriptionKey: string
  /** Tables and multi-column editors need more than the 560px reading width. */
  wide?: boolean
  visible: (access: SettingsAccess) => boolean
}

const always = () => true
const adminOnly = (a: SettingsAccess) => a.isAdmin
const subjectManager = (a: SettingsAccess) => a.isAdmin || a.isManagerSomewhere

export const SETTINGS_GROUPS: { key: SettingsGroupKey; labelKey: string }[] = [
  { key: 'personal', labelKey: 'settings.groups.personal' },
  { key: 'subject', labelKey: 'settings.groups.subject' },
  { key: 'team', labelKey: 'settings.groups.team' },
  { key: 'system', labelKey: 'settings.groups.system' },
]

export const SETTINGS_SECTIONS: SettingsSection[] = [
  { key: 'account', group: 'personal', icon: UserRound, tile: '#8e8e93', labelKey: 'settings.nav.account', descriptionKey: 'settings.account.description', visible: always },
  { key: 'appearance', group: 'personal', icon: Palette, tile: '#5856d6', labelKey: 'settings.nav.appearance', descriptionKey: 'settings.appearance.description', visible: always },
  { key: 'my-ai', group: 'personal', icon: Sparkles, tile: '#af52de', labelKey: 'settings.nav.myAi', descriptionKey: 'settings.myAi.description', wide: true, visible: always },
  { key: 'mcp', group: 'personal', icon: Plug, tile: '#30b0c7', labelKey: 'settings.nav.mcp', descriptionKey: 'settings.mcp.description', wide: true, visible: always },
  { key: 'subjects', group: 'subject', icon: Library, tile: '#34c759', labelKey: 'nav.subjects', descriptionKey: 'settings.subjects.description', wide: true, visible: subjectManager },
  { key: 'prompts', group: 'subject', icon: MessageSquareText, tile: '#ff9500', labelKey: 'settings.nav.prompts', descriptionKey: 'settings.prompts.description', wide: true, visible: subjectManager },
  { key: 'teams', group: 'team', icon: Users, tile: '#5856d6', labelKey: 'settings.nav.teams', descriptionKey: 'settings.teams.description', wide: true, visible: always },
  { key: 'general', group: 'system', icon: Settings, tile: '#8e8e93', labelKey: 'settings.nav.general', descriptionKey: 'settings.general.description', visible: adminOnly },
  { key: 'global-ai', group: 'system', icon: Cpu, tile: '#007aff', labelKey: 'settings.nav.globalAi', descriptionKey: 'settings.globalAi.description', wide: true, visible: adminOnly },
  { key: 'registration', group: 'system', icon: UserPlus, tile: '#34c759', labelKey: 'settings.nav.registration', descriptionKey: 'settings.registration.description', visible: adminOnly },
  { key: 'users', group: 'system', icon: Users, tile: '#007aff', labelKey: 'nav.users', descriptionKey: 'settings.users.description', wide: true, visible: adminOnly },
  { key: 'activity-logs', group: 'system', icon: Activity, tile: '#ff2d55', labelKey: 'nav.activityLogs', descriptionKey: 'settings.activityLogs.description', wide: true, visible: (a) => a.canViewActivityLogs },
  { key: 'backup', group: 'system', icon: Archive, tile: '#ff9500', labelKey: 'settings.nav.backup', descriptionKey: 'settings.backup.description', visible: adminOnly },
  { key: 'lan-share', group: 'system', icon: Wifi, tile: '#30b0c7', labelKey: 'settings.nav.lanShare', descriptionKey: 'lanShare.description', visible: always },
  { key: 'about', group: 'system', icon: Info, tile: '#8e8e93', labelKey: 'userMenu.about', descriptionKey: 'settings.about.description', visible: always },
]

export function visibleSettingsSections(access: SettingsAccess): SettingsSection[] {
  return SETTINGS_SECTIONS.filter((s) => s.visible(access))
}

// Old standalone pages now live in the settings center.
export const LEGACY_SETTINGS_ROUTES: Record<string, string> = {
  '/users': '/settings/users',
  '/subjects': '/settings/subjects',
  '/activity-logs': '/settings/activity-logs',
  '/about': '/settings/about',
}
