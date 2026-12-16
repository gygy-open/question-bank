from typing import Optional, Union, Dict, Any
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.vector_store import VectorStore
from app.crud.base import CRUDBase
from app.models.agent import AgentRun
from app.models.composition import Composition, CompositionVersion
from app.models.import_task import ImportTask
from app.models.knowledge_point import KnowledgePoint
from app.models.media_asset import MediaAsset, MediaOwnerType, MediaReference
from app.models.paper import Paper
from app.models.question import (
    Question,
    QuestionDedupBand,
    question_knowledge_points,
    question_tags,
)
from app.models.stimulus import Stimulus
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.subject_prompt import SubjectPrompt
from app.models.subject_setting import SubjectSetting
from app.models.tag import Tag
from app.models.tag_category import TagCategory
from app.models.team import Team
from app.models.user import User
from app.schemas.subject import SubjectCreate, SubjectUpdate
from app.services.activity_logger import log_activity

class CRUDSubject(CRUDBase[Subject, SubjectCreate, SubjectUpdate]):
    async def create(self, db: AsyncSession, *, obj_in: SubjectCreate, user_id: Optional[int] = None) -> Subject:
        db_obj = Subject(**obj_in.model_dump())
        if user_id:
            db_obj.created_by = user_id
            db_obj.updated_by = user_id
        db.add(db_obj)
        await db.commit()
        await db.refresh(db_obj)
        await log_activity(db, user_id, "create", "subject", db_obj.id, details=obj_in.model_dump())
        await db.commit()
        return db_obj

    async def update(
        self, db: AsyncSession, *, db_obj: Subject, obj_in: Union[SubjectUpdate, Dict[str, Any]], user_id: Optional[int] = None
    ) -> Subject:
        if user_id:
            db_obj.updated_by = user_id
        updated_obj = await super().update(db, db_obj=db_obj, obj_in=obj_in)
        details = obj_in if isinstance(obj_in, dict) else obj_in.model_dump(exclude_unset=True)
        await log_activity(db, user_id, "update", "subject", updated_obj.id, details=details)
        await db.commit()
        return updated_obj

    async def remove(self, db: AsyncSession, *, id: int, user_id: Optional[int] = None) -> Optional[Subject]:
        obj = await db.get(self.model, id)
        if not obj:
            return None

        kp_ids = list(
            (await db.execute(select(KnowledgePoint.id).where(KnowledgePoint.subject_id == id))).scalars().all()
        )
        tag_ids = list(
            (await db.execute(select(Tag.id).where(Tag.subject_id == id))).scalars().all()
        )
        stimulus_ids = list(
            (await db.execute(select(Stimulus.id).where(Stimulus.subject_id == id))).scalars().all()
        )

        # 1. 清理题库内标签与分类
        if tag_ids:
            await db.execute(delete(question_tags).where(question_tags.c.tag_id.in_(tag_ids)))
            await db.execute(delete(Tag).where(Tag.subject_id == id))
        await db.execute(delete(TagCategory).where(TagCategory.subject_id == id))

        # 2. 清理题库内知识点（先解除多对多关联与自引用 parent_id）
        if kp_ids:
            await db.execute(
                delete(question_knowledge_points).where(
                    question_knowledge_points.c.knowledge_point_id.in_(kp_ids)
                )
            )
            await db.execute(
                update(KnowledgePoint)
                .where(KnowledgePoint.subject_id == id)
                .values(parent_id=None)
            )
            await db.execute(delete(KnowledgePoint).where(KnowledgePoint.subject_id == id))

        # 3. 清理题库内题目材料（解除题目的外键引用及媒体引用）
        if stimulus_ids:
            await db.execute(
                update(Question)
                .where(Question.stimulus_id.in_(stimulus_ids))
                .values(stimulus_id=None, stimulus_position=None)
            )
            await db.execute(
                delete(MediaReference).where(
                    MediaReference.owner_type == MediaOwnerType.STIMULUS.value,
                    MediaReference.owner_id.in_(stimulus_ids),
                )
            )
            await db.execute(delete(Stimulus).where(Stimulus.subject_id == id))

        # 4. 清理题库级成员、提示词与配置
        await db.execute(delete(SubjectMember).where(SubjectMember.subject_id == id))
        await db.execute(delete(SubjectPrompt).where(SubjectPrompt.subject_id == id))
        await db.execute(delete(SubjectSetting).where(SubjectSetting.subject_id == id))

        # 5. 将可空外键引用置为 NULL，保留题目、媒体、导入记录与组稿等历史数据
        await db.execute(update(Question).where(Question.subject_id == id).values(subject_id=None))
        await db.execute(delete(QuestionDedupBand).where(QuestionDedupBand.subject_id == id))
        await db.execute(update(MediaAsset).where(MediaAsset.subject_id == id).values(subject_id=None))
        await db.execute(update(ImportTask).where(ImportTask.subject_id == id).values(subject_id=None))
        await db.execute(update(Paper).where(Paper.subject_id == id).values(subject_id=None))
        await db.execute(update(AgentRun).where(AgentRun.subject_id == id).values(subject_id=None))
        await db.execute(
            update(User).where(User.last_active_subject_id == id).values(last_active_subject_id=None)
        )
        await db.execute(
            update(Composition).where(Composition.default_subject_id == id).values(default_subject_id=None)
        )
        await db.execute(
            update(CompositionVersion).where(CompositionVersion.subject_id == id).values(subject_id=None)
        )
        await db.execute(
            update(Team).where(Team.legacy_subject_id == id).values(legacy_subject_id=None)
        )

        # 保留已加载的标量字段用于返回，避免 db.delete(obj) 触发 ORM 关系级联重载
        db.expunge(obj)
        await db.execute(delete(Subject).where(Subject.id == id))
        await db.commit()

        await log_activity(db, user_id, "delete", "subject", id)
        await db.commit()

        if kp_ids and VectorStore.is_available():
            VectorStore.delete_knowledge_points_batch(kp_ids)

        return obj

subject = CRUDSubject(Subject)
