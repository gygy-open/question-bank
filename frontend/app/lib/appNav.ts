import type { Component } from 'vue'
import { BookOpenText, ClipboardCheck, FolderLock, GraduationCap, Images, Inbox, House, ListTree, SquareCheckBig, Tags, Users } from '@lucide/vue'

export interface AppNavItem {
  key: string
  to: string
  icon: Component
  /** i18n key; translate at render time (pages are kept alive). */
  labelKey: string
  /** Extra path prefixes that keep this item active (e.g. detail pages). */
  prefixes?: string[]
}

export interface AppNavGroup {
  key: string
  labelKey?: string
  /** 组头扩展槽位：目前支持在题库组头内嵌题库选择器。 */
  header?: 'subject-selector'
  items: AppNavItem[]
}

// Each destination appears exactly once; pages must not repeat sibling destinations.
export const APP_NAV: AppNavGroup[] = [
  {
    key: 'main',
    items: [
      { key: 'dashboard', to: '/', icon: House, labelKey: 'nav.dashboard' },
      { key: 'imports', to: '/imports', icon: Inbox, labelKey: 'nav.import', prefixes: ['/import/'] },
    ],
  },
  {
    key: 'bank',
    labelKey: 'nav.questionBank',
    header: 'subject-selector',
    items: [
      { key: 'questions', to: '/questions', icon: SquareCheckBig, labelKey: 'nav.questions' },
      { key: 'materials', to: '/materials', icon: BookOpenText, labelKey: 'nav.materials' },
      { key: 'media', to: '/media', icon: Images, labelKey: 'nav.media' },
      { key: 'knowledge-points', to: '/knowledge-points', icon: ListTree, labelKey: 'nav.knowledgePoints' },
      { key: 'tags', to: '/tags', icon: Tags, labelKey: 'nav.tags' },
    ],
  },
  {
    key: 'compositions',
    labelKey: 'nav.compositionWorkbench',
    items: [
      { key: 'my-compositions', to: '/compositions/me', icon: FolderLock, labelKey: 'nav.myCompositions' },
      { key: 'shared-with-me', to: '/compositions/shared-with-me', icon: Users, labelKey: 'nav.sharedWithMe' },
    ],
  },
  {
    key: 'teaching',
    labelKey: 'nav.assessmentInsights',
    items: [
      { key: 'rosters', to: '/rosters', icon: GraduationCap, labelKey: 'nav.rosters' },
      { key: 'assessments', to: '/assessments', icon: ClipboardCheck, labelKey: 'nav.assessments' },
    ],
  },
]

export function isNavItemActive(item: AppNavItem, path: string): boolean {
  if (item.to === '/') return path === '/'
  if (path === item.to || path.startsWith(`${item.to}/`)) return true
  return (item.prefixes ?? []).some((p) => path.startsWith(p))
}
