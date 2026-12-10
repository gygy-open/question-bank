"""Undo for question deletes: POST /questions/batch-restore."""
from app.models.question import Question
from tests.test_api_permissions import API, _auth, _seed_question, ctx  # noqa: F401  (fixture re-export)


async def test_restore_undoes_delete_for_the_creator(client, db_session, ctx):
    q1 = await _seed_question(db_session, subject=ctx["math"], created_by=ctx["editor"])
    q2 = await _seed_question(db_session, subject=ctx["math"], created_by=ctx["editor"])
    headers = _auth(ctx["editor"])

    r = await client.post(f"{API}/questions/batch-delete", json={"ids": [q1.id, q2.id]}, headers=headers)
    assert r.status_code == 200 and r.json()["deleted_count"] == 2

    r = await client.post(f"{API}/questions/batch-restore", json={"ids": [q1.id, q2.id]}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"restored_count": 2, "restored_ids": sorted([q1.id, q2.id])}

    for q in (q1, q2):
        await db_session.refresh(q)
        assert q.deleted_at is None
    assert (await client.get(f"{API}/questions/{q1.id}", headers=headers)).status_code == 200


async def test_restore_skips_questions_the_user_could_not_delete(client, db_session, ctx):
    others = await _seed_question(db_session, subject=ctx["math"], created_by=ctx["manager"])
    own = await _seed_question(db_session, subject=ctx["math"], created_by=ctx["editor"])
    r = await client.post(f"{API}/questions/batch-delete", json={"ids": [others.id, own.id]}, headers=_auth(ctx["manager"]))
    assert r.json()["deleted_count"] == 2

    # The editor may only restore their own question; the outsider nothing; live questions are ignored.
    r = await client.post(f"{API}/questions/batch-restore", json={"ids": [others.id, own.id]}, headers=_auth(ctx["editor"]))
    assert r.json() == {"restored_count": 1, "restored_ids": [own.id]}
    r = await client.post(f"{API}/questions/batch-restore", json={"ids": [others.id]}, headers=_auth(ctx["outsider"]))
    assert r.json()["restored_count"] == 0
    r = await client.post(f"{API}/questions/batch-restore", json={"ids": [own.id]}, headers=_auth(ctx["editor"]))
    assert r.json()["restored_count"] == 0

    still_deleted = await db_session.get(Question, others.id)
    await db_session.refresh(still_deleted)
    assert still_deleted.deleted_at is not None
