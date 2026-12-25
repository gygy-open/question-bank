"""根据薄弱题与错题一键生成巩固 / 变式组稿草稿。"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, false, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.errors import Invalid, NotFound
from app.crud import crud_assessment
from app.models.assessment import (
    OwnerRef,
)
from app.models.question import (
    Question,
    QuestionVisibility,
    question_knowledge_points,
)
from app.models.user import User
from app.services import (
    assessment_common,
    assessment_statistics,
    composition_authz,
    learning_service,
)

# region 公开方法

async def generate_remedial_composition(
    ctx: Any,
    *,
    owner: OwnerRef,
    session_id: Optional[int] = None,
    student_id: Optional[int] = None,
    group_label: Optional[str] = None,
    ungrouped: bool = False,
    title: Optional[str] = None,
    max_questions: int = 10,
    score_rate_threshold: Decimal = Decimal("0.8"),
    knowledge_point_ids: Optional[List[int]] = None,
    include_variants: bool = True,
    include_originals: Optional[bool] = None,
) -> Dict[str, Any]:
    """根据场次(可限定某个班级)薄弱点或学生错题本 + 个人学情,一键生成巩固/变式组稿草稿。

    候选来源:
    - 场次:单题得分率低于阈值的薄弱题(group_label / ungrouped 时只看该班);
    - 学生:错题本中 active / practicing 的原题 + 个人学情中得分率低于阈值的薄弱知识点
      (作文这类不适合重做原题的条目,由知识点补充同类题)。
    配题优先级:
    1. 若 include_originals=True, 先纳入目标原薄弱/错题;
    2. 若 include_variants=True, 优先从 question_relations 中拉取关联变式/派生题;
    3. 仍未满 max_questions 时, 按涉及的知识点从查看者全部可读题库中补充题目;
    4. 若上述变式与补充题均为空, 自动回退纳入原薄弱题, 确保只要存在薄弱题即可产出有效草稿。
    落点(docs/specs/teaching-loop.md §7.9):默认生成到任务 / 学生所属空间;操作人在该团队无写权限时回落个人空间。
    """
    from app import capabilities
    from app.capabilities import compositions as composition_caps
    from app.core.api_errors import ApiError
    from app.crud.crud_question import visible_questions_filter
    from app.models.composition import OwnerType
    from app.models.question_relation import QuestionRelation
    from app.services.composition_authoring import build_nodes

    db: AsyncSession = ctx.db
    actor: User = ctx.actor

    if (session_id is None) == (student_id is None):
        raise Invalid("必须且只能指定 session_id 或 student_id 之一")

    weak_question_ids: List[int] = []
    target_kp_ids: List[int] = list(dict.fromkeys(knowledge_point_ids or []))
    default_title: str

    if session_id is not None:
        session = await crud_assessment.assessment.get_gradebook_session(
            db, session_id=session_id, owner=owner
        )
        if session is None:
            raise NotFound("Assessment session not found")
        default_title = (
            f"{session.name} · {group_label} · 巩固练习"
            if group_label
            else f"{session.name} · 巩固练习"
        )

        items, graded_by_item, _ = assessment_statistics.collect_session_item_scores(
            session,
            assessment_common.filter_participations(
                session.participations, group_label=group_label, ungrouped=ungrouped
            ),
        )
        # 按单题得分率升序挑选低于阈值的薄弱题;显式指定了知识点时只看相关条目(若无则直接按知识点抽题)
        kps_by_item = (
            await assessment_common.knowledge_points_by_item(
                db, [(item.id, item.source_question_id) for item in items]
            )
            if target_kp_ids
            else {}
        )
        scored_weak: List[Tuple[Decimal, int]] = []
        for item in items:
            if item.source_question_id is None:
                continue
            if target_kp_ids and not any(
                kp.id in target_kp_ids for kp in kps_by_item.get(item.id, [])
            ):
                continue
            scores = graded_by_item[item.id]
            if not scores or item.max_score <= 0:
                continue
            rate = sum(scores, Decimal("0")) / (item.max_score * Decimal(len(scores)))
            if rate < score_rate_threshold:
                scored_weak.append((rate, item.source_question_id))
        scored_weak.sort(key=lambda pair: (pair[0], pair[1]))
        weak_question_ids = list(dict.fromkeys(qid for _, qid in scored_weak))
    else:
        assert student_id is not None
        student = await crud_assessment.assessment.get_student(db, student_id=student_id)
        if student is None or not owner.matches(student):
            raise NotFound("Student not found")
        default_title = f"{student.name} · 个人错题巩固卷"
        weak_question_ids = await learning_service.open_mistake_question_ids(db, student_id=student.id)

        # 未显式指定知识点时,并入个人学情中的薄弱知识点(覆盖不进错题本的作文等条目)
        if not target_kp_ids:
            profile = await learning_service.get_student_learning_profile(db, student=student, viewer=actor)
            profile_weak_kps = [
                kp["knowledge_point_id"]
                for kp in profile["knowledge_points"]
                if kp["score_rate"] is not None and kp["score_rate"] < score_rate_threshold
            ]
            mistake_kps = (
                list(
                    (
                        await db.execute(
                            select(question_knowledge_points.c.knowledge_point_id).where(
                                question_knowledge_points.c.question_id.in_(weak_question_ids)
                            )
                        )
                    ).scalars().all()
                )
                if weak_question_ids
                else []
            )
            target_kp_ids = list(dict.fromkeys([*mistake_kps, *profile_weak_kps]))

    # 落点:团队任务 → 该团队空间(需团队写权限);否则 → 操作人个人空间。
    # 落在团队空间时,入选题目必须对全体团队成员可读(组稿不变量 I),因此只从
    # “全体成员都能访问的题库中的公开题”里选,避免写入节点时被拒并留下空草稿。
    target_owner_type, target_owner_id = OwnerType.USER, actor.id
    candidate_filter = visible_questions_filter(actor)
    if owner.owner_type == OwnerType.TEAM.value:
        try:
            await composition_authz.require_target_owner_write(
                db, actor, OwnerType.TEAM.value, owner.owner_id
            )
            target_owner_type, target_owner_id = OwnerType.TEAM, owner.owner_id
        except ApiError:
            pass
    if target_owner_type == OwnerType.TEAM:
        shared_subjects = await _subjects_shared_by_team(db, owner.owner_id)
        candidate_filter = and_(
            candidate_filter,
            Question.visibility == QuestionVisibility.PUBLIC.value,
            Question.subject_id.in_(shared_subjects) if shared_subjects else false(),
        )

    # 仅保留未软删且对当前用户(及团队落点的全体成员)可读的原题
    readable_weak: List[int] = []
    # 题库删除后 subject_id 可能为 NULL,值允许为 None
    subject_by_q: Dict[int, Optional[int]] = {}
    if weak_question_ids:
        for qid, sid in (
            await db.execute(
                select(Question.id, Question.subject_id).where(
                    Question.id.in_(weak_question_ids),
                    Question.deleted_at.is_(None),
                    candidate_filter,
                )
            )
        ).all():
            subject_by_q[int(qid)] = int(sid) if sid is not None else None
        readable_weak = [qid for qid in weak_question_ids if qid in subject_by_q]

    # 补全涉及的知识点集合
    if not target_kp_ids and readable_weak:
        target_kp_ids = list(
            dict.fromkeys(
                (
                    await db.execute(
                        select(question_knowledge_points.c.knowledge_point_id).where(
                            question_knowledge_points.c.question_id.in_(readable_weak)
                        )
                    )
                ).scalars().all()
            )
        )

    if not readable_weak and not target_kp_ids:
        raise Invalid("暂无可用于生成巩固卷的薄弱题或错题")

    # 个人错题默认包含原错题;班级巩固卷默认优先变式
    use_originals = (student_id is not None) if include_originals is None else include_originals

    selected_ids: List[int] = []
    seen: set[int] = set()
    original_count = 0
    variant_count = 0
    kp_supplement_count = 0

    def _add(qid: int) -> bool:
        if qid in seen or len(selected_ids) >= max_questions:
            return False
        seen.add(qid)
        selected_ids.append(qid)
        return True

    if use_originals:
        for qid in readable_weak:
            if _add(qid):
                original_count += 1

    # 变式/派生题候选(双向查 question_relations)
    if include_variants and readable_weak and len(selected_ids) < max_questions:
        rel_rows = (
            await db.execute(
                select(
                    QuestionRelation.source_question_id,
                    QuestionRelation.target_question_id,
                ).where(
                    (QuestionRelation.source_question_id.in_(readable_weak))
                    | (QuestionRelation.target_question_id.in_(readable_weak))
                )
            )
        ).all()
        weak_set = set(readable_weak)
        candidate_variants: List[int] = []
        for src_id, tgt_id in rel_rows:
            if src_id in weak_set and tgt_id not in weak_set:
                candidate_variants.append(tgt_id)
            elif tgt_id in weak_set and src_id not in weak_set:
                candidate_variants.append(src_id)
        candidate_variants = list(dict.fromkeys(candidate_variants))
        if candidate_variants:
            for vid, sid in (
                await db.execute(
                    select(Question.id, Question.subject_id).where(
                        Question.id.in_(candidate_variants),
                        Question.deleted_at.is_(None),
                        candidate_filter,
                    )
                )
            ).all():
                subject_by_q[int(vid)] = int(sid) if sid is not None else None
            for vid in candidate_variants:
                if vid in subject_by_q and _add(vid):
                    variant_count += 1

    # 按薄弱知识点从查看者全部可读题库补充新题(知识点本身归属题库,无需再按题库限定)
    if include_variants and target_kp_ids and len(selected_ids) < max_questions:
        exclude_ids = seen | set(readable_weak)
        kp_stmt = (
            select(Question.id, Question.subject_id)
            .join(
                question_knowledge_points,
                question_knowledge_points.c.question_id == Question.id,
            )
            .where(
                Question.deleted_at.is_(None),
                candidate_filter,
                question_knowledge_points.c.knowledge_point_id.in_(target_kp_ids),
            )
            .order_by(Question.difficulty.asc(), Question.id.desc())
            .limit(max_questions * 3)
        )
        for cand_id, cand_subject in (await db.execute(kp_stmt)).all():
            if cand_id in exclude_ids:
                continue
            subject_by_q[int(cand_id)] = int(cand_subject) if cand_subject is not None else None
            if _add(int(cand_id)):
                kp_supplement_count += 1

    # 回退策略: 若变式与知识点补充均不足, 直接纳入原薄弱题确保有题可练
    if len(selected_ids) == 0:
        for qid in readable_weak:
            if _add(qid):
                original_count += 1

    if not selected_ids:
        raise Invalid("题库中暂无匹配的可读题目可用于生成巩固卷")

    # 主题库取入选题目中出现最多的题库(仅作为选题器默认值)
    subject_counts: Dict[int, int] = {}
    for qid in selected_ids:
        sid = subject_by_q.get(qid)
        if sid is not None:
            subject_counts[sid] = subject_counts.get(sid, 0) + 1
    default_subject_id = (
        max(subject_counts, key=lambda sid: (subject_counts[sid], -sid))
        if subject_counts
        else None
    )

    comp_title = (title or "").strip() or default_title
    comp = await capabilities.run(
        "composition.create",
        ctx,
        composition_caps.CompositionCreateInput(
            owner_type=target_owner_type,
            owner_id=target_owner_id,
            default_subject_id=default_subject_id,
            title=comp_title,
        ),
    )

    # 开启题号显示并写入题目节点
    updated_comp = await capabilities.run(
        "composition.update",
        ctx,
        composition_caps.CompositionUpdateInput(
            composition_id=comp.id,
            expected_revision=comp.revision,
            numbering_enabled=True,
        ),
    )
    node_specs = [{"type": "question", "question_id": qid} for qid in selected_ids]
    built_nodes = build_nodes(node_specs)
    try:
        await capabilities.run(
            "composition.replace_nodes",
            ctx,
            composition_caps.CompositionReplaceNodesInput(
                composition_id=comp.id,
                expected_revision=updated_comp.revision,
                nodes=built_nodes,
            ),
        )
    except Exception:
        # 写入题目失败(如来源授权校验未通过)时,清理刚创建的空草稿,避免每次重试留下垃圾稿件
        await db.rollback()
        await capabilities.run(
            "composition.delete",
            ctx,
            composition_caps.CompositionRevisionInput(
                composition_id=comp.id, expected_revision=updated_comp.revision
            ),
        )
        raise

    scope_segment = "shared" if target_owner_type == OwnerType.TEAM else "personal"
    return {
        "composition_id": comp.id,
        "title": comp_title,
        "question_count": len(selected_ids),
        "variant_count": variant_count,
        "kp_supplement_count": kp_supplement_count,
        "original_count": original_count,
        "owner_type": target_owner_type.value,
        "owner_id": target_owner_id,
        "edit_path": f"/compositions/{scope_segment}/{comp.id}",
    }

# endregion


# region 私有方法

async def _subjects_shared_by_team(db: AsyncSession, team_id: int) -> List[int]:
    """团队全体(非超管)成员都能访问的题库交集;团队无成员时返回空列表。"""
    from app.models.subject_member import SubjectMember

    member_ids = await composition_authz.team_member_user_ids(db, team_id)
    if not member_ids:
        return []
    shared: Optional[set[int]] = None
    for uid in member_ids:
        subjects = set(
            (
                await db.execute(
                    select(SubjectMember.subject_id).where(SubjectMember.user_id == uid)
                )
            ).scalars().all()
        )
        shared = subjects if shared is None else shared & subjects
    return sorted(shared or set())

# endregion
