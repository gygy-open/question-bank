export interface DashboardCountItem {
  key: string
  count: number
}

export interface DashboardOverview {
  total_questions: number
  new_questions_7d: number
  published: number
  pending: number
  stimuli: number
  compositions: number
  knowledge_points: number
  tags: number
}

export interface DashboardDistribution {
  q_type: DashboardCountItem[]
  status: DashboardCountItem[]
  difficulty: DashboardCountItem[]
  visibility: DashboardCountItem[]
}

export interface DashboardKnowledgePointCount {
  id: number
  name: string
  count: number
}

export interface DashboardKnowledgeCoverage {
  total: number
  covered: number
  top: DashboardKnowledgePointCount[]
  uncovered: DashboardKnowledgePointCount[]
  questions_without_kp: number
  questions_without_tag: number
}

export interface DashboardTrendPoint {
  date: string
  created: number
  total: number
}

export interface DashboardStats {
  subject_id: number
  overview: DashboardOverview
  distribution: DashboardDistribution
  knowledge_coverage: DashboardKnowledgeCoverage
  trend: DashboardTrendPoint[]
}

export interface DashboardContributor {
  user_id: number
  username: string
  full_name: string | null
  avatar_url: string | null
  created: number
  reviewed: number
}

export interface DashboardContributors {
  subject_id: number
  days: number
  items: DashboardContributor[]
}

// --- 跨题库个人工作台首页 (/dashboard/home) ---

export interface HomeOverview {
  total_questions: number
  new_questions_7d: number
  pending_review_questions: number
  actionable_imports: number
  compositions_total: number
  compositions_personal: number
  compositions_collab: number
  accessible_banks: number
  team_count: number
  has_any_syllabus: boolean
  my_created_7d: number
  my_created_30d: number
  my_reviewed_30d: number
  my_finalized_30d: number
}

export interface HomeImportItem {
  id: number
  original_filename: string
  status: string
  paused_reason: string | null
  subject_id: number | null
  subject_name: string | null
  updated_at: string | null
}

export type HomeCompositionOwnerKind = 'me' | 'team' | 'shared'

export interface HomeCompositionItem {
  id: number
  title: string
  owner_type: string
  owner_id: number
  owner_kind: HomeCompositionOwnerKind
  owner_label: string | null
  updated_at: string | null
  outdated_count: number
  has_restricted_sources: boolean
}

export interface HomeCompositionAlert {
  id: number
  title: string
  owner_type: string
  owner_id: number
  owner_kind: HomeCompositionOwnerKind
  owner_label: string | null
  count: number
  updated_at: string | null
}

export interface HomeAttention {
  review_ready_imports: number
  paused_imports: number
  failed_imports: number
  outdated_compositions_total: number
  outdated_compositions: HomeCompositionAlert[]
  restricted_compositions_total: number
  restricted_compositions: HomeCompositionAlert[]
}

export interface HomeBankSummary {
  id: number
  name: string
  slug: string
  icon: string | null
  color: string | null
  role: string
  can_review: boolean
  total_questions: number
  new_questions_7d: number
  pending_questions: number
  knowledge_points_total: number
  knowledge_points_covered: number
}

export interface HomeCollabItem {
  composition_id: number
  title: string
  owner_type: string
  owner_id: number
  owner_kind: HomeCompositionOwnerKind
  owner_label: string | null
  actor_name: string | null
  updated_at: string | null
}

export type HomeTrendScope = 'all' | 'mine'

export interface DashboardHome {
  overview: HomeOverview
  has_collaboration: boolean
  recent_imports: HomeImportItem[]
  import_attention_total: number
  recent_compositions: HomeCompositionItem[]
  attention: HomeAttention
  banks: HomeBankSummary[]
  trend_scope: HomeTrendScope
  trend: DashboardTrendPoint[]
  collab_feed: HomeCollabItem[]
}
