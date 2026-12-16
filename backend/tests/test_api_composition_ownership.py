"""P3/P4/P6 组稿归属、跨题库组卷、不变量 I (W1–W3)、读时脱敏与协作者授权测试。"""
import uuid

import pytest

from app.core.permissions import SubjectRole
from app.core.security import create_access_token, get_password_hash
from app.models.question import Question, QuestionStatus, QuestionVisibility
from app.models.subject import Subject
from app.models.team import Team
from app.models.user import User


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _rich_doc(text: str) -> dict:
    return {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}],
    }


async def _make_user(db, username: str, *, is_superuser: bool = False) -> User:
    u = User(
        username=username,
        full_name=username,
        hashed_password=get_password_hash("password"),
        is_superuser=is_superuser,
        is_active=True,
    )
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return u


async def _make_subject(db, name: str, slug: str) -> Subject:
    s = Subject(name=name, slug=slug)
    db.add(s)
    await db.commit()
    await db.refresh(s)
    return s


async def _make_question(
    db,
    subject: Subject,
    creator: User | None,
    *,
    text: str = "1+1=?",
    visibility: str = QuestionVisibility.PUBLIC.value,
) -> Question:
    import json

    q = Question(
        subject_id=subject.id,
        q_type="free_response",
        content=json.dumps(_rich_doc(text), ensure_ascii=False),
        answer=json.dumps(_rich_doc("2"), ensure_ascii=False),
        difficulty=1,
        status=QuestionStatus.PUBLISHED.value,
        visibility=visibility,
        created_by=creator.id if creator else None,
        content_schema_version=2,
        content_revision=1,
    )
    db.add(q)
    await db.commit()
    await db.refresh(q)
    return q


@pytest.mark.asyncio
async def test_cross_bank_composition_and_no_bank_personal_creation(client, db_session, grant_role):
    alice = await _make_user(db_session, "alice_cb")
    bank_a = await _make_subject(db_session, "七上数学", "cb-7a")
    bank_b = await _make_subject(db_session, "八上数学", "cb-8a")

    # 没有任何题库的用户也能创建个人组稿与文件夹 (default_subject_id=NULL)
    res_f = await client.post(
        "/api/v1/folders", json={"name": "我的目录"}, headers=_auth(alice)
    )
    assert res_f.status_code == 201
    folder_id = res_f.json()["id"]

    res_c = await client.post(
        "/api/v1/compositions",
        json={"title": "跨库复习卷", "folder_id": folder_id},
        headers=_auth(alice),
    )
    assert res_c.status_code == 201
    comp = res_c.json()
    assert comp["default_subject_id"] is None
    assert comp["owner_type"] == "user"
    assert comp["owner_id"] == alice.id

    # 给 alice 两个题库权限并同时从两个题库选题加入同一份组稿
    await grant_role(alice, bank_a, SubjectRole.EDITOR)
    await grant_role(alice, bank_b, SubjectRole.EDITOR)
    qa = await _make_question(db_session, bank_a, alice, text="七上题")
    qb = await _make_question(db_session, bank_b, alice, text="八上题")

    res_nodes = await client.put(
        f"/api/v1/compositions/{comp['id']}/nodes",
        json={
            "expected_revision": comp["revision"],
            "nodes": [
                {"id": str(uuid.uuid4()), "node_kind": "block", "node_type": "question", "question_id": qa.id},
                {"id": str(uuid.uuid4()), "node_kind": "block", "node_type": "question", "question_id": qb.id},
            ],
        },
        headers=_auth(alice),
    )
    assert res_nodes.status_code == 200
    assert len(res_nodes.json()["nodes"]) == 2


