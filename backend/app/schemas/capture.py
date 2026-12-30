"""整叠收卷与整份改归属的请求 / 响应模型(docs/specs/assessment-grading.md §6)。"""
from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.submission import Rotation


class CaptureBatchCreate(BaseModel):
    expected_pages: int = Field(ge=1)


class CaptureBatchRead(BaseModel):
    id: int
    session_id: int
    source: str
    status: str
    name: Optional[str] = None
    revision: int
    expected_pages: Optional[int] = None
    uploaded_pages: int
    pending_pages: int
    source_page_count: Optional[int] = None
    source_done_pages: int = 0
    finished: bool
    error_code: Optional[str] = None
    naming_status: Optional[str] = None
    naming_paused_reason: Optional[str] = None
    naming_error_code: Optional[str] = None
    created_at: datetime


class CapturePageRead(BaseModel):
    id: int
    position: int
    source_seq: int
    starts_sheet: bool
    attempt_id: Optional[int] = None
    assigned_by: Optional[str] = None
    is_blank: bool
    excluded: bool
    rotation: int
    width: Optional[int] = None
    height: Optional[int] = None
    has_image: bool
    error_code: Optional[str] = None
    # AI 读到的姓名,供老师核对。
    ai_name: Optional[str] = None


class CaptureRosterEntry(BaseModel):
    attempt_id: int
    display_name: Optional[str] = None
    group_label: Optional[str] = None
    identifier: Optional[str] = None
    attendance_status: str
    # 已有的正式答卷页,确认时原样回传。
    page_ids: List[int]
    submitted_at: Optional[datetime] = None


class CaptureBatchDetail(CaptureBatchRead):
    max_pages: int
    pages: List[CapturePageRead]
    # 按班级、学号排序。
    roster: List[CaptureRosterEntry]


class CapturePageLayout(BaseModel):
    id: int
    starts_sheet: bool = False
    attempt_id: Optional[int] = None
    assigned_by: Optional[Literal["teacher", "order", "ai"]] = None
    excluded: bool = False
    rotation: Rotation = 0


class CaptureLayoutUpdate(BaseModel):
    revision: int
    pages: List[CapturePageLayout] = Field(max_length=600)


class CaptureMergeRequest(BaseModel):
    revision: int
    # 为空表示把本批次的后半叠当作背面。
    other_batch_id: Optional[int] = None
    other_revision: Optional[int] = None
    back_reversed: bool = False


class CaptureRevision(BaseModel):
    revision: int


class CaptureNamingPreview(BaseModel):
    """发起 AI 认名字前的说明。"""

    configured: bool
    provider_name: Optional[str] = None
    model_name: Optional[str] = None
    page_count: int


class CaptureConfirmRequest(BaseModel):
    revision: int
    page_ids: List[int] = Field(min_length=1, max_length=600)
    # 已有答卷的学生:追加还是换掉。
    modes: Dict[int, Literal["append", "replace"]] = Field(default_factory=dict)
    # 确认时界面上看到的各学生原有页面。
    existing: Dict[int, List[int]] = Field(default_factory=dict)


class CaptureConfirmResult(BaseModel):
    confirmed: int
    attempt_ids: List[int]
    completed: bool


class CaptureRevisionResult(BaseModel):
    revision: int


class SheetReassignRequest(BaseModel):
    """把一名学生的整份照片改给另一名学生。"""

    from_attempt_id: int
    to_attempt_id: int
    mode: Literal["move", "swap", "append"]
    expected_from: List[int]
    expected_to: List[int]


class SheetShiftRequest(BaseModel):
    attempt_id: int
    direction: Literal["forward", "backward"]
    # 为空只返回预览;执行时回传预览给出的 token。
    token: Optional[str] = None


class SheetShiftMove(BaseModel):
    from_attempt_id: int
    from_name: Optional[str] = None
    to_attempt_id: int
    to_name: Optional[str] = None
    page_count: int
    # 原学生或接收学生已经有分数,改归属后需复核。
    graded: bool


class SheetShiftResult(BaseModel):
    moves: List[SheetShiftMove]
    token: str
    applied: bool
