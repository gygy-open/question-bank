"""Dashboard 统计。所有题目口径与题库列表一致:学科内、未软删除、对当前用户可见。"""
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import and_, distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Permission, accessible_subject_ids, can, role_in_subject
from app.crud.crud_question import visible_questions_filter
from app.models.activity_log import ActivityLog
from app.models.composition import (
    Composition,
    CompositionGrant,
    CompositionNode,
    CompositionSource,
    CompositionVersion,
    NODE_TYPE_QUESTION,
    NODE_TYPE_QUESTION_GROUP,
    OwnerType,
)
from app.models.import_task import ImportTask, ImportTaskStatus
from app.models.subject import Subject
from app.models.team import Team
from app.services import composition_authz
from app.models.knowledge_point import KnowledgePoint
from app.models.question import (
    Question,
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
    question_knowledge_points,
    question_tags,
)
from app.models.stimulus import Stimulus
from app.models.tag import Tag
from app.models.user import User
from app.schemas.dashboard import (
    Contributor,
    CountItem,
    DashboardContributors,
    DashboardDistribution,
    DashboardHome,
    DashboardKnowledgeCoverage,
    DashboardOverview,
    DashboardStats,
    HomeAttention,
    HomeBankSummary,
    HomeCollabItem,
    HomeCompositionAlert,
    HomeCompositionItem,
    HomeImportItem,
    HomeOverview,
    KnowledgePointCount,
    TrendPoint,
)

TREND_DAYS = 30
TOP_KP_LIMIT = 10
UNCOVERED_KP_LIMIT = 10
CONTRIBUTOR_LIMIT = 10
HOME_RECENT_LIMIT = 5


def _question_scope(subject_id: int, viewer: User) -> Any:
    return and_(
        Question.subject_id == subject_id,
        Question.deleted_at.is_(None),
        visible_questions_filter(viewer),
    )


async def _count(db: AsyncSession, stmt: Any) -> int:
    return int((await db.scalar(stmt)) or 0)


async def _group_counts(db: AsyncSession, column: Any, scope: Any) -> Dict[Any, int]:
    rows = await db.execute(
        select(column, func.count(Question.id)).where(scope).group_by(column)
    )
    return {key: int(n) for key, n in rows.all()}


def _enum_value(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value)


def _ordered(counts: Dict[Any, int], keys: List[str]) -> List[CountItem]:
    normalized: Dict[str, int] = {}
    for k, n in counts.items():
        if k is None:
            continue
        key = _enum_value(k)
        normalized[key] = normalized.get(key, 0) + n
    items = [CountItem(key=k, count=normalized.pop(k, 0)) for k in keys]
    items.extend(CountItem(key=k, count=n) for k, n in sorted(normalized.items()))
    return items