@pytest.mark.asyncio
async def test_invariant_w1_w2_w3_redaction_and_export_block(client, db_session, grant_role):
    alice = await _make_user(db_session, "alice_inv")
    bob = await _make_user(db_session, "bob_inv")
    charlie = await _make_user(db_session, "charlie_inv")

    bank_a = await _make_subject(db_session, "数学A", "inv-a")
    bank_b = await _make_subject(db_session, "数学B", "inv-b")

    await grant_role(alice, bank_a, SubjectRole.MANAGER)
    await grant_role(alice, bank_b, SubjectRole.MANAGER)
    await grant_role(bob, bank_a, SubjectRole.EDITOR)
    # bob 没有 bank_b 权限；charlie 只有 bank_a 权限
    await grant_role(charlie, bank_a, SubjectRole.VIEWER)

    qa = await _make_question(db_session, bank_a, alice, text="A 题")
    qb = await _make_question(db_session, bank_b, alice, text="B 题")
    q_priv = await _make_question(
        db_session, bank_a, alice, text="私有题", visibility=QuestionVisibility.PRIVATE.value
    )

    # 创建团队并加入 bob
    team = (
        await client.post("/api/v1/teams", json={"name": "教研团队"}, headers=_auth(alice))
    ).json()
    tid = team["id"]
    await client.put(
        f"/api/v1/teams/{tid}/members/{bob.id}",
        json={"role": "editor"},
        headers=_auth(alice),
    )

    # 在团队下建组稿
    comp = (
        await client.post(
            "/api/v1/compositions",
            json={"title": "团队联考卷", "owner_type": "team", "owner_id": tid},
            headers=_auth(alice),
        )
    ).json()
    cid = comp["id"]

    # W1: 尝试把 bank_b 的题加入团队组稿 -> bob 缺 bank_b 权限 -> 422
    res_w1 = await client.put(
        f"/api/v1/compositions/{cid}/nodes",
        json={
            "expected_revision": comp["revision"],
            "nodes": [
                {"id": str(uuid.uuid4()), "node_kind": "block", "node_type": "question", "question_id": qb.id},
            ],
        },
        headers=_auth(alice),
    )
    assert res_w1.status_code == 422
    assert res_w1.json()["code"] == "composition.source_not_readable"

    # W1: 尝试把私有题加入团队组稿 -> 422
    res_priv = await client.put(
        f"/api/v1/compositions/{cid}/nodes",
        json={
            "expected_revision": comp["revision"],
            "nodes": [
                {"id": str(uuid.uuid4()), "node_kind": "block", "node_type": "question", "question_id": q_priv.id},
            ],
        },
        headers=_auth(alice),
    )
    assert res_priv.status_code == 422

    # 给 bob 开通 bank_b 权限后再加入 qa + qb -> 成功
    await grant_role(bob, bank_b, SubjectRole.VIEWER)
    res_ok = await client.put(
        f"/api/v1/compositions/{cid}/nodes",
        json={
            "expected_revision": comp["revision"],
            "nodes": [
                {"id": str(uuid.uuid4()), "node_kind": "block", "node_type": "question", "question_id": qa.id},
                {"id": str(uuid.uuid4()), "node_kind": "block", "node_type": "question", "question_id": qb.id},
            ],
        },
        headers=_auth(alice),
    )
    assert res_ok.status_code == 200
    rev = res_ok.json()["revision"]

    # W3: 拉 charlie 进团队 -> charlie 缺 bank_b -> 422
    res_w3 = await client.put(
        f"/api/v1/teams/{tid}/members/{charlie.id}",
        json={"role": "viewer"},
        headers=_auth(alice),
    )
    assert res_w3.status_code == 422
    assert res_w3.json()["code"] == "team.member_lacks_source_access"

    # W3 快捷补权: alice 是 bank_b 的 manager, 传 grant_missing_bank_viewer=True -> 成功
    res_w3_fix = await client.put(
        f"/api/v1/teams/{tid}/members/{charlie.id}",
        json={"role": "viewer", "grant_missing_bank_viewer": True},
        headers=_auth(alice),
    )
    assert res_w3_fix.status_code == 200

    # 定稿 v1
    res_ver = await client.post(
        f"/api/v1/compositions/{cid}/versions",
        json={"expected_revision": rev, "label": "v1"},
        headers=_auth(alice),
    )
    assert res_ver.status_code == 201

    # R1 撤权: 将 bob 移出 bank_b (不阻断) -> bob 读稿件时 qb 被脱敏, question-revisions 隐藏 qb, 导出报 422
    res_rm_bank = await client.delete(
        f"/api/v1/subjects/{bank_b.id}/members/{bob.id}",
        headers=_auth(alice),
    )
    assert res_rm_bank.status_code == 200

    res_bob_get = await client.get(f"/api/v1/compositions/{cid}", headers=_auth(bob))
    assert res_bob_get.status_code == 200
    nodes = res_bob_get.json()["nodes"]
    restricted_nodes = [n for n in nodes if n.get("restricted")]
    assert len(restricted_nodes) == 1
    assert restricted_nodes[0]["content"] is None
    assert restricted_nodes[0]["question_id"] is None

    # 子接口脱敏: question-revisions 不暴露 qb.id
    res_bob_revs = await client.get(
        f"/api/v1/compositions/{cid}/question-revisions", headers=_auth(bob)
    )
    assert res_bob_revs.status_code == 200
    assert [r["question_id"] for r in res_bob_revs.json()] == [qa.id]

    # 导出拒绝: 含受限内容返回 422 composition.export_restricted
    res_export = await client.post(
        f"/api/v1/compositions/{cid}/versions/1/export",
        json={"format": "docx"},
        headers=_auth(bob),
    )
    assert res_export.status_code == 422
    assert res_export.json()["code"] == "composition.export_restricted"

    # 恢复路径: bob 复制为新稿 (skip_restricted=True) -> 只包含可读节点 qa
    res_dup = await client.post(
        f"/api/v1/compositions/{cid}/duplicate",
        json={"target_owner_type": "user", "skip_restricted": True},
        headers=_auth(bob),
    )
    assert res_dup.status_code == 201
    dup_detail = (
        await client.get(f"/api/v1/compositions/{res_dup.json()['id']}", headers=_auth(bob))
    ).json()
    assert len(dup_detail["nodes"]) == 1
    assert dup_detail["nodes"][0]["question_id"] == qa.id


