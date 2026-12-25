"""通用评测 (Assessment) 核心 API 的紧凑纵向测试。

覆盖第二切片核心链路:
- 组稿定稿 → 评测/投放的原子冻结 + 题目 provenance;
- 新 URL 生效、旧 Exam API 已下线;
- start grading;
- 追加式录分产生评分历史与默认判定;
- 乐观锁 stale revision 409;
- finalize:未完整评分拒绝、完整后接受、缺考排除;
- finalized 后写入拒绝;
- 跨空间 404、团队空间权限矩阵、稿件须共享给团队、团队有名册时禁止删除;
- 多态受众去重 / 分组归属 / 再布置;
- item 统计分母。

名册与状态流转的组稿构建走真实 API,评分/出勤边界用 db_session 直接注入。
"""
import json
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select

from app.core.security import create_access_token
from app.models.assessment import (
    AssessmentParticipation,
    AttendanceStatus,
    Classroom,
    ClassroomStudent,
    ResponseGrade,
    Student,
    StudentMistake,
)
from app.models.composition import Composition, CompositionGrant
from app.models.question import Question, QuestionType
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.team import Team, TeamMember
from app.models.user import User

API = "/api/v1"


def _uid() -> str:
    return str(uuid.uuid4())


def _rich_doc(text: str) -> dict:
    return {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]}


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id)}"}


# --------------------------------------------------------------------------- #
# seed helpers
# --------------------------------------------------------------------------- #
async def _seed_user(db_session, *, username: str, is_superuser: bool = False) -> User:
    user = User(
        username=username, full_name=username, hashed_password="x",
        is_active=True, is_superuser=is_superuser,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def _seed_subject(db_session, *, name="数学", slug="math") -> Subject:
    subject = Subject(name=name, slug=slug)
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)
    return subject


async def _grant(db_session, user, subject, role) -> None:
    db_session.add(SubjectMember(user_id=user.id, subject_id=subject.id, role=role))
    await db_session.commit()


async def _seed_question(db_session, *, subject_id: int, stem="1+1=?") -> Question:
    q = Question(
        content=json.dumps(_rich_doc(stem), ensure_ascii=False),
        options=[
            {"id": "opt_a", "label": "A", "content": _rich_doc("2")},
            {"id": "opt_b", "label": "B", "content": _rich_doc("3")},
        ],
        answer=json.dumps({"kind": "single_choice", "correct": "opt_a"}, ensure_ascii=False),
        analysis=json.dumps(_rich_doc("因为 1+1=2"), ensure_ascii=False),
        q_type=QuestionType.SINGLE_CHOICE,
        subject_id=subject_id,
        difficulty=3,
        source="seed",
        content_revision=1,
    )
    db_session.add(q)
    await db_session.commit()
    await db_session.refresh(q)
    return q


async def _seed_classroom(db_session, *, owner_id: int, name="一班", students=2) -> Classroom:
    classroom = Classroom(owner_type="user", owner_id=owner_id, name=name)
    db_session.add(classroom)
    await db_session.commit()
    await db_session.refresh(classroom)
    for i in range(students):
        student = Student(owner_type="user", owner_id=owner_id, student_no=f"{name}-{i:03d}", name=f"学生{i}")
        db_session.add(student)
        await db_session.commit()
        await db_session.refresh(student)
        db_session.add(ClassroomStudent(classroom_id=classroom.id, student_id=student.id))
    await db_session.commit()
    return classroom


