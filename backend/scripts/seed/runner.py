"""开发数据 seed:可重复执行,已存在的数据会被跳过。

写入尽量走 Capability / Service / CRUD 层,与 API 写入路径一致(去重、权限、活动日志)。
"""
from __future__ import annotations

import io
import json
import logging
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import crud, schemas
from app.capabilities import ExecutionContext, Surface, run
from app.capabilities.assessments import (
    AssessmentCreateInput,
    AssignmentPreviewInput,
    AttendanceUpdateInput,
    ClassroomCreateInput,
    GradeAppendInput,
    SessionCreateInput,
    SessionRefInput,
    SessionSettingsUpdateInput,
    StudentBatchCreateInput,
    StudentBatchRow,
)
from app.capabilities.compositions import (
    CompositionCreateInput,
    CompositionFinalizeInput,
    CompositionReplaceNodesInput,
    CompositionUpdateInput,
)
from app.capabilities.errors import DuplicateSuspected
from app.capabilities.library import KnowledgePointCreateInput
from app.capabilities.submissions import AnswerSetInput, AttemptInput, PageAddInput, SuggestionConfirmInput
from app.crud.crud_user import user as crud_user
from app.models.ai_config import AIModel, AIProvider
from app.models.assessment import AssessmentSession, AssessmentVersion, AttendanceStatus, Classroom
from app.models.composition import Composition, CompositionNodeKind, CompositionVersion, OwnerType
from app.models.knowledge_point import KnowledgePoint
from app.models.question import Question, QuestionStatus
from app.models.stimulus import Stimulus
from app.models.subject import Subject
from app.models.submission import RecognitionStatus, RecognitionTask
from app.models.user import User
from app.schemas.ai_config import AIModelCreate, AIProviderCreate, AIProviderUpdate
from app.schemas.assessment import AssessmentSessionSettingsPatch
from app.schemas.composition import CompositionNodeInput
from app.schemas.stimulus import StimulusBundleCreate, StimulusBundleQuestion
from app.schemas.submission import AnswerContent, SubmissionReading
from app.schemas.user import UserCreate, UserUpdate
from app.services import ai_config_service, assessment_service, recognition_runner, recognition_service, stimulus_service

from . import data

logger = logging.getLogger("seed")

SECTIONS: tuple[str, ...] = (
    "admin", "subjects", "users", "ai", "taxonomy", "questions", "compositions", "assessments",
)
# --only 某段时自动带上它依赖的段(都是幂等的,重复执行无副作用)。
SECTION_DEPS: Dict[str, tuple[str, ...]] = {
    "users": ("subjects",),
    "taxonomy": ("subjects",),
    "questions": ("subjects", "taxonomy"),
    "compositions": ("subjects", "taxonomy", "questions"),
    # users:测试账号经题库成员身份获得团队角色,带上它们才能用 teacher 等账号查看任务。
    "assessments": ("users", "compositions"),
}
SOURCE_PREFIX = "seed:"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class SeedAIEnv(BaseSettings):
    """从环境变量 / backend/.env 读取的 AI 配置(前缀 SEED_)。"""

    model_config = SettingsConfigDict(env_prefix="SEED_", env_file=ENV_FILE, extra="ignore")

    openai_api_key: str = ""
    openai_base_url: str = ""
    openai_name: str = "OpenAI"
    openai_models: str = "gpt-4o-mini,text-embedding-3-small"

    gemini_api_key: str = ""
    gemini_base_url: str = ""
    gemini_name: str = "Gemini"
    gemini_models: str = "gemini-2.5-flash,text-embedding-004"

    # 全局激活模型(模型名);留空则按能力自动挑选。只在对应设置尚未配置时写入。
    ai_text_model: str = ""
    ai_vision_model: str = ""
    ai_embedding_model: str = ""


@dataclass
class SeedReport:
    created: Dict[str, int] = field(default_factory=dict)
    skipped: Dict[str, int] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)
    embedding_changed: bool = False

    def add(self, kind: str, created: bool) -> None:
        bucket = self.created if created else self.skipped
        bucket[kind] = bucket.get(kind, 0) + 1

    def summary(self) -> str:
        kinds = sorted(set(self.created) | set(self.skipped))
        lines = [f"  {k:<20} created={self.created.get(k, 0):<4} skipped={self.skipped.get(k, 0)}" for k in kinds]
        return "\n".join(lines + [f"  note: {n}" for n in self.notes])


def resolve_sections(only: Optional[Sequence[str]]) -> List[str]:
    if not only:
        return list(SECTIONS)
    wanted: set[str] = set()
    stack = list(only)
    while stack:
        name = stack.pop()
        if name not in SECTIONS:
            raise ValueError(f"Unknown seed section: {name} (choose from {', '.join(SECTIONS)})")
        if name not in wanted:
            wanted.add(name)
            stack.extend(SECTION_DEPS.get(name, ()))
    return [s for s in SECTIONS if s in wanted]


