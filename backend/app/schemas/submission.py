"""答卷采集的请求 / 响应模型。"""
from datetime import datetime
from decimal import Decimal
from typing import Any, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.assessment import AttemptGradeResult


# region 模型输出

class AnswerReading(BaseModel):
    """模型对一道题的识别结果。字段不设默认值以兼容 Gemini 的 schema 限制,缺项由校验器补齐。"""

    ref: str
    state: Literal["answered", "blank", "unreadable"]
    # 学生作答的原样转写,供老师核对。
    answer: str
    # 选择 / 判断题选中的选项。
    choices: List[str]
    # 填空 / 匹配题逐空的内容,没写的空为 ""。
    parts: List[str]
    # 仅解答题给分。
    score: Optional[float]
    reason: str
    confidence: Literal["high", "medium", "low"]

    @model_validator(mode="before")
    @classmethod
    def _fill_missing(cls, data: Any) -> Any:
        """兼容接口不一定严格遵守 schema:补齐缺项,无法识别的取值按最保守的处理。"""
        if not isinstance(data, dict):
            return data
        out = dict(data)
        out["ref"] = str(out.get("ref") or "")
        out["answer"] = str(out.get("answer") or "")
        out["reason"] = str(out.get("reason") or "")
        for key in ("choices", "parts"):
            value = out.get(key)
            if isinstance(value, str):
                value = [value] if value else []
            out[key] = ["" if v is None else str(v) for v in value] if isinstance(value, list) else []
        if out.get("state") not in ("answered", "blank", "unreadable"):
            out["state"] = "unreadable"
        if out.get("confidence") not in ("high", "medium", "low"):
            out["confidence"] = "low"
        score = out.get("score")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            out["score"] = None
        return out


class SubmissionReading(BaseModel):
    items: List[AnswerReading]

# endregion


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
    participation_id: int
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
