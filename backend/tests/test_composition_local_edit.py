"""稿件内编辑题目(只改本稿)与题库更新冲突处理的契约测试。"""
import json
import uuid

import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.composition import CompositionEvent
from app.models.question import Question, QuestionType, QuestionVisibility
from app.models.stimulus import Stimulus
from app.models.subject import Subject
from app.models.user import User

API = "/api/v1"


def _uid() -> str:
    return str(uuid.uuid4())


def _rich_doc(text: str) -> dict:
    return {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]}


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id)}"}


def _question_node(question_id: int, nid: str | None = None, **extra) -> dict:
    return {
        "id": nid or _uid(), "node_kind": "block", "node_type": "question",
        "question_id": question_id, **extra,
    }


@pytest.fixture
async def ctx(db_session, grant_role):
    user = User(username="alice", full_name="alice", hashed_password="x", is_active=True)
    subject = Subject(name="数学", slug="math")
    db_session.add_all([user, subject])
    await db_session.commit()
    await grant_role(user, subject)
    return {"user": user, "subject": subject, "h": _auth(user), "sid": subject.id}


async def _seed_question(db_session, *, subject_id: int, stem="原题", revision=1, **kwargs) -> Question:
    q = Question(
        content=json.dumps(_rich_doc(stem), ensure_ascii=False),
        answer=json.dumps({"kind": "free_response", "reference": _rich_doc("答案")}, ensure_ascii=False),
        q_type=QuestionType.FREE_RESPONSE,
        subject_id=subject_id,
        difficulty=2,
        source="seed",
        content_revision=revision,
        **kwargs,
    )
    db_session.add(q)
    await db_session.commit()
    await db_session.refresh(q)
    return q


