import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.crud.crud_subject import subject as crud_subject
from app.models.agent import AgentRun
from app.models.composition import Composition, CompositionNode
from app.models.import_task import ImportTask
from app.models.knowledge_point import KnowledgePoint
from app.models.media_asset import (
    MediaAsset,
    MediaKind,
    MediaOwnerType,
    MediaPurpose,
    MediaReference,
)
from app.models.paper import Paper
from app.models.question import Question, QuestionType
from app.models.stimulus import Stimulus
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.subject_prompt import SubjectPrompt
from app.models.subject_setting import SubjectSetting
from app.models.tag import Tag
from app.models.tag_category import TagCategory
from app.models.user import User
from app.schemas.subject import SubjectCreate, SubjectUpdate


async def test_create_and_get(db_session):
    created = await crud_subject.create(
        db_session, obj_in=SubjectCreate(name="数学", slug="math")
    )

    assert created.id is not None
    fetched = await crud_subject.get(db_session, created.id)
    assert fetched is not None
    assert fetched.name == "数学"
    assert fetched.slug == "math"


async def test_get_multi(db_session):
    await crud_subject.create(db_session, obj_in=SubjectCreate(name="语文", slug="chinese"))
    await crud_subject.create(db_session, obj_in=SubjectCreate(name="英语", slug="english"))

    rows = await crud_subject.get_multi(db_session)

    assert {r.slug for r in rows} == {"chinese", "english"}


async def test_update(db_session):
    created = await crud_subject.create(
        db_session, obj_in=SubjectCreate(name="物理", slug="physics")
    )

    updated = await crud_subject.update(
        db_session, db_obj=created, obj_in=SubjectUpdate(name="高中物理")
    )

    assert updated.name == "高中物理"
    assert updated.slug == "physics"


async def test_remove(db_session):
    created = await crud_subject.create(
        db_session, obj_in=SubjectCreate(name="化学", slug="chemistry")
    )

    await crud_subject.remove(db_session, id=created.id)

    assert await crud_subject.get(db_session, created.id) is None