@pytest.mark.asyncio
async def test_grants_transfer_and_delete_constraints(client, db_session, grant_role):
    admin = await _make_user(db_session, "admin_gt", is_superuser=True)
    alice = await _make_user(db_session, "alice_gt")
    bob = await _make_user(db_session, "bob_gt")

    bank = await _make_subject(db_session, "物理", "gt-phy")
    await grant_role(alice, bank, SubjectRole.EDITOR)
    await grant_role(bob, bank, SubjectRole.VIEWER)

    comp = (
        await client.post(
            "/api/v1/compositions",
            json={"title": "个人物理卷", "default_subject_id": bank.id},
            headers=_auth(alice),
        )
    ).json()
    cid = comp["id"]

    # 授权 bob 为协作者 (editor)
    res_grant = await client.put(
        f"/api/v1/compositions/{cid}/grants",
        json={"principal_type": "user", "principal_id": bob.id, "role": "editor"},
        headers=_auth(alice),
    )
    assert res_grant.status_code == 200
    grant_id = res_grant.json()["id"]

    # bob 在 shared-with-me 中看得到该组稿
    res_shared = await client.get(
        "/api/v1/compositions?owner=shared-with-me", headers=_auth(bob)
    )
    assert res_shared.status_code == 200
    assert [c["id"] for c in res_shared.json()] == [cid]

    # 协作者不可再分享 (非 owner 返回 403)
    res_reshare = await client.put(
        f"/api/v1/compositions/{cid}/grants",
        json={"principal_type": "user", "principal_id": admin.id, "role": "viewer"},
        headers=_auth(bob),
    )
    assert res_reshare.status_code == 403

    # 硬删除仍持有组稿的用户 -> 409 user.has_owned_compositions
    res_del_user = await client.delete(f"/api/v1/users/{alice.id}", headers=_auth(admin))
    assert res_del_user.status_code == 409
    assert res_del_user.json()["code"] == "user.has_owned_compositions"

    # 撤销 bob 授权
    res_ungrant = await client.delete(
        f"/api/v1/compositions/{cid}/grants/{grant_id}", headers=_auth(alice)
    )
    assert res_ungrant.status_code == 204

    # 创建关联题库团队并尝试删除题库 -> 409 subject.has_legacy_team
    lt = Team(name="物理", legacy_subject_id=bank.id)
    db_session.add(lt)
    await db_session.commit()

    res_del_subj = await client.delete(f"/api/v1/subjects/{bank.id}", headers=_auth(admin))
    assert res_del_subj.status_code == 409
    assert res_del_subj.json()["code"] == "subject.has_legacy_team"