class Seeder:
    def __init__(self, db: AsyncSession, report: SeedReport) -> None:
        self.db = db
        self.report = report
        self.actor: Optional[User] = None
        self.subjects: Dict[str, Subject] = {}

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    def ctx(self, subject_id: Optional[int] = None) -> ExecutionContext:
        assert self.actor is not None
        return ExecutionContext(db=self.db, actor=self.actor, surface=Surface.WORKER, subject_id=subject_id)

    async def _reload_actor(self) -> None:
        assert self.actor is not None
        self.actor = await crud_user.get_with_memberships(self.db, id=self.actor.id)

    async def _load_subjects(self) -> None:
        if self.subjects:
            return
        for item in data.SUBJECTS:
            subject = await self._find_subject(item["slug"], item["name"])
            if subject is None:
                raise RuntimeError(f"Subject '{item['slug']}' is missing; run the 'subjects' section first")
            self.subjects[item["slug"]] = subject

    async def _find_subject(self, slug: str, name: str) -> Optional[Subject]:
        found = await self.db.scalar(select(Subject).where(Subject.slug == slug))
        return found or await self.db.scalar(select(Subject).where(Subject.name == name))

    # ------------------------------------------------------------------ #
    # sections
    # ------------------------------------------------------------------ #
    async def seed_admin(self, username: str, password: str) -> User:
        user = await crud_user.get_by_username(self.db, username=username)
        if user is None:
            user = await crud_user.create(
                self.db,
                obj_in=UserCreate(
                    username=username, password=password, is_superuser=True, is_active=True
                ),
            )
            logger.info("Created superuser %s", username)
            self.report.add("superuser", True)
        else:
            if not user.is_superuser:
                self.report.notes.append(f"user '{username}' exists but is not a superuser")
            self.report.add("superuser", False)
        self.actor = await crud_user.get_with_memberships(self.db, id=user.id)
        return user

    async def seed_subjects(self) -> None:
        assert self.actor is not None
        for item in data.SUBJECTS:
            subject = await self._find_subject(item["slug"], item["name"])
            created = subject is None
            if subject is None:
                subject = await crud.subject.create(
                    self.db,
                    obj_in=schemas.SubjectCreate(
                        name=item["name"], slug=item["slug"], description=item["description"]
                    ),
                    user_id=self.actor.id,
                )
                logger.info("Created subject %s", item["name"])
            self.report.add("subject", created)
            self.subjects[item["slug"]] = subject
        # 默认落到第一个学科,打开前端就不会停在 onboarding。
        first = self.subjects[data.SUBJECTS[0]["slug"]]
        if self.actor.last_active_subject_id is None:
            await crud_user.update(
                self.db, db_obj=self.actor, obj_in=UserUpdate(last_active_subject_id=first.id)
            )
            await self._reload_actor()

    async def seed_users(self) -> None:
        await self._load_subjects()
        first = self.subjects[data.SUBJECTS[0]["slug"]]
        for item in data.USERS:
            user = await crud_user.get_by_username(self.db, username=item["username"])
            created = user is None
            if user is None:
                user = await crud_user.create(
                    self.db,
                    obj_in=UserCreate(
                        username=item["username"],
                        full_name=item["full_name"],
                        password=data.DEFAULT_PASSWORD,
                        last_active_subject_id=first.id if item["roles"] else None,
                    ),
                )
                logger.info("Created user %s", item["username"])
            self.report.add("user", created)
            for slug, role in item["roles"].items():
                subject = self.subjects[slug]
                if await crud.subject_member.get(self.db, user_id=user.id, subject_id=subject.id):
                    self.report.add("subject_member", False)
                    continue
                await crud.subject_member.set_role(self.db, user_id=user.id, subject_id=subject.id, role=role)
                self.report.add("subject_member", True)

    async def seed_taxonomy(self) -> None:
        await self._load_subjects()
        for slug, tree in data.KNOWLEDGE_TREES.items():
            subject = self.subjects[slug]
            for level1, children in tree.items():
                l1 = await self._knowledge_point(subject.id, level1, None)
                for level2, leaves in children.items():
                    l2 = await self._knowledge_point(subject.id, level2, l1.id)
                    for leaf in leaves:
                        await self._knowledge_point(subject.id, leaf, l2.id)

        for subject in self.subjects.values():
            for category_name, tag_names in data.TAG_GROUPS.items():
                category_id = await self._tag_category(subject.id, category_name) if category_name else None
                for name in tag_names:
                    if await crud.tag.get_by_name_in_subject(self.db, name=name, subject_id=subject.id):
                        self.report.add("tag", False)
                        continue
                    await run(
                        "tag.create",
                        self.ctx(subject.id),
                        schemas.TagCreate(name=name, subject_id=subject.id, category_id=category_id),
                    )
                    self.report.add("tag", True)

    async def _knowledge_point(self, subject_id: int, name: str, parent_id: Optional[int]) -> KnowledgePoint:
        existing = await self.db.scalar(
            select(KnowledgePoint).where(
                KnowledgePoint.subject_id == subject_id,
                KnowledgePoint.name == name,
                KnowledgePoint.parent_id.is_(None) if parent_id is None else KnowledgePoint.parent_id == parent_id,
            )
        )
        if existing is not None:
            self.report.add("knowledge_point", False)
            return existing
        kp = await run(
            "knowledge_point.create",
            self.ctx(subject_id),
            KnowledgePointCreateInput(subject_id=subject_id, name=name, parent_id=parent_id),
        )
        self.report.add("knowledge_point", True)
        return kp

    async def _tag_category(self, subject_id: int, name: str) -> int:
        category = await crud.tag_category.get_by_name_in_subject(self.db, name=name, subject_id=subject_id)
        if category is None:
            category = await crud.tag_category.create(
                self.db, obj_in=schemas.TagCategoryCreate(name=name, subject_id=subject_id)
            )
            self.report.add("tag_category", True)
        else:
            self.report.add("tag_category", False)
        return category.id

    async def seed_questions(self) -> None:
        await self._load_subjects()
        for slug, items in data.QUESTIONS.items():
            subject = self.subjects[slug]
            for item in items:
                if await self.find_question(subject.id, item["key"]) is not None:
                    self.report.add("question", False)
                    continue
                question_in = await self._question_create(subject.id, item)
                try:
                    await run("question.create", self.ctx(subject.id), question_in)
                except DuplicateSuspected:
                    self.report.notes.append(f"question '{item['key']}' skipped: similar question already exists")
                    self.report.add("question", False)
                    continue
                self.report.add("question", True)

        for slug, stimuli in data.STIMULI.items():
            subject = self.subjects[slug]
            for stim in stimuli:
                if await self.find_stimulus(subject.id, stim["key"]) is not None:
                    self.report.add("stimulus", False)
                    continue
                payload = StimulusBundleCreate(
                    content=stim["content"],
                    status=QuestionStatus.PUBLISHED,
                    source=SOURCE_PREFIX + stim["key"],
                    questions=[
                        StimulusBundleQuestion(create=await self._question_create(subject.id, q))
                        for q in stim["questions"]
                    ],
                )
                assert self.actor is not None
                await stimulus_service.save_bundle(self.db, subject_id=subject.id, payload=payload, actor=self.actor)
                self.report.add("stimulus", True)

    async def find_question(self, subject_id: int, key: str) -> Optional[Question]:
        return await self.db.scalar(
            select(Question).where(
                Question.subject_id == subject_id,
                Question.source == SOURCE_PREFIX + key,
                Question.deleted_at.is_(None),
            )
        )

    async def find_stimulus(self, subject_id: int, key: str) -> Optional[Stimulus]:
        return await self.db.scalar(
            select(Stimulus).where(
                Stimulus.subject_id == subject_id,
                Stimulus.source == SOURCE_PREFIX + key,
                Stimulus.deleted_at.is_(None),
            )
        )

    async def _question_create(self, subject_id: int, item: data.SeedQuestion) -> schemas.QuestionCreate:
        kp_ids = await self._ids_by_name(KnowledgePoint, subject_id, item.get("knowledge_points", []))
        tag_ids: List[int] = []
        for name in item.get("tags", []):
            tag = await crud.tag.get_by_name_in_subject(self.db, name=name, subject_id=subject_id)
            if tag is None:
                raise RuntimeError(f"Tag '{name}' is missing; run the 'taxonomy' section first")
            tag_ids.append(tag.id)
        return schemas.QuestionCreate(
            subject_id=subject_id,
            q_type=item["q_type"],
            difficulty=item.get("difficulty", 1),
            status=QuestionStatus.PUBLISHED,
            content=item["content"],
            options=item.get("options"),
            answer=item.get("answer"),
            analysis=item.get("analysis"),
            source=SOURCE_PREFIX + item["key"],
            knowledge_point_ids=kp_ids,
            tag_ids=tag_ids,
        )

    async def _ids_by_name(self, model: Any, subject_id: int, names: Iterable[str]) -> List[int]:
        ids: List[int] = []
        for name in names:
            found = await self.db.scalar(
                select(model.id).where(model.subject_id == subject_id, model.name == name).limit(1)
            )
            if found is None:
                raise RuntimeError(f"{model.__name__} '{name}' is missing; run the 'taxonomy' section first")
            ids.append(found)
        return ids

    async def seed_compositions(self) -> None:
        from app.models.team import Team

        # 确保已完成管理员初始化，后续创建团队与执行组稿 capability 均依赖 self.actor
        assert self.actor is not None
        await self._load_subjects()
        for slug, comps in data.COMPOSITIONS.items():
            subject = self.subjects[slug]
            # 为样例题库准备一个关联题库团队用于承载共享样例组稿
            team = await self.db.scalar(
                select(Team).where(Team.legacy_subject_id == subject.id, Team.deleted_at.is_(None))
            )
            if team is None:
                # 使用当前超级管理员作为样例团队的创建人
                team = Team(name=subject.name, legacy_subject_id=subject.id, created_by=self.actor.id)
                self.db.add(team)
                await self.db.flush()

            for comp_data in comps:
                exists = await self.db.scalar(
                    select(Composition.id).where(
                        Composition.owner_type == OwnerType.TEAM.value,
                        Composition.owner_id == team.id,
                        Composition.title == comp_data["title"],
                        Composition.deleted_at.is_(None),
                    )
                )
                if exists is not None:
                    self.report.add("composition", False)
                    continue
                items = await self._composition_nodes(subject.id, comp_data)
                comp = await run(
                    "composition.create",
                    self.ctx(subject.id),
                    CompositionCreateInput(
                        owner_type=OwnerType.TEAM,
                        owner_id=team.id,
                        default_subject_id=subject.id,
                        title=comp_data["title"],
                        description=comp_data["description"],
                    ),
                )
                await run(
                    "composition.replace_nodes",
                    self.ctx(subject.id),
                    CompositionReplaceNodesInput(
                        composition_id=comp.id, expected_revision=comp.revision, nodes=items
                    ),
                )
                await self.db.refresh(comp)
                await run(
                    "composition.update",
                    self.ctx(subject.id),
                    CompositionUpdateInput(
                        composition_id=comp.id,
                        expected_revision=comp.revision,
                        numbering_enabled=True,
                        scoring_enabled=True,
                    ),
                )
                self.report.add("composition", True)

    async def _composition_nodes(self, subject_id: int, comp_data: data.SeedComposition) -> List[CompositionNodeInput]:
        nodes: List[CompositionNodeInput] = []

        def question_node(question: Question, parent_id: Optional[str] = None) -> CompositionNodeInput:
            if question.q_type == "option_matching":
                # 选项匹配题按空位赋分。
                answer = json.loads(question.answer) if isinstance(question.answer, str) else question.answer
                props = {"slots": {slot["id"]: {"score": 1} for slot in (answer or {}).get("slots", [])}}
            else:
                props = {"score": data.SCORE_BY_TYPE.get(question.q_type, 5)}
            return CompositionNodeInput(
                id=str(uuid.uuid4()),
                parent_id=parent_id,
                slot="body" if parent_id else None,
                node_kind=CompositionNodeKind.BLOCK,
                node_type="question",
                question_id=question.id,
                props=props,
            )

        for heading, keys in comp_data["sections"]:
            nodes.append(
                CompositionNodeInput(
                    id=str(uuid.uuid4()),
                    node_kind=CompositionNodeKind.BLOCK,
                    node_type="heading",
                    content=data.doc(heading),
                    props={"level": 2},
                )
            )
            for key in keys:
                if key.startswith(data.STIMULUS_PREFIX):
                    stim_key = key[len(data.STIMULUS_PREFIX):]
                    stimulus = await self.find_stimulus(subject_id, stim_key)
                    if stimulus is None:
                        raise RuntimeError(f"Seed stimulus '{stim_key}' not found")
                    group_id = str(uuid.uuid4())
                    nodes.append(
                        CompositionNodeInput(
                            id=group_id,
                            node_kind=CompositionNodeKind.MODULE,
                            node_type="question_group",
                            stimulus_id=stimulus.id,
                        )
                    )
                    members = await self.db.scalars(
                        select(Question)
                        .where(Question.stimulus_id == stimulus.id, Question.deleted_at.is_(None))
                        .order_by(Question.stimulus_position)
                    )
                    nodes.extend(question_node(q, group_id) for q in members)
                    continue
                question = await self.find_question(subject_id, key)
                if question is None:
                    raise RuntimeError(f"Seed question '{key}' not found")
                nodes.append(question_node(question))
        return nodes

    async def seed_assessments(self) -> None:
        """教学闭环示例:名册 → 平时作业(记错题)→ 示例组卷定稿 → 布置三个任务 → 录分 → AI 阅卷。

        错题本、统计与个人学情都由录分流程实时产生,这里不直接写入。
        """
        await self._load_subjects()
        comp = await self._assessment_composition()
        if comp is None:
            self.report.notes.append("assessments skipped: sample composition not found")
            return
        # 名册与任务归属组卷所在的团队空间,满足“稿件须对目标团队可读”的布置前提。
        team_id = comp.owner_id
        students = await self._seed_students(team_id)
        classrooms = await self._seed_classrooms(team_id)
        # 平时作业不依赖稿件,示例组卷被改过也照常写入。
        await self._seed_homework(team_id, classrooms)
        await self._seed_sessions(comp, team_id, students, classrooms)
        # 复用上面任务的评测,须在其后执行。
        await self._seed_ai_grading(team_id, classrooms)

    async def _seed_sessions(
        self, comp: Composition, team_id: int, students: Dict[str, int], classrooms: Dict[str, int]
    ) -> None:
        """用示例组卷布置三个任务并录分。"""
        # 按任务名判重;全部已存在时不再定稿,避免重复执行产生多余的版本。
        existing: Dict[str, AssessmentSession] = {
            s.name: s
            for s in await self.db.scalars(
                select(AssessmentSession)
                .where(
                    AssessmentSession.owner_type == OwnerType.TEAM.value,
                    AssessmentSession.owner_id == team_id,
                    AssessmentSession.name.in_([item["name"] for item in data.SESSIONS]),
                )
                .order_by(AssessmentSession.id)
            )
        }
        pending = [item for item in data.SESSIONS if item["name"] not in existing]
        for _ in range(len(data.SESSIONS) - len(pending)):
            self.report.add("assessment_session", False)
        if not pending:
            return

        # 复用已有示例任务的评测;一个都没有时由第一个待建任务新建。
        assessment_id: Optional[int] = None
        if existing:
            assessment_id = await self.db.scalar(
                select(AssessmentVersion.assessment_id).where(
                    AssessmentVersion.id == next(iter(existing.values())).version_id
                )
            )
        version_id: Optional[int] = None
        if assessment_id is None:
            version_id = await self._assessment_version(comp)
            if version_id is None:
                self.report.notes.append("assessments skipped: sample composition was modified")
                return

        for item in pending:
            audience: Dict[str, Any] = {
                "purpose": item["purpose"],
                "classroom_ids": [classrooms[name] for name in item["classrooms"]],
                "student_ids": [students[no] for no in item["students"]],
                "session_name": item["name"],
            }
            if assessment_id is None:
                assert version_id is not None
                session = await run(
                    "assessment.create_assessment",
                    self.ctx(),
                    AssessmentCreateInput(
                        owner_type=OwnerType.TEAM,
                        owner_id=team_id,
                        title=comp.title,
                        composition_version_id=version_id,
                        **audience,
                    ),
                )
                assessment_id = session["assessment_id"]
            else:
                session = await run(
                    "assessment.create_session",
                    self.ctx(),
                    SessionCreateInput(assessment_id=assessment_id, **audience),
                )
            await self._seed_grades(session, item)
            self.report.add("assessment_session", True)

    async def _seed_homework(self, team_id: int, classrooms: Dict[str, int]) -> None:
        """题目不在系统里的平时作业:按编号布置,再记错题与未交。按名称判重。"""
        subject_id = self.subjects[data.ASSESSMENT_PAPER[0]].id
        for item in data.HOMEWORK:
            existing = await self.db.scalar(
                select(AssessmentSession.id).where(
                    AssessmentSession.owner_type == OwnerType.TEAM.value,
                    AssessmentSession.owner_id == team_id,
                    AssessmentSession.name == item["name"],
                )
            )
            self.report.add("homework", existing is None)
            if existing is not None:
                continue
            knowledge_point_ids = await self.db.scalars(
                select(KnowledgePoint.id).where(
                    KnowledgePoint.subject_id == subject_id,
                    KnowledgePoint.name.in_(item["knowledge_points"]),
                )
            )
            session = await run(
                "assessment.create_assessment",
                self.ctx(),
                AssessmentCreateInput(
                    owner_type=OwnerType.TEAM,
                    owner_id=team_id,
                    title=item["name"],
                    question_labels=item["labels"],
                    knowledge_point_ids=list(knowledge_point_ids),
                    purpose="homework",
                    classroom_ids=[classrooms[name] for name in item["classrooms"]],
                    session_name=item["name"],
                ),
            )
            await self._seed_marks(session, item)

    async def _seed_marks(self, session: Dict[str, Any], item: data.SeedHomework) -> None:
        for participant in session["participants"]:
            student_no = participant["identifier"]
            if student_no in item["not_submitted"]:
                await run(
                    "assessment.set_attendance",
                    self.ctx(),
                    AttendanceUpdateInput(
                        participation_id=participant["id"],
                        attendance_status=AttendanceStatus.NOT_SUBMITTED,
                    ),
                )
                continue
            marks = item["marks"].get(student_no)
            if marks is None:
                continue
            wrong, half = marks
            attempt = participant["attempts"][-1]
            await run(
                "assessment.append_grades",
                self.ctx(),
                GradeAppendInput(
                    attempt_id=attempt["attempt_id"],
                    expected_revision=attempt["revision"],
                    items=[
                        {
                            "item_id": question["id"],
                            "score": 0 if question["label"] in wrong else 0.5 if question["label"] in half else 1,
                        }
                        for question in session["items"]
                    ],
                ),
            )

    async def _assessment_composition(self) -> Optional[Composition]:
        """定位布置用的示例组卷(与 seed_compositions 的判重条件一致)。"""
        from app.models.team import Team

        slug, title = data.ASSESSMENT_PAPER
        return await self.db.scalar(
            select(Composition)
            .join(Team, Team.id == Composition.owner_id)
            .where(
                Composition.owner_type == OwnerType.TEAM.value,
                Composition.title == title,
                Composition.deleted_at.is_(None),
                Team.legacy_subject_id == self.subjects[slug].id,
                Team.deleted_at.is_(None),
            )
            .order_by(Composition.id)
            .limit(1)
        )

    async def _seed_students(self, team_id: int) -> Dict[str, int]:
        """补齐示例学生,返回 学号 -> student id。"""
        result = await run(
            "assessment.create_students_batch",
            self.ctx(),
            StudentBatchCreateInput(
                owner_type=OwnerType.TEAM,
                owner_id=team_id,
                students=[StudentBatchRow(**row) for row in data.STUDENTS],
            ),
        )
        for index in range(len(data.STUDENTS)):
            self.report.add("student", index < result["created_count"])
        return {student.student_no: student.id for student in result["items"]}

    async def _seed_classrooms(self, team_id: int) -> Dict[str, int]:
        """新建缺少的示例班级并加入成员,返回 班级名 -> classroom id;已有班级的成员保持原样。"""
        names = {row["student_no"]: row["name"] for row in data.STUDENTS}
        ids: Dict[str, int] = {}
        for classroom_name, member_nos in data.CLASSROOMS.items():
            classroom_id = await self.db.scalar(
                select(Classroom.id).where(
                    Classroom.owner_type == OwnerType.TEAM.value,
                    Classroom.owner_id == team_id,
                    Classroom.name == classroom_name,
                )
            )
            created = classroom_id is None
            if classroom_id is None:
                classroom = await run(
                    "assessment.create_classroom",
                    self.ctx(),
                    ClassroomCreateInput(owner_type=OwnerType.TEAM, owner_id=team_id, name=classroom_name),
                )
                classroom_id = classroom["id"]
                # 学号已存在时批量接口会复用原档案,这里只起“加入班级”的作用。
                await run(
                    "assessment.create_students_batch",
                    self.ctx(),
                    StudentBatchCreateInput(
                        owner_type=OwnerType.TEAM,
                        owner_id=team_id,
                        students=[StudentBatchRow(student_no=no, name=names[no]) for no in member_nos],
                        classroom_id=classroom_id,
                    ),
                )
            self.report.add("classroom", created)
            ids[classroom_name] = classroom_id
        return ids

    async def _assessment_version(self, comp: Composition) -> Optional[int]:
        """取示例组卷的最新定稿(没有则定稿);题目或分值与 seed 数据不一致时返回 None。

        示例成绩按题目顺序写死,组卷被手动改过后就对不上了,此时跳过而不是写入错位的分数。
        """
        version_id = await self.db.scalar(
            select(CompositionVersion.id)
            .where(CompositionVersion.composition_id == comp.id)
            .order_by(CompositionVersion.version_no.desc())
            .limit(1)
        )
        if version_id is None:
            version = await run(
                "composition.finalize_version",
                self.ctx(),
                CompositionFinalizeInput(composition_id=comp.id, expected_revision=comp.revision),
            )
            version_id = version.id

        slug, title = data.ASSESSMENT_PAPER
        paper = next(c for c in data.COMPOSITIONS[slug] if c["title"] == title)
        expected: List[tuple[int, int]] = []
        for _, keys in paper["sections"]:
            for key in keys:
                question = await self.find_question(self.subjects[slug].id, key)
                if question is None:
                    return None
                expected.append((question.id, data.SCORE_BY_TYPE[question.q_type]))
        preview = await run(
            "assessment.preview_assignment",
            self.ctx(),
            AssignmentPreviewInput(composition_version_id=version_id),
        )
        actual = [(row["source_question_id"], row["max_score"]) for row in preview["items"]]
        return version_id if actual == expected else None

    async def _seed_grades(self, session: Dict[str, Any], item: data.SeedSession) -> None:
        """按学号录入一个任务的成绩;首次录分会自动进入“录分中”。"""
        for participant in session["participants"]:
            row = item["scores"].get(participant["identifier"])
            if row is None:
                continue
            attempt = participant["attempts"][-1]
            await run(
                "assessment.append_grades",
                self.ctx(),
                GradeAppendInput(
                    attempt_id=attempt["attempt_id"],
                    expected_revision=attempt["revision"],
                    items=[
                        {"item_id": question["id"], "score": score}
                        for question, score in zip(session["items"], row, strict=True)
                        if score is not None
                    ],
                ),
            )
        if item["finalize"]:
            await run("assessment.finalize_grading", self.ctx(), SessionRefInput(session_id=session["id"]))

    async def _seed_ai_grading(self, team_id: int, classrooms: Dict[str, int]) -> None:
        """开启 AI 阅卷的示例作业,按名称判重。

        识别结果按 worker 的判分逻辑直接写入,不调用 AI 服务;识别任务标为已完成 / 失败,worker 不会再处理。
        之后的确认、更正作答与改分都走能力层,与老师在批改页的操作一致。
        """
        item = data.AI_GRADING
        existing = await self.db.scalar(
            select(AssessmentSession.id).where(
                AssessmentSession.owner_type == OwnerType.TEAM.value,
                AssessmentSession.owner_id == team_id,
                AssessmentSession.name == item["name"],
            )
        )
        self.report.add("ai_grading_session", existing is None)
        if existing is not None:
            return
        assessment_id = await self.db.scalar(
            select(AssessmentVersion.assessment_id)
            .join(AssessmentSession, AssessmentSession.version_id == AssessmentVersion.id)
            .where(
                AssessmentSession.owner_type == OwnerType.TEAM.value,
                AssessmentSession.owner_id == team_id,
                AssessmentSession.name.in_([s["name"] for s in data.SESSIONS]),
            )
            .limit(1)
        )
        if assessment_id is None:
            self.report.notes.append("ai grading skipped: sample sessions not found")
            return

        session = await run(
            "assessment.create_session",
            self.ctx(),
            SessionCreateInput(
                assessment_id=assessment_id,
                purpose="homework",
                classroom_ids=[classrooms[item["classroom"]]],
                session_name=item["name"],
            ),
        )
        # 先开启再传照片:开启本身不排队,电脑补传的照片也不会自动识别。
        await run(
            "assessment.update_session_settings",
            self.ctx(),
            SessionSettingsUpdateInput(
                session_id=session["id"], settings=AssessmentSessionSettingsPatch(ai_grading=True)
            ),
        )
        item_ids = {f"Q{index}": row["id"] for index, row in enumerate(session["items"], start=1)}
        attempts = {p["identifier"]: p["attempts"][-1]["attempt_id"] for p in session["participants"]}
        for student_no, plan in item["students"].items():
            attempt_id = attempts[student_no]
            readings = {
                ref: {**values, **plan.get("readings", {}).get(ref, {})}
                for ref, values in data.CORRECT_READINGS.items()
            }
            await run(
                "submission.add_page",
                self.ctx(),
                PageAddInput(
                    attempt_id=attempt_id,
                    data=_answer_sheet(student_no, readings, plan.get("written", {})),
                    client_upload_id=f"seed-{student_no}",
                ),
            )
            await self._seed_recognition(session["id"], attempt_id, readings, plan.get("failed"))
            if plan.get("confirm"):
                await run(
                    "submission.confirm_suggestions",
                    self.ctx(),
                    SuggestionConfirmInput(session_id=session["id"], attempt_id=attempt_id, through_id=2**31 - 1),
                )
            for ref, answer in plan.get("corrections", {}).items():
                await run(
                    "submission.set_answer",
                    self.ctx(),
                    AnswerSetInput(
                        attempt_id=attempt_id,
                        item_id=item_ids[ref],
                        expected_revision=await self._attempt_revision(attempt_id),
                        answer=AnswerContent(**answer),
                    ),
                )
            if plan.get("regrades"):
                await run(
                    "assessment.append_grades",
                    self.ctx(),
                    GradeAppendInput(
                        attempt_id=attempt_id,
                        expected_revision=await self._attempt_revision(attempt_id),
                        items=[{"item_id": item_ids[ref], "score": score} for ref, score in plan["regrades"].items()],
                    ),
                )

    async def _seed_recognition(
        self, session_id: int, attempt_id: int, readings: Dict[str, Dict[str, Any]], failed: Optional[str]
    ) -> None:
        """写入一份已完成(或失败)的识别,建议分沿用 recognition_runner 的判分逻辑。"""
        session = await self.db.get(AssessmentSession, session_id)
        assert session is not None
        version = await self.db.scalar(
            select(AssessmentVersion)
            .where(AssessmentVersion.id == session.version_id)
            .options(selectinload(AssessmentVersion.items))
        )
        assert version is not None
        contexts = await assessment_service.grading_contexts(self.db, version)
        pages_hash = (await recognition_service._pages_hashes(self.db, [attempt_id]))[attempt_id]
        task = RecognitionTask(
            session_id=session_id,
            attempt_id=attempt_id,
            pages_hash=pages_hash,
            status=(RecognitionStatus.FAILED if failed else RecognitionStatus.COMPLETED).value,
            error_code=failed,
            model_name="seed",
            requested_by=self.actor.id if self.actor else None,
        )
        self.db.add(task)
        await self.db.flush()
        if not failed:
            items = [
                recognition_runner._grading_item(row, index, contexts)
                for index, row in enumerate(version.items, start=1)
            ]
            reading = SubmissionReading.model_validate(
                {
                    "items": [
                        {"ref": ref, "state": "answered", "confidence": "high", "reason": "", **values}
                        for ref, values in readings.items()
                    ]
                }
            )
            # _suggestions 只用到作答 id 与题目清单,不需要提示词、图片和模型。
            job = recognition_runner._Job(
                attempt_id=attempt_id, items=items, prompt=None, images=[], model=None  # type: ignore[arg-type]
            )
            self.db.add_all(recognition_runner._suggestions(task.id, job, reading))
        await self.db.commit()

    async def _attempt_revision(self, attempt_id: int) -> int:
        detail = await run("submission.get", self.ctx(), AttemptInput(attempt_id=attempt_id))
        return detail["attempt"]["revision"]

    async def seed_ai(self, env: SeedAIEnv) -> None:
        providers = [
            ("openai", env.openai_name, env.openai_api_key, env.openai_base_url, env.openai_models),
            ("gemini", env.gemini_name, env.gemini_api_key, env.gemini_base_url, env.gemini_models),
        ]
        configured = False
        for interface_type, name, api_key, base_url, models in providers:
            if not api_key:
                continue
            configured = True
            await self._ai_provider(interface_type, name, api_key, base_url or None, _split(models))
        if not configured:
            self.report.notes.append("ai skipped: set SEED_OPENAI_API_KEY / SEED_GEMINI_API_KEY in backend/.env")
            return
        await self._ai_active_models(env)

    async def _ai_provider(
        self, interface_type: str, name: str, api_key: str, base_url: Optional[str], models: List[str]
    ) -> None:
        provider = await self.db.scalar(
            select(AIProvider).where(AIProvider.name == name, AIProvider.owner_id.is_(None))
        )
        if provider is None:
            await ai_config_service.create_provider(
                self.db,
                obj_in=AIProviderCreate(
                    name=name,
                    interface_type=interface_type,
                    base_url=base_url,
                    api_key=api_key,
                    models=[AIModelCreate(name=n, **ai_config_service.guess_capabilities(n)) for n in models],
                ),
                owner_id=None,
            )
            self.report.add("ai_provider", True)
            for _ in models:
                self.report.add("ai_model", True)
            return

        # 已存在:以 .env 为准刷新 Key / base_url,补齐缺少的模型。
        await ai_config_service.update_provider(
            self.db,
            provider_id=provider.id,
            obj_in=AIProviderUpdate(api_key=api_key, base_url=base_url),
            owner_id=None,
        )
        self.report.add("ai_provider", False)
        existing = set(
            await self.db.scalars(select(AIModel.name).where(AIModel.provider_id == provider.id))
        )
        for model_name in models:
            if model_name in existing:
                self.report.add("ai_model", False)
                continue
            await ai_config_service.add_model(
                self.db,
                provider_id=provider.id,
                obj_in=AIModelCreate(name=model_name, **ai_config_service.guess_capabilities(model_name)),
                owner_id=None,
            )
            self.report.add("ai_model", True)

    async def _ai_active_models(self, env: SeedAIEnv) -> None:
        global_models = list(
            await self.db.scalars(
                select(AIModel)
                .join(AIProvider, AIModel.provider_id == AIProvider.id)
                .where(AIProvider.owner_id.is_(None), AIProvider.is_active.is_(True))
                .order_by(AIProvider.id, AIModel.id)
            )
        )
        wanted = {
            "AI_TEXT_MODEL_ID": (env.ai_text_model, lambda mo: not mo.is_embedding_model),
            "AI_VISION_MODEL_ID": (env.ai_vision_model, lambda mo: mo.is_vision_capable and not mo.is_embedding_model),
            "AI_EMBEDDING_MODEL_ID": (env.ai_embedding_model, lambda mo: mo.is_embedding_model),
        }
        for key, (preferred, fits) in wanted.items():
            setting = await crud.system_setting.get_by_key(self.db, key)
            if setting is not None and setting.value:
                self.report.add("ai_active_model", False)
                continue
            candidates = [mo for mo in global_models if (mo.name == preferred if preferred else fits(mo))]
            if not candidates:
                self.report.notes.append(f"{key} not set: no matching model")
                continue
            value = str(candidates[0].id)
            await ai_config_service.validate_active_model(self.db, key=key, value=value)
            if setting is None:
                await crud.system_setting.create(self.db, obj_in=schemas.SystemSettingCreate(key=key, value=value))
            else:
                await crud.system_setting.update(self.db, db_obj=setting, obj_in=schemas.SystemSettingUpdate(value=value))
            self.report.add("ai_active_model", True)
            if key == ai_config_service.EMBEDDING_MODEL_KEY:
                self.report.embedding_changed = True