async def _overview(db: AsyncSession, subject_id: int, viewer: User, scope: Any, now: datetime) -> DashboardOverview:
    q_count = select(func.count(Question.id)).where(scope)
    status_counts = await _group_counts(db, Question.status, scope)

    stimulus_scope = and_(
        Stimulus.subject_id == subject_id,
        Stimulus.deleted_at.is_(None),
    )
    if not viewer.is_superuser:
        stimulus_scope = and_(
            stimulus_scope,
            or_(
                Stimulus.visibility == QuestionVisibility.PUBLIC.value,
                Stimulus.created_by == viewer.id,
            ),
        )

    # 按主题库统计当前用户有权限访问的未删除组稿(与升级前口径一致)。
    candidate_comps = (
        await db.execute(
            select(Composition).where(
                Composition.default_subject_id == subject_id,
                Composition.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    visible_comp_count = 0
    for comp in candidate_comps:
        if viewer.is_superuser:
            # 超管列表不扩大到他人的个人组稿
            if comp.owner_type == OwnerType.USER.value and comp.owner_id != viewer.id:
                continue
            visible_comp_count += 1
        elif await composition_authz.composition_role(db, viewer, comp) is not None:
            visible_comp_count += 1

    return DashboardOverview(
        total_questions=await _count(db, q_count),
        new_questions_7d=await _count(db, q_count.where(Question.created_at >= now - timedelta(days=7))),
        published=status_counts.get(QuestionStatus.PUBLISHED.value, 0),
        pending=status_counts.get(QuestionStatus.PENDING.value, 0),
        stimuli=await _count(db, select(func.count(Stimulus.id)).where(stimulus_scope)),
        compositions=visible_comp_count,
        knowledge_points=await _count(
            db, select(func.count(KnowledgePoint.id)).where(KnowledgePoint.subject_id == subject_id)
        ),
        tags=await _count(db, select(func.count(Tag.id)).where(Tag.subject_id == subject_id)),
    )


async def _distribution(db: AsyncSession, scope: Any) -> DashboardDistribution:
    return DashboardDistribution(
        q_type=_ordered(await _group_counts(db, Question.q_type, scope), [t.value for t in QuestionType]),
        status=_ordered(await _group_counts(db, Question.status, scope), [s.value for s in QuestionStatus]),
        difficulty=_ordered(
            {str(k): n for k, n in (await _group_counts(db, Question.difficulty, scope)).items() if k is not None},
            [str(i) for i in range(1, 6)],
        ),
        visibility=_ordered(
            await _group_counts(db, Question.visibility, scope), [v.value for v in QuestionVisibility]
        ),
    )


async def _knowledge_coverage(db: AsyncSession, subject_id: int, scope: Any) -> DashboardKnowledgeCoverage:
    qkp = question_knowledge_points
    visible_links = (
        select(qkp.c.knowledge_point_id, func.count(distinct(Question.id)).label("n"))
        .join(Question, Question.id == qkp.c.question_id)
        .where(scope)
        .group_by(qkp.c.knowledge_point_id)
        .subquery()
    )
    count_col = func.coalesce(visible_links.c.n, 0)
    base = (
        select(KnowledgePoint.id, KnowledgePoint.name, count_col.label("n"))
        .outerjoin(visible_links, visible_links.c.knowledge_point_id == KnowledgePoint.id)
        .where(KnowledgePoint.subject_id == subject_id)
    )

    total = await _count(db, select(func.count(KnowledgePoint.id)).where(KnowledgePoint.subject_id == subject_id))
    covered = await _count(db, select(func.count()).select_from(visible_links))
    top_rows = await db.execute(
        base.where(count_col > 0).order_by(count_col.desc(), KnowledgePoint.id).limit(TOP_KP_LIMIT)
    )
    uncovered_rows = await db.execute(
        base.where(count_col == 0).order_by(KnowledgePoint.id).limit(UNCOVERED_KP_LIMIT)
    )

    q_count = select(func.count(Question.id)).where(scope)
    without_kp = await _count(
        db, q_count.where(~select(qkp.c.question_id).where(qkp.c.question_id == Question.id).exists())
    )
    without_tag = await _count(
        db,
        q_count.where(
            ~select(question_tags.c.question_id).where(question_tags.c.question_id == Question.id).exists()
        ),
    )

    return DashboardKnowledgeCoverage(
        total=total,
        covered=covered,
        top=[KnowledgePointCount(id=i, name=name, count=int(n)) for i, name, n in top_rows.all()],
        uncovered=[KnowledgePointCount(id=i, name=name, count=0) for i, name, _ in uncovered_rows.all()],
        questions_without_kp=without_kp,
        questions_without_tag=without_tag,
    )


def _as_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


async def _trend(db: AsyncSession, scope: Any, now: datetime) -> List[TrendPoint]:
    today = now.date()
    start_day = today - timedelta(days=TREND_DAYS - 1)
    start = datetime.combine(start_day, datetime.min.time())

    baseline = await _count(db, select(func.count(Question.id)).where(scope, Question.created_at < start))
    day_col = func.date(Question.created_at)
    rows = await db.execute(
        select(day_col, func.count(Question.id))
        .where(scope, Question.created_at >= start)
        .group_by(day_col)
    )
    per_day: Dict[date, int] = {}
    for day, n in rows.all():
        d = _as_date(day)
        if d is not None:
            per_day[d] = per_day.get(d, 0) + int(n)

    points: List[TrendPoint] = []
    running = baseline
    for i in range(TREND_DAYS):
        d = start_day + timedelta(days=i)
        created = per_day.get(d, 0)
        running += created
        points.append(TrendPoint(date=d.isoformat(), created=created, total=running))
    return points


async def get_dashboard_stats(db: AsyncSession, *, subject_id: int, viewer: User) -> DashboardStats:
    now = datetime.utcnow()
    scope = _question_scope(subject_id, viewer)
    return DashboardStats(
        subject_id=subject_id,
        overview=await _overview(db, subject_id, viewer, scope, now),
        distribution=await _distribution(db, scope),
        knowledge_coverage=await _knowledge_coverage(db, subject_id, scope),
        trend=await _trend(db, scope, now),
    )


async def get_contributors(
    db: AsyncSession, *, subject_id: int, viewer: User, days: int
) -> DashboardContributors:
    since = datetime.utcnow() - timedelta(days=days)
    scope = _question_scope(subject_id, viewer)

    created_rows = await db.execute(
        select(Question.created_by, func.count(Question.id))
        .where(scope, Question.created_by.is_not(None), Question.created_at >= since)
        .group_by(Question.created_by)
    )
    reviewed_rows = await db.execute(
        select(ActivityLog.user_id, func.count(ActivityLog.id))
        .join(Question, Question.id == ActivityLog.resource_id)
        .where(
            scope,
            ActivityLog.action == "review",
            ActivityLog.resource_type == "question",
            ActivityLog.user_id.is_not(None),
            ActivityLog.created_at >= since,
        )
        .group_by(ActivityLog.user_id)
    )

    stats: Dict[int, Dict[str, int]] = {}
    for uid, n in created_rows.all():
        stats.setdefault(uid, {"created": 0, "reviewed": 0})["created"] = int(n)
    for uid, n in reviewed_rows.all():
        stats.setdefault(uid, {"created": 0, "reviewed": 0})["reviewed"] = int(n)

    items: List[Contributor] = []
    if stats:
        users = (await db.execute(select(User).where(User.id.in_(stats.keys())))).scalars().all()
        for u in users:
            s = stats[u.id]
            items.append(
                Contributor(
                    user_id=u.id,
                    username=u.username,
                    full_name=u.full_name,
                    avatar_url=u.avatar_url,
                    created=s["created"],
                    reviewed=s["reviewed"],
                )
            )
    items.sort(key=lambda c: (-(c.created + c.reviewed), -c.created, c.user_id))
    return DashboardContributors(subject_id=subject_id, days=days, items=items[:CONTRIBUTOR_LIMIT])


# --- 跨题库个人工作台首页 (/dashboard/home) ---


def _iso(dt: Optional[datetime]) -> Optional[str]:
    """将 datetime 统一序列化为 ISO 字符串，空值返回 None。"""
    return dt.isoformat() if dt is not None else None


def _empty_trend(now: datetime) -> List[TrendPoint]:
    """用户暂无任何可访问题库时，返回 30 天全零趋势序列以保持图表结构稳定。"""
    today = now.date()
    start_day = today - timedelta(days=TREND_DAYS - 1)
    return [
        TrendPoint(date=(start_day + timedelta(days=i)).isoformat(), created=0, total=0)
        for i in range(TREND_DAYS)
    ]


async def _load_home_banks(
    db: AsyncSession,
    *,
    viewer: User,
    subjects: List[Subject],
    now: datetime,
) -> tuple[List[HomeBankSummary], int, int, int, bool]:
    """批量聚合当前用户全部可访问题库的题量、待审数与知识点覆盖率。

    返回：(分库摘要列表, 总题数, 近7天新增题数, 待我审核题数, 是否存在大纲数据)。
    """
    if not subjects:
        return [], 0, 0, 0, False

    subject_ids = [s.id for s in subjects]
    all_q_scope = and_(
        Question.subject_id.in_(subject_ids),
        Question.deleted_at.is_(None),
        visible_questions_filter(viewer),
    )
    since_7d = now - timedelta(days=7)

    # 1. 按题库批量统计总题数、近7天新增、待审核题数
    total_rows = await db.execute(
        select(Question.subject_id, func.count(Question.id))
        .where(all_q_scope)
        .group_by(Question.subject_id)
    )
    total_by_bank: Dict[int, int] = {int(sid): int(n) for sid, n in total_rows.all()}

    new_7d_rows = await db.execute(
        select(Question.subject_id, func.count(Question.id))
        .where(all_q_scope, Question.created_at >= since_7d)
        .group_by(Question.subject_id)
    )
    new_7d_by_bank: Dict[int, int] = {int(sid): int(n) for sid, n in new_7d_rows.all()}

    pending_rows = await db.execute(
        select(Question.subject_id, func.count(Question.id))
        .where(all_q_scope, Question.status == QuestionStatus.PENDING.value)
        .group_by(Question.subject_id)
    )
    pending_by_bank: Dict[int, int] = {int(sid): int(n) for sid, n in pending_rows.all()}

    # 2. 按题库批量统计知识点总数与已覆盖知识点数
    kp_total_rows = await db.execute(
        select(KnowledgePoint.subject_id, func.count(KnowledgePoint.id))
        .where(KnowledgePoint.subject_id.in_(subject_ids))
        .group_by(KnowledgePoint.subject_id)
    )
    kp_total_by_bank: Dict[int, int] = {int(sid): int(n) for sid, n in kp_total_rows.all()}

    qkp = question_knowledge_points
    kp_covered_rows = await db.execute(
        select(KnowledgePoint.subject_id, func.count(distinct(qkp.c.knowledge_point_id)))
        .join(qkp, qkp.c.knowledge_point_id == KnowledgePoint.id)
        .join(Question, Question.id == qkp.c.question_id)
        .where(KnowledgePoint.subject_id.in_(subject_ids), all_q_scope)
        .group_by(KnowledgePoint.subject_id)
    )
    kp_covered_by_bank: Dict[int, int] = {int(sid): int(n) for sid, n in kp_covered_rows.all()}

    # 3. 判定是否跨库存在任意知识点或标签（用于跨库新手引导）
    has_any_syllabus = sum(kp_total_by_bank.values()) > 0
    if not has_any_syllabus:
        tag_exists = await db.scalar(
            select(Tag.id).where(Tag.subject_id.in_(subject_ids)).limit(1)
        )
        has_any_syllabus = tag_exists is not None

    banks: List[HomeBankSummary] = []
    pending_review_questions = 0
    for s in subjects:
        if viewer.is_superuser:
            role_str = "admin"
        else:
            role_enum = role_in_subject(viewer, s.id)
            role_str = role_enum.value if role_enum is not None else "viewer"
        can_review = can(viewer, Permission.EDIT_QUESTION, subject_id=s.id)
        bank_pending = pending_by_bank.get(s.id, 0)
        # 仅将当前用户具备审题权限题库中的待审题计入“待我处理”，避免只读题库产生无效待办
        if can_review:
            pending_review_questions += bank_pending

        banks.append(
            HomeBankSummary(
                id=s.id,
                name=s.name,
                slug=s.slug,
                icon=s.icon,
                color=s.color,
                role=role_str,
                can_review=can_review,
                total_questions=total_by_bank.get(s.id, 0),
                new_questions_7d=new_7d_by_bank.get(s.id, 0),
                pending_questions=bank_pending,
                knowledge_points_total=kp_total_by_bank.get(s.id, 0),
                knowledge_points_covered=kp_covered_by_bank.get(s.id, 0),
            )
        )

    total_questions = sum(total_by_bank.values())
    new_questions_7d = sum(new_7d_by_bank.values())
    return banks, total_questions, new_questions_7d, pending_review_questions, has_any_syllabus


async def _load_home_compositions(
    db: AsyncSession,
    *,
    viewer: User,
    accessible_bank_ids: set[int],
) -> tuple[
    int,
    int,
    int,
    List[HomeCompositionItem],
    int,
    List[HomeCompositionAlert],
    int,
    List[HomeCompositionAlert],
    List[HomeCollabItem],
]:
    """加载当前用户跨全部归属（个人/团队/与我共享）的组稿汇总、最近列表、待同步/受限提醒与协作动态。"""
    team_roles = await composition_authz.user_team_roles(db, viewer)
    user_team_ids = set(team_roles.keys())

    # 超管在团队视图中可访问全部未删除团队，但绝不扩大到他人个人组稿
    if viewer.is_superuser:
        team_rows = (
            await db.execute(select(Team).where(Team.deleted_at.is_(None)))
        ).scalars().all()
    elif user_team_ids:
        team_rows = (
            await db.execute(
                select(Team).where(Team.id.in_(user_team_ids), Team.deleted_at.is_(None))
            )
        ).scalars().all()
    else:
        team_rows = []

    visible_team_ids = {int(t.id) for t in team_rows}
    team_name_map: Dict[int, str] = {int(t.id): t.name for t in team_rows}
    team_count = len(visible_team_ids)

    # 查询通过直接协作者授权或团队授权可见的组稿 ID
    grant_conds = [
        and_(
            CompositionGrant.principal_type == OwnerType.USER.value,
            CompositionGrant.principal_id == viewer.id,
        )
    ]
    if visible_team_ids:
        grant_conds.append(
            and_(
                CompositionGrant.principal_type == OwnerType.TEAM.value,
                CompositionGrant.principal_id.in_(visible_team_ids),
            )
        )
    granted_ids = set(
        (
            await db.execute(select(CompositionGrant.composition_id).where(or_(*grant_conds)))
        ).scalars().all()
    )

    # 组合可见组稿过滤条件（与组稿列表口径保持一致）
    comp_conds = [
        and_(
            Composition.owner_type == OwnerType.USER.value,
            Composition.owner_id == viewer.id,
        )
    ]
    if visible_team_ids:
        comp_conds.append(
            and_(
                Composition.owner_type == OwnerType.TEAM.value,
                Composition.owner_id.in_(visible_team_ids),
            )
        )
    if granted_ids:
        comp_conds.append(Composition.id.in_(granted_ids))

    comps = (
        await db.execute(
            select(Composition)
            .where(Composition.deleted_at.is_(None), or_(*comp_conds))
            .order_by(Composition.updated_at.desc(), Composition.id.desc())
        )
    ).scalars().all()

    if not comps:
        return team_count, 0, 0, [], 0, [], 0, [], []

    comp_ids = [int(c.id) for c in comps]

    # 补充共享来源名称（非本人个人稿的 owner 用户名、非所属团队的团队名）及更新者姓名
    extra_user_ids: set[int] = set()
    extra_team_ids: set[int] = set()
    for c in comps:
        if c.owner_type == OwnerType.USER.value and c.owner_id != viewer.id:
            extra_user_ids.add(int(c.owner_id))
        elif c.owner_type == OwnerType.TEAM.value and c.owner_id not in team_name_map:
            extra_team_ids.add(int(c.owner_id))
        if c.updated_by is not None:
            extra_user_ids.add(int(c.updated_by))
        elif c.created_by is not None:
            extra_user_ids.add(int(c.created_by))

    user_name_map: Dict[int, str] = {}
    if extra_user_ids:
        u_rows = (
            await db.execute(select(User).where(User.id.in_(extra_user_ids)))
        ).scalars().all()
        user_name_map = {int(u.id): (u.full_name or u.username) for u in u_rows}

    if extra_team_ids:
        et_rows = (
            await db.execute(select(Team).where(Team.id.in_(extra_team_ids)))
        ).scalars().all()
        for t in et_rows:
            team_name_map[int(t.id)] = t.name

    # 批量检测草稿节点中原题/材料是否有新版本待同步
    outdated_by_comp: Dict[int, int] = {}
    q_outdated_rows = await db.execute(
        select(CompositionNode.composition_id, func.count(CompositionNode.id))
        .join(Question, Question.id == CompositionNode.question_id)
        .where(
            CompositionNode.composition_id.in_(comp_ids),
            CompositionNode.node_type == NODE_TYPE_QUESTION,
            Question.deleted_at.is_(None),
            Question.content_revision > CompositionNode.question_revision,
        )
        .group_by(CompositionNode.composition_id)
    )
    for cid, n in q_outdated_rows.all():
        outdated_by_comp[int(cid)] = outdated_by_comp.get(int(cid), 0) + int(n)

    s_outdated_rows = await db.execute(
        select(CompositionNode.composition_id, func.count(CompositionNode.id))
        .join(Stimulus, Stimulus.id == CompositionNode.stimulus_id)
        .where(
            CompositionNode.composition_id.in_(comp_ids),
            CompositionNode.node_type == NODE_TYPE_QUESTION_GROUP,
            Stimulus.deleted_at.is_(None),
            CompositionNode.stimulus_revision.is_not(None),
            Stimulus.content_revision > CompositionNode.stimulus_revision,
        )
        .group_by(CompositionNode.composition_id)
    )
    for cid, n in s_outdated_rows.all():
        outdated_by_comp[int(cid)] = outdated_by_comp.get(int(cid), 0) + int(n)

    # 批量检测草稿节点中是否存在对当前用户受限（脱敏）的来源
    restricted_nodes_by_comp: Dict[int, set[str]] = {}
    if not viewer.is_superuser:
        src_rows = (
            await db.execute(
                select(
                    CompositionSource.composition_id,
                    CompositionSource.holder_id,
                    CompositionSource.subject_id,
                    CompositionSource.is_restricted,
                    CompositionSource.restricted_to_user_id,
                ).where(
                    CompositionSource.composition_id.in_(comp_ids),
                    CompositionSource.holder_type == "node",
                )
            )
        ).all()
        for cid, holder_id, src_sid, is_res, res_uid in src_rows:
            readable = composition_authz.is_fact_readable_by_user(
                viewer.id,
                viewer.is_superuser,
                accessible_bank_ids,
                subject_id=int(src_sid),
                is_restricted=bool(is_res),
                restricted_to_user_id=int(res_uid) if res_uid is not None else None,
            )
            if not readable:
                restricted_nodes_by_comp.setdefault(int(cid), set()).add(str(holder_id))

    def _classify(comp: Composition) -> tuple[str, Optional[str]]:
        if comp.owner_type == OwnerType.USER.value and comp.owner_id == viewer.id:
            return "me", None
        if comp.owner_type == OwnerType.TEAM.value and int(comp.owner_id) in visible_team_ids:
            return "team", team_name_map.get(int(comp.owner_id))
        if comp.owner_type == OwnerType.TEAM.value:
            return "shared", team_name_map.get(int(comp.owner_id))
        return "shared", user_name_map.get(int(comp.owner_id))

    personal_count = 0
    collab_count = 0
    recent_items: List[HomeCompositionItem] = []
    outdated_alerts: List[HomeCompositionAlert] = []
    restricted_alerts: List[HomeCompositionAlert] = []
    collab_feed: List[HomeCollabItem] = []

    for comp in comps:
        cid = int(comp.id)
        owner_kind, owner_label = _classify(comp)
        if owner_kind == "me":
            personal_count += 1
        else:
            collab_count += 1

        outdated_n = outdated_by_comp.get(cid, 0)
        restricted_n = len(restricted_nodes_by_comp.get(cid, set()))
        updated_iso = _iso(comp.updated_at or comp.created_at)

        if len(recent_items) < HOME_RECENT_LIMIT:
            recent_items.append(
                HomeCompositionItem(
                    id=cid,
                    title=comp.title,
                    owner_type=comp.owner_type,
                    owner_id=int(comp.owner_id),
                    owner_kind=owner_kind,
                    owner_label=owner_label,
                    updated_at=updated_iso,
                    outdated_count=outdated_n,
                    has_restricted_sources=restricted_n > 0,
                )
            )

        if outdated_n > 0:
            outdated_alerts.append(
                HomeCompositionAlert(
                    id=cid,
                    title=comp.title,
                    owner_type=comp.owner_type,
                    owner_id=int(comp.owner_id),
                    owner_kind=owner_kind,
                    owner_label=owner_label,
                    count=outdated_n,
                    updated_at=updated_iso,
                )
            )

        if restricted_n > 0:
            restricted_alerts.append(
                HomeCompositionAlert(
                    id=cid,
                    title=comp.title,
                    owner_type=comp.owner_type,
                    owner_id=int(comp.owner_id),
                    owner_kind=owner_kind,
                    owner_label=owner_label,
                    count=restricted_n,
                    updated_at=updated_iso,
                )
            )

        # 协作动态：仅收录团队稿或与我共享的稿件
        if owner_kind != "me" and len(collab_feed) < HOME_RECENT_LIMIT:
            actor_id = comp.updated_by if comp.updated_by is not None else comp.created_by
            collab_feed.append(
                HomeCollabItem(
                    composition_id=cid,
                    title=comp.title,
                    owner_type=comp.owner_type,
                    owner_id=int(comp.owner_id),
                    owner_kind=owner_kind,
                    owner_label=owner_label,
                    actor_name=user_name_map.get(int(actor_id)) if actor_id is not None else None,
                    updated_at=updated_iso,
                )
            )

    return (
        team_count,
        personal_count,
        collab_count,
        recent_items,
        len(outdated_alerts),
        outdated_alerts[:HOME_RECENT_LIMIT],
        len(restricted_alerts),
        restricted_alerts[:HOME_RECENT_LIMIT],
        collab_feed,
    )


async def _load_home_imports(
    db: AsyncSession,
    *,
    viewer: User,
    subject_name_map: Dict[int, str],
) -> tuple[List[HomeImportItem], int, int, int]:
    """加载当前用户跨题库待处理的导入任务（待审核/暂停/失败）。"""
    attention_statuses = (
        ImportTaskStatus.REVIEW_READY,
        ImportTaskStatus.PAUSED,
        ImportTaskStatus.FAILED,
    )
    status_rows = await db.execute(
        select(ImportTask.status, func.count(ImportTask.id))
        .where(ImportTask.user_id == viewer.id, ImportTask.status.in_(attention_statuses))
        .group_by(ImportTask.status)
    )
    counts: Dict[str, int] = {_enum_value(st): int(n) for st, n in status_rows.all()}
    review_ready = counts.get(ImportTaskStatus.REVIEW_READY.value, 0)
    paused = counts.get(ImportTaskStatus.PAUSED.value, 0)
    failed = counts.get(ImportTaskStatus.FAILED.value, 0)

    tasks = (
        await db.execute(
            select(ImportTask)
            .where(ImportTask.user_id == viewer.id, ImportTask.status.in_(attention_statuses))
            .order_by(ImportTask.updated_at.desc(), ImportTask.id.desc())
            .limit(HOME_RECENT_LIMIT)
        )
    ).scalars().all()

    # 若历史导入任务关联的题库不在当前可访问集合中，补查名称用于展示
    missing_sids = {
        int(t.subject_id)
        for t in tasks
        if t.subject_id is not None and int(t.subject_id) not in subject_name_map
    }
    extra_names: Dict[int, str] = {}
    if missing_sids:
        s_rows = (
            await db.execute(select(Subject).where(Subject.id.in_(missing_sids)))
        ).scalars().all()
        extra_names = {int(s.id): s.name for s in s_rows}

    items: List[HomeImportItem] = []
    for t in tasks:
        sid = int(t.subject_id) if t.subject_id is not None else None
        sname = (
            subject_name_map.get(sid) or extra_names.get(sid)
            if sid is not None
            else None
        )
        items.append(
            HomeImportItem(
                id=int(t.id),
                original_filename=t.original_filename,
                status=_enum_value(t.status),
                paused_reason=t.paused_reason,
                subject_id=sid,
                subject_name=sname,
                updated_at=_iso(t.updated_at or t.created_at),
            )
        )

    return items, review_ready, paused, failed


async def get_dashboard_home(
    db: AsyncSession,
    *,
    viewer: User,
    trend_scope: str = "all",
) -> DashboardHome:
    """获取跨题库个人工作台首页数据（不依赖当前选中的题库，0 题库用户也可正常访问）。"""
    now = datetime.utcnow()
    normalized_scope = "mine" if trend_scope == "mine" else "all"

    # 1. 查询当前用户可访问的全部题库
    raw_ids = accessible_subject_ids(viewer)
    if raw_ids is None:
        subjects = (
            await db.execute(select(Subject).order_by(Subject.id.asc()))
        ).scalars().all()
    elif raw_ids:
        subjects = (
            await db.execute(
                select(Subject).where(Subject.id.in_(raw_ids)).order_by(Subject.id.asc())
            )
        ).scalars().all()
    else:
        subjects = []

    subject_ids = [int(s.id) for s in subjects]
    subject_id_set = set(subject_ids)
    subject_name_map = {int(s.id): s.name for s in subjects}

    # 2. 题库维度聚合
    (
        banks,
        total_questions,
        new_questions_7d,
        pending_review_questions,
        has_any_syllabus,
    ) = await _load_home_banks(db, viewer=viewer, subjects=subjects, now=now)

    # 3. 个人近期产出 + 30天趋势
    since_7d = now - timedelta(days=7)
    since_30d = now - timedelta(days=30)
    if subject_ids:
        all_q_scope = and_(
            Question.subject_id.in_(subject_ids),
            Question.deleted_at.is_(None),
            visible_questions_filter(viewer),
        )
        my_created_7d = await _count(
            db,
            select(func.count(Question.id)).where(
                all_q_scope, Question.created_by == viewer.id, Question.created_at >= since_7d
            ),
        )
        my_created_30d = await _count(
            db,
            select(func.count(Question.id)).where(
                all_q_scope, Question.created_by == viewer.id, Question.created_at >= since_30d
            ),
        )
        my_reviewed_30d = await _count(
            db,
            select(func.count(ActivityLog.id))
            .join(Question, Question.id == ActivityLog.resource_id)
            .where(
                all_q_scope,
                ActivityLog.action == "review",
                ActivityLog.resource_type == "question",
                ActivityLog.user_id == viewer.id,
                ActivityLog.created_at >= since_30d,
            ),
        )
        trend_filter = (
            and_(all_q_scope, Question.created_by == viewer.id)
            if normalized_scope == "mine"
            else all_q_scope
        )
        trend = await _trend(db, trend_filter, now)
    else:
        my_created_7d = 0
        my_created_30d = 0
        my_reviewed_30d = 0
        trend = _empty_trend(now)

    my_finalized_30d = await _count(
        db,
        select(func.count(CompositionVersion.id)).where(
            CompositionVersion.finalized_by == viewer.id,
            CompositionVersion.finalized_at >= since_30d,
        ),
    )

    # 4. 跨归属组稿与提醒
    (
        team_count,
        compositions_personal,
        compositions_collab,
        recent_compositions,
        outdated_total,
        outdated_alerts,
        restricted_total,
        restricted_alerts,
        collab_feed,
    ) = await _load_home_compositions(
        db, viewer=viewer, accessible_bank_ids=subject_id_set
    )

    # 5. 跨题库待处理导入
    recent_imports, review_ready_imports, paused_imports, failed_imports = await _load_home_imports(
        db, viewer=viewer, subject_name_map=subject_name_map
    )
    actionable_imports = review_ready_imports + paused_imports + failed_imports

    # 与前端侧边栏单人模式降噪口径一致：存在团队或协作组稿时视为多人协作模式
    has_collaboration = team_count > 0 or compositions_collab > 0

    return DashboardHome(
        overview=HomeOverview(
            total_questions=total_questions,
            new_questions_7d=new_questions_7d,
            pending_review_questions=pending_review_questions,
            actionable_imports=actionable_imports,
            compositions_total=compositions_personal + compositions_collab,
            compositions_personal=compositions_personal,
            compositions_collab=compositions_collab,
            accessible_banks=len(subjects),
            team_count=team_count,
            has_any_syllabus=has_any_syllabus,
            my_created_7d=my_created_7d,
            my_created_30d=my_created_30d,
            my_reviewed_30d=my_reviewed_30d,
            my_finalized_30d=my_finalized_30d,
        ),
        has_collaboration=has_collaboration,
        recent_imports=recent_imports,
        import_attention_total=actionable_imports,
        recent_compositions=recent_compositions,
        attention=HomeAttention(
            review_ready_imports=review_ready_imports,
            paused_imports=paused_imports,
            failed_imports=failed_imports,
            outdated_compositions_total=outdated_total,
            outdated_compositions=outdated_alerts,
            restricted_compositions_total=restricted_total,
            restricted_compositions=restricted_alerts,
        ),
        banks=banks,
        trend_scope=normalized_scope,
        trend=trend,
        collab_feed=collab_feed if has_collaboration else [],
    )
