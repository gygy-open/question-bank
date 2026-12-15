from typing import List, Optional

from pydantic import BaseModel


class DashboardOverview(BaseModel):
    total_questions: int
    new_questions_7d: int
    published: int
    pending: int
    stimuli: int
    compositions: int
    knowledge_points: int
    tags: int


class CountItem(BaseModel):
    key: str
    count: int


class DashboardDistribution(BaseModel):
    q_type: List[CountItem]
    status: List[CountItem]
    difficulty: List[CountItem]
    visibility: List[CountItem]


class KnowledgePointCount(BaseModel):
    id: int
    name: str
    count: int


class DashboardKnowledgeCoverage(BaseModel):
    total: int
    covered: int
    top: List[KnowledgePointCount]
    uncovered: List[KnowledgePointCount]
    questions_without_kp: int
    questions_without_tag: int


class TrendPoint(BaseModel):
    date: str
    created: int
    total: int


class DashboardStats(BaseModel):
    subject_id: int
    overview: DashboardOverview
    distribution: DashboardDistribution
    knowledge_coverage: DashboardKnowledgeCoverage
    trend: List[TrendPoint]


class Contributor(BaseModel):
    user_id: int
    username: str
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    created: int
    reviewed: int


class DashboardContributors(BaseModel):
    subject_id: int
    days: int
    items: List[Contributor]


# --- 跨题库个人工作台首页 (/dashboard/home) ---


class HomeOverview(BaseModel):
    """首页顶部全局资产与个人近期产出汇总。"""

    total_questions: int
    new_questions_7d: int
    pending_review_questions: int
    actionable_imports: int
    compositions_total: int
    compositions_personal: int
    compositions_collab: int
    accessible_banks: int
    team_count: int
    has_any_syllabus: bool
    my_created_7d: int
    my_created_30d: int
    my_reviewed_30d: int
    my_finalized_30d: int


class HomeImportItem(BaseModel):
    """首页“继续工作”中需要用户关注的导入任务（待审核/暂停/失败）。"""

    id: int
    original_filename: str
    status: str
    paused_reason: Optional[str] = None
    subject_id: Optional[int] = None
    subject_name: Optional[str] = None
    updated_at: Optional[str] = None


class HomeCompositionItem(BaseModel):
    """首页“继续工作”中跨归属的最近编辑组稿。"""

    id: int
    title: str
    owner_type: str
    owner_id: int
    # 归属分类：me（个人）/ team（所属团队）/ shared（与我共享）
    owner_kind: str
    # 展示用归属名称（团队名或共享来源名；个人稿可为空）
    owner_label: Optional[str] = None
    updated_at: Optional[str] = None
    outdated_count: int = 0
    has_restricted_sources: bool = False


class HomeCompositionAlert(BaseModel):
    """存在原题待同步或受限节点的组稿提醒项。"""

    id: int
    title: str
    owner_type: str
    owner_id: int
    owner_kind: str
    owner_label: Optional[str] = None
    count: int = 0
    updated_at: Optional[str] = None


class HomeAttention(BaseModel):
    """首页需要关注的异常与同步提醒汇总。"""

    review_ready_imports: int
    paused_imports: int
    failed_imports: int
    outdated_compositions_total: int
    outdated_compositions: List[HomeCompositionAlert]
    restricted_compositions_total: int
    restricted_compositions: List[HomeCompositionAlert]


class HomeBankSummary(BaseModel):
    """“我的题库概览”单行摘要。"""

    id: int
    name: str
    slug: str
    icon: Optional[str] = None
    color: Optional[str] = None
    role: str
    can_review: bool
    total_questions: int
    new_questions_7d: int
    pending_questions: int
    knowledge_points_total: int
    knowledge_points_covered: int


class HomeCollabItem(BaseModel):
    """多人协作模式下的团队与共享动态条目。"""

    composition_id: int
    title: str
    owner_type: str
    owner_id: int
    owner_kind: str
    owner_label: Optional[str] = None
    actor_name: Optional[str] = None
    updated_at: Optional[str] = None


class DashboardHome(BaseModel):
    """跨题库个人首页完整响应。"""

    overview: HomeOverview
    has_collaboration: bool
    recent_imports: List[HomeImportItem]
    import_attention_total: int
    recent_compositions: List[HomeCompositionItem]
    attention: HomeAttention
    banks: List[HomeBankSummary]
    trend_scope: str
    trend: List[TrendPoint]
    collab_feed: List[HomeCollabItem]
