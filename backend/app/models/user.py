from sqlalchemy import Boolean, Column, Integer, String, ForeignKey, DateTime
from sqlalchemy.orm import relationship
from app.models.base import Base

class User(Base):
    __tablename__ = "user"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(255), unique=True, index=True, nullable=False)
    full_name = Column(String(255), index=True)
    avatar_url = Column(String(255))
    hashed_password = Column(String(255), nullable=False)
    is_active = Column(Boolean(), default=True)
    is_superuser = Column(Boolean(), default=False)
    
    # Login stats
    last_login = Column(DateTime, nullable=True)
    login_count = Column(Integer, default=0)

    # 用户最后选择的工作学科（全局学科上下文，用于跨设备恢复）
    last_active_subject_id = Column(Integer, ForeignKey("subjects.id"), nullable=True)

    chat_sessions = relationship("ChatSession", back_populates="user", cascade="all, delete-orphan")
    activity_logs = relationship("ActivityLog", back_populates="user")

    # ImportTask
    import_tasks = relationship("ImportTask", back_populates="user")
    
    # Question
    questions_created = relationship("Question", foreign_keys="Question.created_by", back_populates="creator")

    prompt_templates = relationship("PromptTemplate", back_populates="user", cascade="all, delete-orphan")
    questions_updated = relationship("Question", foreign_keys="Question.updated_by", back_populates="updater")
    
    # Subject
    subjects_created = relationship("Subject", foreign_keys="Subject.created_by", back_populates="creator")
    subjects_updated = relationship("Subject", foreign_keys="Subject.updated_by", back_populates="updater")
    
    # KnowledgePoint
    knowledge_points_created = relationship("KnowledgePoint", foreign_keys="KnowledgePoint.created_by", back_populates="creator")
    knowledge_points_updated = relationship("KnowledgePoint", foreign_keys="KnowledgePoint.updated_by", back_populates="updater")
    
    # Tag
    tags_created = relationship("Tag", foreign_keys="Tag.created_by", back_populates="creator")
    tags_updated = relationship("Tag", foreign_keys="Tag.updated_by", back_populates="updater")

    # Paper
    papers = relationship("Paper", back_populates="owner", cascade="all, delete-orphan")

    # 个人 AI 服务商(删除用户时连同其模型一并删除)
    ai_providers = relationship(
        "AIProvider", back_populates="owner", cascade="all, delete-orphan"
    )
    ai_preference = relationship(
        "UserAIPreference", cascade="all, delete-orphan", uselist=False
    )

    # MCP 接入用的 API Key(删除用户时一并删除)
    api_keys = relationship(
        "ApiKey", back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )

    # 学科成员关系(承载学科作用域角色)
    subject_memberships = relationship(
        "SubjectMember", back_populates="user", cascade="all, delete-orphan"
    )
    # 团队成员关系(承载团队作用域角色)
    team_memberships = relationship(
        "TeamMember", back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
