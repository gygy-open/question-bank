"""答卷采集的请求 / 响应模型。"""
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.assessment import AttemptGradeResult


class CaptureTicketCreated(BaseModel):
    """新签发的收卷凭证;token 只返回这一次。"""

    token: str
    expires_at: datetime


class SubmissionPageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    attempt_id: int
    position: int
    source: str
    width: Optional[int] = None
    height: Optional[int] = None
    created_at: datetime


class SubmissionPageUpdate(BaseModel):
    attempt_id: Optional[int] = None
    position: Optional[int] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _non_empty(self) -> "SubmissionPageUpdate":
        if self.attempt_id is None and self.position is None:
            raise ValueError("attempt_id or position is required")
        return self


class _ParticipantBase(BaseModel):
    attempt_id: int
    display_name: Optional[str] = None
    group_label: Optional[str] = None
    attendance_status: str
    page_count: int
    submitted_at: Optional[datetime] = None


class SubmissionParticipant(_ParticipantBase):
    identifier: Optional[str] = None
    graded_count: int
    total_score: Optional[Decimal] = None


class SubmissionOverview(BaseModel):
    session_id: int
    session_name: str
    grading_status: str
    item_count: int
    active_ticket_count: int
    participants: List[SubmissionParticipant] = Field(default_factory=list)


class SubmissionDetail(BaseModel):
    attempt: AttemptGradeResult
    submitted_at: Optional[datetime] = None
    pages: List[SubmissionPageRead] = Field(default_factory=list)


class SubmissionCleared(BaseModel):
    deleted: int


class CaptureParticipant(_ParticipantBase):
    """手机端名单项:不含完整学号与成绩。"""

    identifier_hint: Optional[str] = None
    own_page_ids: List[int] = Field(default_factory=list)


class CaptureView(BaseModel):
    session_name: str
    expires_at: datetime
    finalized: bool
    max_pages: int
    participants: List[CaptureParticipant] = Field(default_factory=list)


class CaptureSubmitted(BaseModel):
    attempt_id: int
    submitted_at: datetime