async def _create_composition(client, ctx) -> dict:
    r = await client.post(
        f"{API}/compositions", json={"title": "稿件", "default_subject_id": ctx["sid"]}, headers=ctx["h"],
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _put_nodes(client, ctx, comp_id, *, revision, nodes):
    return await client.put(
        f"{API}/compositions/{comp_id}/nodes",
        json={"expected_revision": revision, "nodes": nodes}, headers=ctx["h"],
    )


_PATH_MAP = {
    "question-nodes/edit": "edit-question-node",
    "question-nodes/acknowledge": "acknowledge-question-updates",
    "question-nodes/sync": "sync-question-nodes",
    "question-group-nodes/sync": "sync-question-group-nodes",
}


async def _post(client, ctx, comp_id, path, body):
    mapped = _PATH_MAP.get(path, path)
    return await client.post(
        f"{API}/compositions/{comp_id}/{mapped}",
        json=body, headers=ctx["h"],
    )


def _local_content(node: dict, stem: str) -> dict:
    return {**node["content"], "content": _rich_doc(stem), "difficulty": 4}


async def _comp_with_question(client, ctx, db_session, **kwargs):
    q = await _seed_question(db_session, subject_id=ctx["sid"], **kwargs)
    comp = await _create_composition(client, ctx)
    r = await _put_nodes(client, ctx, comp["id"], revision=1, nodes=[_question_node(q.id)])
    assert r.status_code == 200, r.text
    return q, comp, r.json()["nodes"][0]


async def _events(db_session, comp_id: int, event_type: str) -> list:
    result = await db_session.scalars(
        select(CompositionEvent).where(
            CompositionEvent.composition_id == comp_id, CompositionEvent.event_type == event_type,
        )
    )
    return list(result.all())


async def test_replace_nodes_saves_local_copy_without_touching_bank(client, ctx, db_session):
    q, comp, node = await _comp_with_question(client, ctx, db_session)

    local = _local_content(node, "本稿改过")
    r = await _put_nodes(client, ctx, comp["id"], revision=2, nodes=[
        _question_node(q.id, node["id"], content=local, content_locally_modified=True),
    ])
    assert r.status_code == 200, r.text
    saved = r.json()["nodes"][0]
    assert saved["content_locally_modified"] is True
    assert saved["content"]["content"] == _rich_doc("本稿改过")
    assert saved["content"]["difficulty"] == 4
    assert saved["question_revision"] == 1

    # 普通保存(不带 content)保留本地副本与标记。
    r = await _put_nodes(client, ctx, comp["id"], revision=3, nodes=[_question_node(q.id, node["id"])])
    kept = r.json()["nodes"][0]
    assert kept["content_locally_modified"] is True
    assert kept["content"]["content"] == _rich_doc("本稿改过")

    await db_session.refresh(q)
    assert json.loads(q.content) == _rich_doc("原题")


async def test_local_copy_cannot_change_question_type(client, ctx, db_session):
    q, comp, node = await _comp_with_question(client, ctx, db_session)
    local = {**node["content"], "q_type": "true_false", "answer": {"kind": "true_false", "value": True}}

    r = await _put_nodes(client, ctx, comp["id"], revision=2, nodes=[
        _question_node(q.id, node["id"], content=local, content_locally_modified=True),
    ])
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "composition.question_type_locked"

    r = await _post(client, ctx, comp["id"], "question-nodes/edit", {
        "expected_revision": 2, "node_id": node["id"], "content": local,
    })
    assert r.status_code == 422
    assert r.json()["code"] == "composition.question_type_locked"


async def test_local_copy_rejects_invalid_content(client, ctx, db_session):
    q, comp, node = await _comp_with_question(client, ctx, db_session)
    local = {**node["content"], "answer": {"kind": "single_choice", "option_id": "a"}}

    r = await _post(client, ctx, comp["id"], "question-nodes/edit", {
        "expected_revision": 2, "node_id": node["id"], "content": local,
    })
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "composition.question_content_invalid"
    assert r.json()["params"]["node"] == node["id"]


async def test_question_content_requires_local_flag(client, ctx, db_session):
    q, comp, node = await _comp_with_question(client, ctx, db_session)
    r = await _put_nodes(client, ctx, comp["id"], revision=2, nodes=[
        _question_node(q.id, node["id"], content=_local_content(node, "x")),
    ])
    assert r.status_code == 422


async def test_new_node_with_local_copy_keeps_it(client, ctx, db_session):
    """插入稿件 / 复制块会生成新节点 id:本地副本随之保留,而不是被题库内容重新冻结。"""
    q, comp, node = await _comp_with_question(client, ctx, db_session)
    local = _local_content(node, "克隆的本地修改")
    r = await _put_nodes(client, ctx, comp["id"], revision=2, nodes=[
        _question_node(q.id, node["id"]),
        _question_node(q.id, content=local, content_locally_modified=True),
    ])
    assert r.status_code == 200, r.text
    nodes = sorted(r.json()["nodes"], key=lambda n: n["position"])
    assert nodes[0]["content_locally_modified"] is False
    assert nodes[1]["content_locally_modified"] is True
    assert nodes[1]["content"]["content"] == _rich_doc("克隆的本地修改")


async def test_new_node_with_local_copy_still_checks_question_visibility(client, ctx, db_session):
    from app.models.team import Team, TeamMember
    from app.models.subject_member import SubjectMember

    other = User(username="team_peer", full_name="Peer", hashed_password="x", is_active=True)
    team = Team(name="共享组")
    db_session.add_all([other, team])
    await db_session.flush()
    db_session.add_all([
        TeamMember(team_id=team.id, user_id=ctx["user"].id, role="editor"),
        TeamMember(team_id=team.id, user_id=other.id, role="viewer"),
        SubjectMember(user_id=other.id, subject_id=ctx["sid"], role="viewer"),
    ])
    await db_session.commit()

    q = await _seed_question(
        db_session, subject_id=ctx["sid"], visibility=QuestionVisibility.PRIVATE.value,
        created_by=ctx["user"].id,
    )
    r_comp = await client.post(
        f"{API}/compositions",
        json={"title": "团队稿件", "owner_type": "team", "owner_id": team.id, "default_subject_id": ctx["sid"]},
        headers=ctx["h"],
    )
    assert r_comp.status_code == 201, r_comp.text
    comp = r_comp.json()
    content = {
        "content_schema_version": 0, "q_type": "free_response", "content": _rich_doc("x"),
        "answer": None, "difficulty": 1,
    }
    r = await _put_nodes(client, ctx, comp["id"], revision=1, nodes=[
        _question_node(q.id, content=content, content_locally_modified=True),
    ])
    assert r.status_code == 422
    assert r.json()["code"] == "composition.source_not_readable"


async def test_edit_question_node_records_event_and_checks_revision(client, ctx, db_session):
    q, comp, node = await _comp_with_question(client, ctx, db_session)
    body = {"expected_revision": 2, "node_id": node["id"], "content": _local_content(node, "单题保存")}

    r = await _post(client, ctx, comp["id"], "question-nodes/edit", body)
    assert r.status_code == 200, r.text
    assert r.json()["revision"] == 3
    edited = r.json()["nodes"][0]
    assert edited["content_locally_modified"] is True
    assert edited["content"]["content"] == _rich_doc("单题保存")
    assert len(await _events(db_session, comp["id"], "question_node_edited")) == 1

    r = await _post(client, ctx, comp["id"], "question-nodes/edit", body)
    assert r.status_code == 409


async def test_acknowledge_keeps_local_copy_until_next_bank_update(client, ctx, db_session):
    q, comp, node = await _comp_with_question(client, ctx, db_session)
    r = await _post(client, ctx, comp["id"], "question-nodes/edit", {
        "expected_revision": 2, "node_id": node["id"], "content": _local_content(node, "本地"),
    })
    assert r.status_code == 200

    q.content = json.dumps(_rich_doc("题库新版"), ensure_ascii=False)
    q.content_revision = 2
    db_session.add(q)
    await db_session.commit()

    r = await _post(client, ctx, comp["id"], "question-nodes/acknowledge", {
        "expected_revision": 3, "node_ids": [node["id"]],
    })
    assert r.status_code == 200, r.text
    acked = r.json()["nodes"][0]
    assert acked["question_revision"] == 2
    assert acked["content_locally_modified"] is True
    assert acked["content"]["content"] == _rich_doc("本地")
    events = await _events(db_session, comp["id"], "question_updates_ignored")
    assert events[0].payload["nodes"][0]["to_revision"] == 2

    status = await client.get(
        f"{API}/compositions/{comp['id']}/question-revisions",
        headers=ctx["h"],
    )
    assert status.json()[0]["current_revision"] == 2  # 与节点确认版本一致 → 不再 stale


async def test_sync_overwrites_local_copy_and_clears_flag(client, ctx, db_session):
    """“撤销本稿修改”:题库没有更新时同步也可执行,恢复为题库当前内容。"""
    q, comp, node = await _comp_with_question(client, ctx, db_session)
    await _post(client, ctx, comp["id"], "question-nodes/edit", {
        "expected_revision": 2, "node_id": node["id"], "content": _local_content(node, "本地"),
    })

    r = await _post(client, ctx, comp["id"], "question-nodes/sync", {
        "expected_revision": 3, "node_ids": [node["id"]],
    })
    assert r.status_code == 200, r.text
    synced = r.json()["nodes"][0]
    assert synced["content_locally_modified"] is False
    assert synced["content"]["content"] == _rich_doc("原题")
    events = await _events(db_session, comp["id"], "question_nodes_synced")
    assert events[-1].payload["discarded_local_node_ids"] == [node["id"]]


async def test_finalize_and_duplicate_carry_local_copy(client, ctx, db_session):
    q, comp, node = await _comp_with_question(client, ctx, db_session)
    await _post(client, ctx, comp["id"], "question-nodes/edit", {
        "expected_revision": 2, "node_id": node["id"], "content": _local_content(node, "定稿用"),
    })

    r = await _post(client, ctx, comp["id"], "versions", {"expected_revision": 3})
    assert r.status_code == 201, r.text
    snap_node = next(n for n in r.json()["snapshot"]["nodes"] if n["node_type"] == "question")
    assert snap_node["question"]["content"] == _rich_doc("定稿用")
    assert snap_node["question"]["locally_modified"] is True

    r = await _post(client, ctx, comp["id"], "duplicate", {})
    assert r.status_code == 201, r.text
    detail = await client.get(
        f"{API}/compositions/{r.json()['id']}", headers=ctx["h"],
    )
    copied = next(n for n in detail.json()["nodes"] if n["node_type"] == "question")
    assert copied["content_locally_modified"] is True
    assert copied["content"]["content"] == _rich_doc("定稿用")


# --------------------------------------------------------------------------- #
# 材料题小题
# --------------------------------------------------------------------------- #
async def _comp_with_group(client, ctx, db_session):
    stimulus = Stimulus(
        subject_id=ctx["sid"], content=json.dumps(_rich_doc("材料"), ensure_ascii=False),
        content_revision=1, created_by=ctx["user"].id,
    )
    db_session.add(stimulus)
    await db_session.commit()
    q1 = await _seed_question(db_session, subject_id=ctx["sid"], stem="小题一", stimulus_id=stimulus.id, stimulus_position=0)
    q2 = await _seed_question(db_session, subject_id=ctx["sid"], stem="小题二", stimulus_id=stimulus.id, stimulus_position=1)
    comp = await _create_composition(client, ctx)
    module_id = _uid()
    module = {"id": module_id, "node_kind": "module", "node_type": "question_group", "stimulus_id": stimulus.id}

    def child(qid, nid=None, **extra):
        return _question_node(qid, nid, parent_id=module_id, slot="body", **extra)

    r = await _put_nodes(client, ctx, comp["id"], revision=1, nodes=[module, child(q1.id), child(q2.id)])
    assert r.status_code == 200, r.text
    children = sorted(
        [n for n in r.json()["nodes"] if n["parent_id"] == module_id], key=lambda n: n["position"],
    )
    local = _local_content(children[0], "小题一本地")
    r = await _put_nodes(client, ctx, comp["id"], revision=2, nodes=[
        module,
        child(q1.id, children[0]["id"], content=local, content_locally_modified=True),
        child(q2.id, children[1]["id"]),
    ])
    assert r.status_code == 200, r.text
    edited = next(n for n in r.json()["nodes"] if n["id"] == children[0]["id"])
    assert edited["content_locally_modified"] is True

    q1.content_revision = 5
    q2.content = json.dumps(_rich_doc("小题二新版"), ensure_ascii=False)
    q2.content_revision = 5
    db_session.add_all([q1, q2])
    await db_session.commit()
    return comp, module_id, children


@pytest.mark.parametrize("mode", ["keep", "overwrite"])
async def test_group_sync_local_edits(client, ctx, db_session, mode):
    comp, module_id, children = await _comp_with_group(client, ctx, db_session)

    r = await _post(client, ctx, comp["id"], "question-group-nodes/sync", {
        "expected_revision": 3, "node_ids": [module_id], "local_edits": mode,
    })
    assert r.status_code == 200, r.text
    by_id = {n["id"]: n for n in r.json()["nodes"]}
    first, second = by_id[children[0]["id"]], by_id[children[1]["id"]]
    assert first["question_revision"] == 5
    assert second["content"]["content"] == _rich_doc("小题二新版")
    if mode == "keep":
        assert first["content_locally_modified"] is True
        assert first["content"]["content"] == _rich_doc("小题一本地")
    else:
        assert first["content_locally_modified"] is False
        assert first["content"]["content"] == _rich_doc("小题一")


async def test_sync_single_group_member_overwrites_only_that_member(client, ctx, db_session):
    comp, module_id, children = await _comp_with_group(client, ctx, db_session)

    r = await _post(client, ctx, comp["id"], "question-nodes/sync", {
        "expected_revision": 3, "node_ids": [children[0]["id"]],
    })
    assert r.status_code == 200, r.text
    by_id = {n["id"]: n for n in r.json()["nodes"]}
    first, second = by_id[children[0]["id"]], by_id[children[1]["id"]]
    assert first["content_locally_modified"] is False
    assert first["content"]["content"] == _rich_doc("小题一")
    assert first["question_revision"] == 5
    assert second["question_revision"] == 1  # 其他小题不受影响


async def test_sync_single_group_member_rejects_detached_question(client, ctx, db_session):
    comp, module_id, children = await _comp_with_group(client, ctx, db_session)
    q2 = await db_session.get(Question, children[1]["question_id"])
    q2.stimulus_id = None
    db_session.add(q2)
    await db_session.commit()

    r = await _post(client, ctx, comp["id"], "question-nodes/sync", {
        "expected_revision": 3, "node_ids": [children[1]["id"]],
    })
    assert r.status_code == 422, r.text