async def _finalized_version(client, headers, *, q_ids, scores, owner_type="user", owner_id=None):
    body = {"title": "稿件", "owner_type": owner_type}
    if owner_id is not None:
        body["owner_id"] = owner_id
    r = await client.post(f"{API}/compositions", json=body, headers=headers)
    assert r.status_code == 201, r.text
    comp = r.json()
    r = await client.patch(
        f"{API}/compositions/{comp['id']}",
        json={"expected_revision": comp["revision"], "numbering_enabled": True, "scoring_enabled": True},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    comp = r.json()
    rev = comp["revision"]
    nodes = [
        {
            "id": _uid(), "node_kind": "block", "node_type": "question",
            "question_id": qid, "props": ({} if score is None else {"score": score}),
        }
        for qid, score in zip(q_ids, scores)
    ]
    r = await client.put(
        f"{API}/compositions/{comp['id']}/nodes",
        json={"expected_revision": rev, "nodes": nodes}, headers=headers,
    )
    assert r.status_code == 200, r.text
    r = await client.post(
        f"{API}/compositions/{comp['id']}/versions",
        json={"expected_revision": rev + 1}, headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _create_assessment(client, sid, headers, *, version_id, classroom_id, title="期中评测"):
    r = await client.post(
        f"{API}/assessments",
        json={"title": title, "composition_version_id": version_id, "classroom_ids": [classroom_id]},
        headers=headers,
    )
    return r


# --------------------------------------------------------------------------- #
# fixtures
# --------------------------------------------------------------------------- #
@pytest.fixture
async def ctx(db_session):
    admin = await _seed_user(db_session, username="admin", is_superuser=True)
    subject = await _seed_subject(db_session)
    subject2 = await _seed_subject(db_session, name="物理", slug="phys")
    editor = await _seed_user(db_session, username="editor")
    viewer = await _seed_user(db_session, username="viewer")
    manager = await _seed_user(db_session, username="manager")
    outsider = await _seed_user(db_session, username="outsider")
    for u, role in [(editor, "editor"), (viewer, "viewer"), (manager, "manager")]:
        await _grant(db_session, u, subject, role)
    await _grant(db_session, manager, subject2, "manager")
    return {
        "admin": admin, "subject": subject, "subject2": subject2,
        "editor": editor, "viewer": viewer, "manager": manager, "outsider": outsider,
    }


async def _make_session(client, ctx, db_session, *, students=2, scores=(40, 60), title="期中评测"):
    """建组稿定稿 + 班级 + 评测,返回创建后的 SessionDetail。"""
    sid = ctx["subject"].id
    h = _auth(ctx["manager"])
    qs = [await _seed_question(db_session, subject_id=sid, stem=f"Q{i}") for i in range(len(scores))]
    classroom = await _seed_classroom(db_session, owner_id=ctx["manager"].id, students=students)
    version = await _finalized_version(client, h, q_ids=[q.id for q in qs], scores=list(scores))
    r = await _create_assessment(client, sid, h, version_id=version["id"], classroom_id=classroom.id, title=title)
    assert r.status_code == 201, r.text
    return sid, h, qs, version, r.json()


async def _grade_attempt(client, sid, headers, attempt, item_scores, *, expected_revision=None):
    body = {
        "expected_revision": attempt["revision"] if expected_revision is None else expected_revision,
        "items": [{"item_id": iid, "score": s} for iid, s in item_scores],
    }
    return await client.patch(
        f"{API}/assessment-attempts/{attempt['attempt_id']}/grades",
        json=body, headers=headers,
    )


# --------------------------------------------------------------------------- #
# 原子创建 + provenance + 新旧 URL
# --------------------------------------------------------------------------- #
async def test_create_freezes_session_with_provenance(client, ctx, db_session):
    sid, h, qs, version, session = await _make_session(client, ctx, db_session, scores=(40, 60))
    assert session["grading_status"] == "not_started"
    assert session["delivery_status"] == "closed"
    assert Decimal(session["total_score"]) == Decimal("100")
    assert session["item_count"] == 2
    assert len(session["participants"]) == 2
    # provenance:条目冻结 source_question_id / revision,且不泄漏 scoring_spec 私有字段。
    src_ids = {item["source_question_id"] for item in session["items"]}
    assert src_ids == {q.id for q in qs}
    for item in session["items"]:
        assert "scoring_spec" not in item
        assert item["source_question_revision"] is not None
    # 每个参与者一个 offline attempt。
    for p in session["participants"]:
        assert len(p["attempts"]) == 1
        assert p["attempts"][0]["mode"] == "offline"


async def test_old_exam_api_is_gone(client, ctx, db_session):
    sid = ctx["subject"].id
    h = _auth(ctx["manager"])
    r = await client.get(f"{API}/exam-sessions", headers=h)
    assert r.status_code == 404


async def test_new_session_urls_resolve(client, ctx, db_session):
    sid, h, qs, version, session = await _make_session(client, ctx, db_session)
    r = await client.get(f"{API}/assessment-sessions", headers=h)
    assert r.status_code == 200 and len(r.json()) == 1
    r = await client.get(f"{API}/assessment-sessions/{session['id']}", headers=h)
    assert r.status_code == 200 and r.json()["id"] == session["id"]
    r = await client.get(f"{API}/assessments/{session['assessment_id']}", headers=h)
    assert r.status_code == 200
    assert len(r.json()["current_items"]) == 2


async def test_session_read_exposes_assessment_identity(client, ctx, db_session):
    """列表投影与详情都携带 assessment_id / assessment_title,便于列表直接展示。"""
    sid, h, qs, version, session = await _make_session(client, ctx, db_session, title="期中评测")
    # 列表投影
    r = await client.get(f"{API}/assessment-sessions", headers=h)
    assert r.status_code == 200, r.text
    rows = r.json()
    assert len(rows) == 1
    row = rows[0]
    assert row["assessment_id"] == session["assessment_id"]
    assert row["assessment_title"] == "期中评测"
    # 详情投影
    r = await client.get(f"{API}/assessment-sessions/{session['id']}", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["assessment_title"] == "期中评测"


async def test_session_exposes_assigned_composition_version(client, ctx, db_session):
    """列表与详情给出布置时的定稿,稿件之后再定稿也不变;彻底删除后为空。"""
    _sid, h, _qs, version, session = await _make_session(client, ctx, db_session)
    comp_id = version["composition_id"]
    expected = {"id": comp_id, "title": "稿件", "version_no": 1}
    comp = (await client.get(f"{API}/compositions/{comp_id}", headers=h)).json()
    r = await client.patch(
        f"{API}/compositions/{comp_id}",
        json={"expected_revision": comp["revision"], "title": "改名后"}, headers=h,
    )
    assert r.status_code == 200, r.text
    r = await client.post(
        f"{API}/compositions/{comp_id}/versions",
        json={"expected_revision": r.json()["revision"]}, headers=h,
    )
    assert r.status_code == 201 and r.json()["version_no"] == 2

    async def read():
        detail = (await client.get(f"{API}/assessment-sessions/{session['id']}", headers=h)).json()
        rows = (await client.get(f"{API}/assessment-sessions", headers=h)).json()
        return detail["composition"], rows[0]["composition"]

    assert await read() == (expected, expected)
    await db_session.execute(delete(Composition).where(Composition.id == comp_id))
    await db_session.commit()
    assert await read() == (None, None)


async def test_gradebook_row_exposes_participation_status(client, ctx, db_session):
    """gradebook 行投影携带 participation_status,前端据此禁编辑已退出者。"""
    sid, h, qs, version, session = await _make_session(client, ctx, db_session, students=2)
    await client.post(f"{API}/assessment-sessions/{session['id']}/grading/start", headers=h)
    # 将第二名参与者标记为已退出。
    p1_id = session["participants"][1]["id"]
    part = await db_session.get(AssessmentParticipation, p1_id)
    part.status = "withdrawn"
    await db_session.commit()

    r = await client.get(
        f"{API}/assessment-sessions/{session['id']}/gradebook", headers=h
    )
    assert r.status_code == 200, r.text
    rows = {row["participation_id"]: row for row in r.json()["participants"]}
    assert rows[session["participants"][0]["id"]]["participation_status"] == "active"
    assert rows[p1_id]["participation_status"] == "withdrawn"


# --------------------------------------------------------------------------- #
# 组稿约束
# --------------------------------------------------------------------------- #
async def test_inaccessible_composition_version_rejected(client, ctx, db_session):
    """无权读取他人私有组稿的定稿版本时,返回 404 防枚举。"""
    sid = ctx["subject"].id
    q = await _seed_question(db_session, subject_id=sid)
    classroom = await _seed_classroom(db_session, owner_id=ctx["manager"].id, students=1)
    # editor 个人组稿未授权给 manager
    version = await _finalized_version(client, _auth(ctx["editor"]), q_ids=[q.id], scores=[10])
    r = await _create_assessment(
        client, sid, _auth(ctx["manager"]), version_id=version["id"], classroom_id=classroom.id
    )
    assert r.status_code == 404


async def test_cross_subject_composition_version_allowed(client, ctx, db_session):
    """可读的跨题库组稿定稿版本允许在当前题库班级下创建评测。"""
    sid = ctx["subject"].id
    sid2 = ctx["subject2"].id
    h = _auth(ctx["manager"])
    q2 = await _seed_question(db_session, subject_id=sid2)
    version = await _finalized_version(client, h, q_ids=[q2.id], scores=[10])
    classroom = await _seed_classroom(db_session, owner_id=ctx["manager"].id, students=1)
    r = await _create_assessment(client, sid, h, version_id=version["id"], classroom_id=classroom.id)
    assert r.status_code == 201


# --------------------------------------------------------------------------- #
# start grading + 追加式录分
# --------------------------------------------------------------------------- #
async def test_start_grading(client, ctx, db_session):
    sid, h, qs, version, session = await _make_session(client, ctx, db_session)
    r = await client.post(
        f"{API}/assessment-sessions/{session['id']}/grading/start", headers=h
    )
    assert r.status_code == 200
    assert r.json()["grading_status"] == "in_progress"


async def test_append_grade_creates_history_and_default_outcome(client, ctx, db_session):
    sid, h, qs, version, session = await _make_session(client, ctx, db_session, scores=(40, 60))
    await client.post(f"{API}/assessment-sessions/{session['id']}/grading/start", headers=h)
    items = session["items"]
    attempt = session["participants"][0]["attempts"][0]

    # 满分 → correct;部分 → partial。
    r = await _grade_attempt(client, sid, h, attempt, [(items[0]["id"], 40), (items[1]["id"], 30)])
    assert r.status_code == 200, r.text
    body = r.json()
    outcomes = {g["item_id"]: g["outcome"] for g in body["grades"]}
    assert outcomes[items[0]["id"]] == "correct"
    assert outcomes[items[1]["id"]] == "partial"
    assert Decimal(body["total_score"]) == Decimal("70")
    assert body["revision"] == attempt["revision"] + 1

    # 再次改分:追加历史,不 UPDATE 旧行。
    r2 = await _grade_attempt(
        client, sid, h, attempt, [(items[1]["id"], 60)], expected_revision=body["revision"]
    )
    assert r2.status_code == 200, r2.text
    assert Decimal(r2.json()["total_score"]) == Decimal("100")
    grade_count = await db_session.scalar(select(func.count()).select_from(ResponseGrade))
    assert grade_count == 3  # item0 一次 + item1 两次


async def test_stale_revision_conflict(client, ctx, db_session):
    sid, h, qs, version, session = await _make_session(client, ctx, db_session)
    await client.post(f"{API}/assessment-sessions/{session['id']}/grading/start", headers=h)
    items = session["items"]
    attempt = session["participants"][0]["attempts"][0]
    r = await _grade_attempt(client, sid, h, attempt, [(items[0]["id"], 40)])
    assert r.status_code == 200
    # 用过期的 revision 再写 → 409。
    r2 = await _grade_attempt(client, sid, h, attempt, [(items[1]["id"], 60)], expected_revision=attempt["revision"])
    assert r2.status_code == 409


# --------------------------------------------------------------------------- #
# finalize:完整性 + 缺考排除 + 定稿只读
# --------------------------------------------------------------------------- #
async def test_finalize_rejects_incomplete_then_accepts(client, ctx, db_session):
    sid, h, qs, version, session = await _make_session(client, ctx, db_session, scores=(40, 60))
    await client.post(f"{API}/assessment-sessions/{session['id']}/grading/start", headers=h)
    items = session["items"]
    a0 = session["participants"][0]["attempts"][0]
    a1 = session["participants"][1]["attempts"][0]

    # 只评了第一个学生 → 定稿被拒。
    await _grade_attempt(client, sid, h, a0, [(items[0]["id"], 40), (items[1]["id"], 60)])
    r = await client.post(
        f"{API}/assessment-sessions/{session['id']}/grading/finalize", headers=h
    )
    assert r.status_code == 409

    # 补齐第二个学生 → 接受。
    await _grade_attempt(client, sid, h, a1, [(items[0]["id"], 20), (items[1]["id"], 10)])
    r = await client.post(
        f"{API}/assessment-sessions/{session['id']}/grading/finalize", headers=h
    )
    assert r.status_code == 200
    assert r.json()["grading_status"] == "finalized"

    # 定稿后写入被拒。
    r = await _grade_attempt(client, sid, h, a0, [(items[0]["id"], 10)], expected_revision=99)
    assert r.status_code == 409


async def test_finalize_excludes_absent(client, ctx, db_session):
    sid, h, qs, version, session = await _make_session(client, ctx, db_session, students=2, scores=(40, 60))
    await client.post(f"{API}/assessment-sessions/{session['id']}/grading/start", headers=h)
    items = session["items"]
    a0 = session["participants"][0]["attempts"][0]
    p1_id = session["participants"][1]["id"]

    # 第二个学生缺考 → 不要求评分。
    part = await db_session.get(AssessmentParticipation, p1_id)
    part.attendance_status = AttendanceStatus.ABSENT.value
    await db_session.commit()

    await _grade_attempt(client, sid, h, a0, [(items[0]["id"], 40), (items[1]["id"], 60)])
    r = await client.post(
        f"{API}/assessment-sessions/{session['id']}/grading/finalize", headers=h
    )
    assert r.status_code == 200, r.text


# --------------------------------------------------------------------------- #
# 跨空间 404
# --------------------------------------------------------------------------- #
async def test_other_personal_space_session_404(client, ctx, db_session):
    """个人空间的任务只有本人可见;其他教师(即便是同题库成员)访问一律 404 防枚举。"""
    sid, h, qs, version, session = await _make_session(client, ctx, db_session)
    for actor in ("editor", "outsider"):
        r = await client.get(
            f"{API}/assessment-sessions/{session['id']}", headers=_auth(ctx[actor])
        )
        assert r.status_code == 404
        r = await client.get(
            f"{API}/assessment-sessions/{session['id']}/gradebook", headers=_auth(ctx[actor])
        )
        assert r.status_code == 404
    # 列表只返回本人空间的任务
    r = await client.get(f"{API}/assessment-sessions", headers=_auth(ctx["editor"]))
    assert r.status_code == 200 and r.json() == []


# --------------------------------------------------------------------------- #
# 团队空间权限矩阵(与题库角色无关)
# --------------------------------------------------------------------------- #
async def _seed_team(db_session, ctx, roles: dict) -> Team:
    team = Team(name="高一数学备课组")
    db_session.add(team)
    await db_session.flush()
    for username, role in roles.items():
        db_session.add(TeamMember(team_id=team.id, user_id=ctx[username].id, role=role))
    await db_session.commit()
    await db_session.refresh(team)
    return team


async def _seed_team_roster(db_session, team) -> Classroom:
    """团队空间:一个班级 + 一名学生。"""
    classroom = Classroom(owner_type="team", owner_id=team.id, name="一班")
    student = Student(owner_type="team", owner_id=team.id, student_no="T001", name="团队学生")
    db_session.add_all([classroom, student])
    await db_session.flush()
    db_session.add(ClassroomStudent(classroom_id=classroom.id, student_id=student.id))
    await db_session.commit()
    return classroom


async def _team_session(client, ctx, db_session, team):
    """团队 manager 在团队空间建名册 + 团队稿件定稿 + 布置,返回 SessionDetail。"""
    sid = ctx["subject"].id
    h = _auth(ctx["manager"])
    q = await _seed_question(db_session, subject_id=sid)
    classroom = await _seed_team_roster(db_session, team)
    version = await _finalized_version(
        client, h, q_ids=[q.id], scores=[10], owner_type="team", owner_id=team.id
    )
    r = await client.post(
        f"{API}/assessments",
        json={
            "owner": f"team:{team.id}",
            "title": "团队月考",
            "composition_version_id": version["id"],
            "classroom_ids": [classroom.id],
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    return classroom, version, r.json()


async def test_team_space_permission_matrix(client, ctx, db_session):
    """团队 viewer 只读;editor 可录分、可布置、可维护名册;非成员 404。"""
    team = await _seed_team(
        db_session, ctx, {"manager": "manager", "editor": "editor", "viewer": "viewer"}
    )
    classroom, version, session = await _team_session(client, ctx, db_session, team)
    owner_q = f"owner=team:{team.id}"
    await client.post(
        f"{API}/assessment-sessions/{session['id']}/grading/start", headers=_auth(ctx["manager"])
    )
    items = session["items"]
    attempt = session["participants"][0]["attempts"][0]

    # viewer:可看成绩册与名册,不能录分 / 建学生 / 再布置
    hv = _auth(ctx["viewer"])
    r = await client.get(f"{API}/assessment-sessions/{session['id']}/gradebook", headers=hv)
    assert r.status_code == 200
    r = await client.get(f"{API}/students?{owner_q}", headers=hv)
    assert r.status_code == 200 and r.json()["total"] == 1
    r = await _grade_attempt(client, None, hv, attempt, [(items[0]["id"], 5)])
    assert r.status_code == 403
    r = await client.post(
        f"{API}/students?{owner_q}", json={"student_no": "T002", "name": "x"}, headers=hv
    )
    assert r.status_code == 403
    r = await client.post(
        f"{API}/assessments/{session['assessment_id']}/sessions",
        json={"classroom_ids": [classroom.id]},
        headers=hv,
    )
    assert r.status_code == 403

    # editor:可录分、可建学生、可再布置
    he = _auth(ctx["editor"])
    r = await _grade_attempt(client, None, he, attempt, [(items[0]["id"], 5)])
    assert r.status_code == 200, r.text
    r = await client.post(
        f"{API}/students?{owner_q}", json={"student_no": "T002", "name": "新生"}, headers=he
    )
    assert r.status_code == 201, r.text
    r = await client.post(
        f"{API}/assessments/{session['assessment_id']}/sessions",
        json={"purpose": "homework", "classroom_ids": [classroom.id]},
        headers=he,
    )
    assert r.status_code == 201, r.text

    # 非成员:一律 404
    ho = _auth(ctx["outsider"])
    r = await client.get(f"{API}/assessment-sessions/{session['id']}", headers=ho)
    assert r.status_code == 404
    r = await client.get(f"{API}/students?{owner_q}", headers=ho)
    assert r.status_code == 404


async def test_assign_requires_composition_shared_with_team(client, ctx, db_session):
    """个人稿件不能直接布置到团队空间(防快照越权),需先共享给团队。"""
    team = await _seed_team(db_session, ctx, {"manager": "manager", "viewer": "viewer"})
    sid = ctx["subject"].id
    h = _auth(ctx["manager"])
    q = await _seed_question(db_session, subject_id=sid)
    classroom = await _seed_team_roster(db_session, team)
    personal_version = await _finalized_version(client, h, q_ids=[q.id], scores=[10])

    body = {
        "owner": f"team:{team.id}",
        "title": "团队月考",
        "composition_version_id": personal_version["id"],
        "classroom_ids": [classroom.id],
    }
    r = await client.post(f"{API}/assessments", json=body, headers=h)
    assert r.status_code == 409
    assert r.json()["code"] == "assessment.source_not_shared"

    # 把稿件以协作者身份共享给团队后即可布置
    db_session.add(
        CompositionGrant(
            composition_id=personal_version["composition_id"],
            principal_type="team",
            principal_id=team.id,
            role="viewer",
            created_by=ctx["manager"].id,
        )
    )
    await db_session.commit()
    r = await client.post(f"{API}/assessments", json=body, headers=h)
    assert r.status_code == 201, r.text


async def test_team_with_roster_cannot_be_deleted(client, ctx, db_session):
    """团队名下仍有名册时拒绝删除,避免孤儿数据。"""
    team = await _seed_team(db_session, ctx, {"manager": "manager"})
    db_session.add(Student(owner_type="team", owner_id=team.id, student_no="T001", name="x"))
    await db_session.commit()
    r = await client.delete(f"{API}/teams/{team.id}", headers=_auth(ctx["manager"]))
    assert r.status_code == 409
    assert r.json()["code"] == "team.has_content"


# --------------------------------------------------------------------------- #
# 多态受众:去重、分组归属、再布置
# --------------------------------------------------------------------------- #
async def test_audience_dedup_and_group_labels(client, ctx, db_session):
    """多班 + 指定学生:按 student_id 去重,重叠学生归属第一个班,单独加入的学生未分班。"""
    sid = ctx["subject"].id
    mgr = ctx["manager"]
    h = _auth(mgr)
    q = await _seed_question(db_session, subject_id=sid)
    class_a = await _seed_classroom(db_session, owner_id=mgr.id, name="A班", students=2)
    class_b = await _seed_classroom(db_session, owner_id=mgr.id, name="B班", students=1)
    # A 班第一个学生同时加入 B 班(走班);另有一个不在任何班的学生
    a_members = (
        await db_session.execute(
            select(ClassroomStudent.student_id)
            .where(ClassroomStudent.classroom_id == class_a.id)
            .order_by(ClassroomStudent.id)
        )
    ).scalars().all()
    db_session.add(ClassroomStudent(classroom_id=class_b.id, student_id=a_members[0]))
    loner = Student(owner_type="user", owner_id=mgr.id, student_no="L001", name="补考生")
    db_session.add(loner)
    await db_session.commit()
    version = await _finalized_version(client, h, q_ids=[q.id], scores=[10])

    r = await client.post(
        f"{API}/assessments",
        json={
            "title": "联考",
            "purpose": "exam",
            "composition_version_id": version["id"],
            "classroom_ids": [class_b.id, class_a.id],
            "student_ids": [loner.id, a_members[1]],
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    detail = r.json()
    labels = {p["student_id"]: p["group_label"] for p in detail["participants"]}
    assert len(labels) == 4  # 2 + 1 + 1 去重后
    assert labels[a_members[0]] == "B班"  # 重叠学生归属请求中第一个班
    assert labels[a_members[1]] == "A班"  # 已被班级覆盖,student_ids 不改变归属
    assert labels[loner.id] is None  # 单独加入 → 未分班
    assert detail["group_labels"] == ["B班", "A班"]
    assert detail["purpose"] == "exam"

    # 列表投影:受众摘要
    r = await client.get(f"{API}/assessment-sessions", headers=h)
    row = r.json()[0]
    assert row["participant_count"] == 4
    assert row["ungrouped_count"] == 1
    assert row["group_labels"] == ["B班", "A班"]

    # 成绩册按“未分班”筛选
    r = await client.get(
        f"{API}/assessment-sessions/{detail['id']}/gradebook?ungrouped=true", headers=h
    )
    assert [row["display_name"] for row in r.json()["participants"]] == ["补考生"]


async def test_reassign_creates_new_session_from_same_version(client, ctx, db_session):
    """同一份定稿再布置给另一个班:新 session 复用同一评测版本,设置各自独立。"""
    sid, h, qs, version, session = await _make_session(client, ctx, db_session)
    other = await _seed_classroom(db_session, owner_id=ctx["manager"].id, name="二班", students=3)
    r = await client.post(
        f"{API}/assessments/{session['assessment_id']}/sessions",
        json={
            "purpose": "homework",
            "classroom_ids": [other.id],
            "settings": {"record_mistakes": False},
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["id"] != session["id"]
    assert body["version_id"] == session["version_id"]
    assert len(body["participants"]) == 3
    assert body["settings"]["record_mistakes"] is False


async def test_assign_rejects_foreign_classroom_and_empty_audience(client, ctx, db_session):
    sid = ctx["subject"].id
    h = _auth(ctx["manager"])
    q = await _seed_question(db_session, subject_id=sid)
    foreign = await _seed_classroom(db_session, owner_id=ctx["editor"].id, name="别人的班", students=1)
    version = await _finalized_version(client, h, q_ids=[q.id], scores=[10])
    base = {"title": "t", "composition_version_id": version["id"]}
    r = await client.post(f"{API}/assessments", json={**base, "classroom_ids": [foreign.id]}, headers=h)
    assert r.status_code == 404
    r = await client.post(f"{API}/assessments", json=base, headers=h)
    assert r.status_code == 400


# --------------------------------------------------------------------------- #
# item 统计分母
# --------------------------------------------------------------------------- #
async def test_item_statistics_denominator(client, ctx, db_session):
    sid, h, qs, version, session = await _make_session(client, ctx, db_session, students=3, scores=(40, 60))
    await client.post(f"{API}/assessment-sessions/{session['id']}/grading/start", headers=h)
    items = session["items"]
    a0 = session["participants"][0]["attempts"][0]
    a1 = session["participants"][1]["attempts"][0]
    p2_id = session["participants"][2]["id"]

    # 前两名评分,第三名缺考(排除出分母)。
    await _grade_attempt(client, sid, h, a0, [(items[0]["id"], 40), (items[1]["id"], 60)])
    await _grade_attempt(client, sid, h, a1, [(items[0]["id"], 0), (items[1]["id"], 30)])
    part = await db_session.get(AssessmentParticipation, p2_id)
    part.attendance_status = AttendanceStatus.ABSENT.value
    await db_session.commit()

    r = await client.get(
        f"{API}/assessment-sessions/{session['id']}/item-statistics", headers=h
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["participation_count"] == 2  # 缺考排除
    stat0 = next(s for s in body["items"] if s["item_id"] == items[0]["id"])
    assert stat0["graded_count"] == 2
    assert stat0["full_marks_count"] == 1  # 40 满分一人,0 分一人
    assert stat0["incorrect_count"] == 1
    assert Decimal(stat0["error_rate"]) == Decimal("0.5000")


# --------------------------------------------------------------------------- #
# 批量导入学生
# --------------------------------------------------------------------------- #
async def test_batch_import_students_reuses_existing_and_joins_classroom(client, ctx, db_session):
    """重复粘贴同一份名单:已存在学号复用原档案,全部学生加入所选班级且不重复。"""
    mgr = ctx["manager"]
    h = _auth(mgr)
    classroom = await _seed_classroom(db_session, owner_id=mgr.id, name="三班", students=0)
    body = {
        "classroom_id": classroom.id,
        "students": [
            {"student_no": "2024001", "name": "张三"},
            {"student_no": "2024002", "name": "李四"},
            {"student_no": "2024001", "name": "张三(重复行)"},
        ],
    }
    r = await client.post(f"{API}/students/batch", json=body, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["created_count"] == 2 and r.json()["existing_count"] == 0

    r = await client.post(f"{API}/students/batch", json=body, headers=h)
    assert r.json()["created_count"] == 0 and r.json()["existing_count"] == 2

    r = await client.get(f"{API}/classrooms/{classroom.id}/students", headers=h)
    assert [s["name"] for s in r.json()] == ["张三", "李四"]
    r = await client.get(f"{API}/classrooms", headers=h)
    assert r.json()[0]["member_count"] == 2


async def test_roster_views_and_membership(client, ctx, db_session):
    """按班级 / 未分班筛选学生;加入与移出班级幂等,移出后学生仍在名单里。"""
    mgr = ctx["manager"]
    h = _auth(mgr)
    first = await _seed_classroom(db_session, owner_id=mgr.id, name="一班", students=2)
    second = await _seed_classroom(db_session, owner_id=mgr.id, name="二班", students=1)

    async def listed(**params) -> dict[str, list[str]]:
        r = await client.get(f"{API}/students", params=params, headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["total"] == len(body["items"])
        return {s["student_no"]: [c["name"] for c in s["classrooms"]] for s in body["items"]}

    assert await listed(classroom_id=first.id) == {"一班-000": ["一班"], "一班-001": ["一班"]}
    assert await listed(classroom_id=first.id, keyword="001") == {"一班-001": ["一班"]}
    assert await listed(unassigned=True) == {}

    r = await client.get(f"{API}/students", params={"keyword": "一班-000"}, headers=h)
    sid = r.json()["items"][0]["id"]
    for _ in range(2):
        r = await client.post(
            f"{API}/classrooms/{second.id}/students", json={"student_ids": [sid]}, headers=h
        )
        assert r.status_code == 200 and r.json()["member_count"] == 2, r.text
    assert (await listed(classroom_id=second.id))["一班-000"] == ["一班", "二班"]

    for classroom in (first, second, second):
        r = await client.delete(f"{API}/classrooms/{classroom.id}/students/{sid}", headers=h)
        assert r.status_code == 204, r.text
    assert await listed(unassigned=True) == {"一班-000": []}

    # 其他空间的学生不能加入本班
    foreign = Student(owner_type="user", owner_id=ctx["editor"].id, student_no="X1", name="外部")
    db_session.add(foreign)
    await db_session.commit()
    r = await client.post(
        f"{API}/classrooms/{first.id}/students", json={"student_ids": [foreign.id]}, headers=h
    )
    assert r.status_code == 422


async def test_edit_and_delete_student_and_classroom(client, ctx, db_session):
    """改名查重;布置过的学生不能删;删除班级保留学生与历史成绩里的班级名。"""
    _sid, h, _qs, _version, session = await _make_session(client, ctx, db_session)
    classroom_id = (await client.get(f"{API}/classrooms", headers=h)).json()[0]["id"]
    assigned = session["participants"][0]["student_id"]
    r = await client.post(f"{API}/students", json={"student_no": "N1", "name": "新生"}, headers=h)
    fresh = r.json()["id"]

    r = await client.patch(f"{API}/students/{fresh}", json={"student_no": "一班-000"}, headers=h)
    assert r.status_code == 409 and r.json()["code"] == "assessment.student_no_exists"
    r = await client.patch(f"{API}/students/{fresh}", json={"name": " 新同学 "}, headers=h)
    assert r.status_code == 200 and (r.json()["student_no"], r.json()["name"]) == ("N1", "新同学")

    r = await client.delete(f"{API}/students/{assigned}", headers=h)
    assert r.status_code == 409 and r.json()["code"] == "assessment.student_has_records"
    r = await client.delete(f"{API}/students/{fresh}", headers=h)
    assert r.status_code == 204

    await client.post(f"{API}/classrooms", json={"name": "二班"}, headers=h)
    r = await client.patch(f"{API}/classrooms/{classroom_id}", json={"name": "二班"}, headers=h)
    assert r.status_code == 409 and r.json()["code"] == "assessment.classroom_name_exists"
    r = await client.patch(f"{API}/classrooms/{classroom_id}", json={"name": "三班"}, headers=h)
    assert r.status_code == 200 and (r.json()["name"], r.json()["member_count"]) == ("三班", 2)

    r = await client.delete(f"{API}/classrooms/{classroom_id}", headers=h)
    assert r.status_code == 204
    r = await client.get(f"{API}/students", params={"unassigned": True}, headers=h)
    assert r.json()["total"] == 2
    db_session.expire_all()
    r = await client.get(f"{API}/assessment-sessions/{session['id']}", headers=h)
    assert {p["group_label"] for p in r.json()["participants"]} == {"一班"}


async def test_team_viewer_cannot_change_roster(client, ctx, db_session):
    """团队 viewer 对改名 / 删除 / 成员增减一律 403,非成员 404。"""
    team = await _seed_team(db_session, ctx, {"manager": "manager", "viewer": "viewer"})
    classroom = await _seed_team_roster(db_session, team)
    r = await client.get(f"{API}/students?owner=team:{team.id}", headers=_auth(ctx["viewer"]))
    sid = r.json()["items"][0]["id"]
    calls = [
        ("PATCH", f"/students/{sid}", {"name": "x"}),
        ("DELETE", f"/students/{sid}", None),
        ("PATCH", f"/classrooms/{classroom.id}", {"name": "x"}),
        ("DELETE", f"/classrooms/{classroom.id}", None),
        ("POST", f"/classrooms/{classroom.id}/students", {"student_ids": [sid]}),
        ("DELETE", f"/classrooms/{classroom.id}/students/{sid}", None),
    ]
    for actor, expected in (("viewer", 403), ("outsider", 404)):
        for method, path, body in calls:
            r = await client.request(method, f"{API}{path}", json=body, headers=_auth(ctx[actor]))
            assert r.status_code == expected, (actor, method, path, r.text)


# --------------------------------------------------------------------------- #
# 首次录分自动开始批改
# --------------------------------------------------------------------------- #
async def test_first_grade_auto_starts_grading_and_locks_settings(client, ctx, db_session):
    """无需手动“开始评分”:首笔录分自动进入录分中,之后错题设置锁定。"""
    sid, h, qs, version, session = await _make_session(client, ctx, db_session, scores=(40, 60))
    assert session["grading_status"] == "not_started"
    attempt = session["participants"][0]["attempts"][0]

    r = await _grade_attempt(client, sid, h, attempt, [(session["items"][0]["id"], 30)])
    assert r.status_code == 200, r.text
    r = await client.get(f"{API}/assessment-sessions/{session['id']}", headers=h)
    assert r.json()["grading_status"] == "in_progress"

    r = await client.patch(
        f"{API}/assessment-sessions/{session['id']}/settings",
        json={"settings": {"mistake_threshold": "0.5"}},
        headers=h,
    )
    assert r.status_code == 409
    # 统计在未定稿时即可反映已录成绩
    r = await client.get(f"{API}/assessment-sessions/{session['id']}/item-statistics", headers=h)
    stat0 = next(s for s in r.json()["items"] if s["item_id"] == session["items"][0]["id"])
    assert stat0["graded_count"] == 1 and Decimal(stat0["average_score"]) == Decimal("30.00")


async def test_item_statistics_expose_stem_preview(client, ctx, db_session):
    """统计与条目投影携带题干摘要,界面可显示“第 N 题 · 题干”而非内部 ID。"""
    sid, h, qs, version, session = await _make_session(client, ctx, db_session, scores=(40, 60))
    assert session["items"][0]["stem_preview"] == "Q0"
    r = await client.get(f"{API}/assessment-sessions/{session['id']}/item-statistics", headers=h)
    first = r.json()["items"][0]
    assert first["stem_preview"] == "Q0" and first["item_type"] == "single_choice"


async def test_reopen_finalized_grading_allows_edits_and_logs_event(client, ctx, db_session):
    """完成批改后可重新打开继续改分;每次重开记录操作人。"""
    from app.models.assessment import AssessmentEvent

    sid, h, qs, version, session = await _make_session(client, ctx, db_session, students=1, scores=(40, 60))
    items = session["items"]
    attempt = session["participants"][0]["attempts"][0]
    r = await _grade_attempt(client, sid, h, attempt, [(items[0]["id"], 40), (items[1]["id"], 60)])
    rev = r.json()["revision"]
    r = await client.post(f"{API}/assessment-sessions/{session['id']}/grading/finalize", headers=h)
    assert r.json()["grading_status"] == "finalized"
    r = await _grade_attempt(client, sid, h, attempt, [(items[0]["id"], 30)], expected_revision=rev)
    assert r.status_code == 409

    r = await client.post(f"{API}/assessment-sessions/{session['id']}/grading/reopen", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["grading_status"] == "in_progress"
    r = await _grade_attempt(client, sid, h, attempt, [(items[0]["id"], 30)], expected_revision=rev)
    assert r.status_code == 200, r.text
    # 未完成批改的任务不能“重新打开”
    r = await client.post(f"{API}/assessment-sessions/{session['id']}/grading/reopen", headers=h)
    assert r.status_code == 409

    events = (
        await db_session.execute(
            select(AssessmentEvent).where(AssessmentEvent.event_type == "grading_reopened")
        )
    ).scalars().all()
    assert len(events) == 1 and events[0].actor_id == ctx["manager"].id


# --------------------------------------------------------------------------- #
# 出席状态与批改用题目
# --------------------------------------------------------------------------- #
async def _set_attendance(client, headers, participation_id, status):
    return await client.patch(
        f"{API}/assessment-participations/{participation_id}/attendance",
        json={"attendance_status": status}, headers=headers,
    )


@pytest.mark.parametrize("status", ["absent", "not_submitted"])
async def test_ungraded_attendance_does_not_block_finalizing(client, ctx, db_session, status):
    """标为缺席或未交后不需要录分,列表进度的分母随之减少;完成批改后不能再改。"""
    sid, h, _qs, _v, session = await _make_session(client, ctx, db_session, students=2, scores=(10,))
    first, second = session["participants"]
    await _grade_attempt(client, sid, h, first["attempts"][0], [(session["items"][0]["id"], 10)])
    url = f"{API}/assessment-sessions/{session['id']}"
    r = await client.post(f"{url}/grading/finalize", headers=h)
    assert r.status_code == 409 and "缺席" in r.json()["detail"]

    r = await _set_attendance(client, h, second["id"], status)
    assert r.status_code == 200 and r.json()["attendance_status"] == status
    row = (await client.get(f"{API}/assessment-sessions", headers=h)).json()[0]
    counts = [row[f"{k}participant_count"] for k in ("", "gradable_", "graded_")]
    assert counts == [2, 1, 1]
    assert (await client.post(f"{url}/grading/finalize", headers=h)).status_code == 200
    assert (await _set_attendance(client, h, second["id"], "present")).status_code == 409


async def test_attendance_syncs_statistics_and_mistakes(client, ctx, db_session):
    """误打的 0 分在标为缺席后不计入统计和错题本;改回出席时一并恢复。"""
    sid, h, _qs, _v, session = await _make_session(client, ctx, db_session, students=1, scores=(10,))
    participant = session["participants"][0]
    await _grade_attempt(client, sid, h, participant["attempts"][0], [(session["items"][0]["id"], 0)])

    async def state():
        db_session.expire_all()
        r = await client.get(f"{API}/students/{participant['student_id']}/mistakes", headers=h)
        mistakes = len(r.json()["items"])
        stats = (await client.get(f"{API}/assessment-sessions/{session['id']}/item-statistics", headers=h)).json()
        return mistakes, stats["items"][0]["graded_count"]

    assert await state() == (1, 1)
    await _set_attendance(client, h, participant["id"], "excused")
    assert await state() == (0, 0)
    await _set_attendance(client, h, participant["id"], "present")
    assert await state() == (1, 1)


async def test_attendance_keeps_mistakes_from_other_sessions(client, ctx, db_session):
    sid, h, _qs, _v, session = await _make_session(client, ctx, db_session, students=1, scores=(10,))
    participant = session["participants"][0]
    r = await client.post(
        f"{API}/assessments/{session['assessment_id']}/sessions",
        json={"student_ids": [participant["student_id"]]}, headers=h,
    )
    again = r.json()
    for s in (session, again):
        await _grade_attempt(client, sid, h, s["participants"][0]["attempts"][0], [(s["items"][0]["id"], 0)])
    await _set_attendance(client, h, again["participants"][0]["id"], "absent")
    assert await db_session.scalar(select(func.count(StudentMistake.id))) == 1


async def test_grading_items_include_answers_for_graders_only(client, ctx, db_session):
    team = await _seed_team(db_session, ctx, {"manager": "manager", "viewer": "viewer"})
    _c, _v, session = await _team_session(client, ctx, db_session, team)
    url = f"{API}/assessment-sessions/{session['id']}/grading-items"
    r = await client.get(url, headers=_auth(ctx["manager"]))
    assert r.status_code == 200, r.text
    item = r.json()[0]
    assert item["answer"]["correct"] == "opt_a" and item["analysis"] == _rich_doc("因为 1+1=2")
    assert [o["label"] for o in item["options"]] == ["A", "B"]
    assert (await client.get(url, headers=_auth(ctx["viewer"]))).status_code == 403
    pid = session["participants"][0]["id"]
    assert (await _set_attendance(client, _auth(ctx["viewer"]), pid, "absent")).status_code == 403
    assert (await _set_attendance(client, _auth(ctx["outsider"]), pid, "absent")).status_code == 404
