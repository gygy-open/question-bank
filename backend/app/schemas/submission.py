"""答卷采集与 AI 阅卷的请求 / 响应模型,以及模型输出结构。"""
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


# region 学生作答

class AnswerContent(BaseModel):
    """一道题的作答内容:选择 / 判断题记选项字母或对错符号,填空 / 匹配题逐空记录,其余记原文。"""

    state: Literal["answered", "blank"] = "answered"
    choices: List[str] = Field(default_factory=list, max_length=26)
    parts: List[str] = Field(default_factory=list, max_length=100)
    text: str = Field(default="", max_length=10000)


class AnswerRead(AnswerContent):
    item_id: int
    # recognition:AI 识别(成绩确认前只是建议);teacher:老师更正过。
    source: Literal["recognition", "teacher"]
    # 老师更正前的识别结果。
    original: Optional[AnswerContent] = None
    # 按标准答案对这份作答判出的分数;不能按规则判分的题为空。
    expected_score: Optional[Decimal] = None


class AnswerSetRequest(BaseModel):
    """更正一道题的作答。answer 为空表示撤销老师的更正,恢复识别结果。

    不传 score 时,能按规则判分的题自动按新作答改分;传了 score(包括 null)则按它写分,用于撤销。
    """

    expected_revision: int
    answer: Optional[AnswerContent] = None
    score: Optional[Decimal] = Field(default=None, ge=0)


class AnswerSetResult(BaseModel):
    attempt: AttemptGradeResult
    answer: Optional[AnswerRead] = None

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
    rotation: int = 0
    created_at: datetime


Rotation = Literal[0, 90, 180, 270]


class SubmissionPageUpdate(BaseModel):
    attempt_id: Optional[int] = None
    position: Optional[int] = Field(default=None, ge=0)
    rotation: Optional[Rotation] = None

    @model_validator(mode="after")
    def _non_empty(self) -> "SubmissionPageUpdate":
        if self.attempt_id is None and self.position is None and self.rotation is None:
            raise ValueError("attempt_id, position or rotation is required")
        return self


class _ParticipantBase(BaseModel):
    attempt_id: int
    display_name: Optional[str] = None
    group_label: Optional[str] = None
    attendance_status: str
    page_count: int
    submitted_at: Optional[datetime] = None


class RecognitionRead(BaseModel):
    status: str
    paused_reason: Optional[str] = None
    error_code: Optional[str] = None


class SuggestionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    recognized_answer: Optional[str] = None
    method: str
    score: Optional[Decimal] = None
    max_score: Decimal
    rationale: Optional[str] = None
    confidence: str
    review_reason: Optional[str] = None


class SubmissionParticipant(_ParticipantBase):
    participation_id: int
    identifier: Optional[str] = None
    graded_count: int
    total_score: Optional[Decimal] = None
    recognition: Optional[RecognitionRead] = None
    # 还没打分的题里:可一键确认的建议数 / 需要老师单独处理的建议数。
    confirmable_count: int = 0
    review_count: int = 0


class PendingStacks(BaseModel):
    """还没核对完的整叠答卷。"""

    batches: int = 0
    pages: int = 0


class SubmissionOverview(BaseModel):
    session_id: int
    pending_stacks: PendingStacks = Field(default_factory=PendingStacks)
    session_name: str
    grading_status: str
    item_count: int
    active_ticket_count: int
    ai_grading: bool
    # 一键确认时回传,只确认老师已经看到的建议。
    latest_suggestion_id: int = 0
    # 排在本作业之前的其他作业答卷数;队列长时间没有动静时 queue_stalled 为真。
    queued_ahead: int = 0
    queue_stalled: bool = False
    participants: List[SubmissionParticipant] = Field(default_factory=list)


class SubmissionDetail(BaseModel):
    attempt: AttemptGradeResult
    submitted_at: Optional[datetime] = None
    pages: List[SubmissionPageRead] = Field(default_factory=list)
    recognition: Optional[RecognitionRead] = None
    suggestions: List[SuggestionRead] = Field(default_factory=list)
    answers: List[AnswerRead] = Field(default_factory=list)


class RecognitionQueued(BaseModel):
    queued: int


class RecognitionStopped(BaseModel):
    stopped: int


class SuggestionConfirmRequest(BaseModel):
    """确认建议分:attempt_id 为空表示全部已识别的答卷;through_id 之后才出现的建议不会被确认。"""

    attempt_id: Optional[int] = None
    through_id: int = Field(ge=0)


class SuggestionConfirmed(BaseModel):
    attempts: int
    items: int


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