async def test_delete_subject_api_cleans_tags_and_all_fk_references(client, db_session):
    subject = await crud_subject.create(
        db_session, obj_in=SubjectCreate(name="生物", slug="biology")
    )
    admin = User(
        username="admin_del_subj",
        hashed_password="x",
        is_active=True,
        is_superuser=True,
        last_active_subject_id=subject.id,
    )
    db_session.add(admin)
    await db_session.flush()

    category = TagCategory(name="考试类型", subject_id=subject.id)
    db_session.add(category)
    await db_session.flush()

    tag1 = Tag(name="期中", subject_id=subject.id, category_id=category.id)
    tag2 = Tag(name="期末", subject_id=subject.id)
    db_session.add_all([tag1, tag2])

    kp_root = KnowledgePoint(name="细胞", slug="cell", subject_id=subject.id)
    db_session.add(kp_root)
    await db_session.flush()
    kp_child = KnowledgePoint(
        name="细胞膜", slug="membrane", subject_id=subject.id, parent_id=kp_root.id
    )
    db_session.add(kp_child)

    stimulus = Stimulus(subject_id=subject.id, content="阅读材料")
    db_session.add(stimulus)
    await db_session.flush()

    asset = MediaAsset(
        subject_id=subject.id,
        owner_user_id=admin.id,
        purpose=MediaPurpose.CONTENT.value,
        kind=MediaKind.IMAGE.value,
        sha256="a" * 64,
        mime="image/png",
        byte_size=128,
    )
    db_session.add(asset)
    await db_session.flush()

    db_session.add(
        MediaReference(
            asset_id=asset.id,
            owner_type=MediaOwnerType.STIMULUS.value,
            owner_id=stimulus.id,
        )
    )

    question = Question(
        content="题干",
        q_type=QuestionType.SINGLE_CHOICE,
        subject_id=subject.id,
        stimulus_id=stimulus.id,
        stimulus_position=0,
        tags=[tag1, tag2],
        knowledge_points=[kp_root, kp_child],
    )
    db_session.add(question)

    import_task = ImportTask(
        user_id=admin.id,
        subject_id=subject.id,
        file_path="/tmp/a.docx",
        original_filename="a.docx",
        file_type="docx",
    )
    paper = Paper(title="生物卷", subject_id=subject.id, owner_id=admin.id)
    agent_run = AgentRun(user_id=admin.id, subject_id=subject.id, surface="chat")
    member = SubjectMember(user_id=admin.id, subject_id=subject.id, role="manager")
    prompt = SubjectPrompt(subject_id=subject.id, key="extract", value="custom")
    setting = SubjectSetting(subject_id=subject.id, key="answer_space", value={"lines": 3})

    comp = Composition(
        title="组稿",
        owner_type="user",
        owner_id=admin.id,
        default_subject_id=subject.id,
        created_by=admin.id,
        updated_by=admin.id,
    )
    db_session.add_all([import_task, paper, agent_run, member, prompt, setting, comp])
    await db_session.commit()

    subject_id = subject.id
    stimulus_id = stimulus.id
    question_id = question.id
    asset_id = asset.id
    import_task_id = import_task.id
    paper_id = paper.id
    agent_run_id = agent_run.id
    admin_id = admin.id
    comp_id = comp.id

    headers = {"Authorization": f"Bearer {create_access_token(admin_id)}"}
    res = await client.delete(f"/api/v1/subjects/{subject_id}", headers=headers)

    assert res.status_code == 200, res.text
    assert res.json()["id"] == subject_id
    assert res.json()["name"] == "生物"

    db_session.expire_all()
    assert await db_session.get(Subject, subject_id) is None
    assert (await db_session.execute(select(Tag).where(Tag.subject_id == subject_id))).scalars().all() == []
    assert (await db_session.execute(select(TagCategory).where(TagCategory.subject_id == subject_id))).scalars().all() == []
    assert (await db_session.execute(select(KnowledgePoint).where(KnowledgePoint.subject_id == subject_id))).scalars().all() == []
    assert (await db_session.execute(select(Stimulus).where(Stimulus.subject_id == subject_id))).scalars().all() == []
    assert (
        await db_session.execute(
            select(MediaReference).where(
                MediaReference.owner_type == MediaOwnerType.STIMULUS.value,
                MediaReference.owner_id == stimulus_id,
            )
        )
    ).scalars().all() == []

    q_after = await db_session.get(Question, question_id)
    assert q_after is not None
    assert q_after.subject_id is None
    assert q_after.stimulus_id is None
    assert q_after.stimulus_position is None

    assert (await db_session.get(MediaAsset, asset_id)).subject_id is None
    assert (await db_session.get(ImportTask, import_task_id)).subject_id is None
    assert (await db_session.get(Paper, paper_id)).subject_id is None
    assert (await db_session.get(AgentRun, agent_run_id)).subject_id is None
    assert (await db_session.get(User, admin_id)).last_active_subject_id is None
    assert (await db_session.get(Composition, comp_id)).default_subject_id is None


async def test_delete_subject_rejected_when_stimulus_referenced_by_composition(client, db_session):
    subject = await crud_subject.create(
        db_session, obj_in=SubjectCreate(name="历史", slug="history")
    )
    admin = User(
        username="admin_stim_in_use",
        hashed_password="x",
        is_active=True,
        is_superuser=True,
    )
    db_session.add(admin)
    await db_session.flush()

    stimulus = Stimulus(subject_id=subject.id, content="史料阅读")
    comp = Composition(
        title="历史卷",
        owner_type="user",
        owner_id=admin.id,
        default_subject_id=subject.id,
        created_by=admin.id,
        updated_by=admin.id,
    )
    db_session.add_all([stimulus, comp])
    await db_session.flush()

    db_session.add(
        CompositionNode(
            id="node-qg-1",
            composition_id=comp.id,
            node_kind="module",
            node_type="question_group",
            position=0,
            content={"text": "史料阅读"},
            stimulus_id=stimulus.id,
            stimulus_revision=1,
        )
    )
    await db_session.commit()

    headers = {"Authorization": f"Bearer {create_access_token(admin.id)}"}
    res = await client.delete(f"/api/v1/subjects/{subject.id}", headers=headers)

    assert res.status_code == 409
    assert res.json()["code"] == "subject.stimulus_in_use"
    assert await db_session.get(Subject, subject.id) is not None


async def test_orm_delete_subject_cascades_tags(db_session):
    subject = Subject(name="地理", slug="geography")
    db_session.add(subject)
    await db_session.flush()
    db_session.add(Tag(name="地形", subject_id=subject.id))
    await db_session.commit()

    await db_session.delete(subject)
    await db_session.commit()

    assert await db_session.get(Subject, subject.id) is None
    assert (await db_session.execute(select(Tag).where(Tag.subject_id == subject.id))).scalars().all() == []
