import type { Component } from 'vue'
import { BookOpenText, FileQuestion, FolderLock, Images, Inbox, LayoutDashboard, ListTree, Tags, Users } from '@lucide/vue'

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
  items: AppNavItem[]
}

// Each destination appears exactly once; pages must not repeat sibling destinations.
export const APP_NAV: AppNavGroup[] = [
  {
    key: 'main',
    items: [
      { key: 'dashboard', to: '/', icon: LayoutDashboard, labelKey: 'nav.dashboard' },
      { key: 'imports', to: '/imports', icon: Inbox, labelKey: 'nav.import', prefixes: ['/import/'] },
    ],
  },
  {
    key: 'library',
    labelKey: 'nav.library',
    items: [
      { key: 'questions', to: '/questions', icon: FileQuestion, labelKey: 'nav.questions' },
      { key: 'materials', to: '/materials', icon: BookOpenText, labelKey: 'nav.materials' },
      { key: 'media', to: '/media', icon: Images, labelKey: 'nav.media' },
    ],
  },
  {
    key: 'compositions',
    labelKey: 'nav.compositionWorkbench',
    items: [
      { key: 'shared', to: '/compositions/shared', icon: Users, labelKey: 'nav.sharedSpace' },
      { key: 'personal', to: '/compositions/personal', icon: FolderLock, labelKey: 'nav.personalSpace' },
    ],
  },
  {
    key: 'syllabus',
    labelKey: 'nav.syllabus',
    items: [
      { key: 'knowledge-points', to: '/knowledge-points', icon: ListTree, labelKey: 'nav.knowledgePoints' },
      { key: 'tags', to: '/tags', icon: Tags, labelKey: 'nav.tags' },
    ],
  },
]

export function isNavItemActive(item: AppNavItem, path: string): boolean {
  if (item.to === '/') return path === '/'
  if (path === item.to || path.startsWith(`${item.to}/`)) return true
  return (item.prefixes ?? []).some((p) => path.startsWith(p))
}