def _split(value: str) -> List[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _answer_sheet(student_no: str, readings: Dict[str, Dict[str, Any]], written: Dict[str, str]) -> bytes:
    """示例答卷照片:逐题写出学生的作答;written 覆盖 AI 认错或认不出的题,便于对照。"""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (720, 960), (250, 249, 245))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=30)
    draw.text((48, 40), f"Answer sheet  {student_no}", fill=(90, 90, 90), font=font)
    for index, (ref, values) in enumerate(readings.items()):
        if ref in written:
            text = written[ref]
        elif values.get("state") == "blank":
            text = ""
        else:
            text = " ".join(values.get("choices") or values.get("parts") or [values.get("answer", "")])
        top = 130 + index * 130
        draw.line((48, top + 90, 672, top + 90), fill=(210, 210, 210), width=2)
        draw.text((48, top + 40), f"{ref}.", fill=(90, 90, 90), font=font)
        if text == "√":
            # 默认字体没有 √,直接画一个勾。
            draw.line((142, top + 58, 152, top + 70, 172, top + 42), fill=(30, 50, 120), width=4)
        else:
            draw.text((140, top + 40), text, fill=(30, 50, 120), font=font)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=85)
    return buffer.getvalue()


async def seed(
    db: AsyncSession,
    *,
    only: Optional[Sequence[str]] = None,
    skip_ai: bool = False,
    admin_username: str = "admin",
    admin_password: str = data.DEFAULT_PASSWORD,
    ai_env: Optional[SeedAIEnv] = None,
    reload_embeddings: bool = True,
) -> SeedReport:
    """执行 seed。``only`` 为空表示全部段;返回各类数据的新建 / 跳过统计。"""
    sections = resolve_sections(only)
    report = SeedReport()
    seeder = Seeder(db, report)

    # 管理员是其余各段的执行者,总是确保存在。
    await seeder.seed_admin(admin_username, admin_password)
    for section in sections:
        if section == "admin":
            continue
        if section == "ai":
            if skip_ai:
                continue
            await seeder.seed_ai(ai_env or SeedAIEnv())
            if report.embedding_changed and reload_embeddings:
                # 让后续创建的知识点能同步写入向量库。
                from app.services.embedding import reload_embedding_function

                await reload_embedding_function()
            continue
        logger.info("Seeding %s ...", section)
        await getattr(seeder, f"seed_{section}")()
    return report
