"""平时作业的题目原件与题库关联:请求 / 响应模型。"""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class HomeworkAttachmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int
    filename: str
    width: Optional[int] = None
    height: Optional[int] = None
    created_at: datetime


class QuestionLinkRequest(BaseModel):
    """question_id 为空表示取消关联;record_mistakes 决定做错的学生是否进错题本。"""

    question_id: Optional[int] = None
    record_mistakes: bool = True


class QuestionLinkResult(BaseModel):
    # 因此进入错题本的学生数。
    mistake_student_count: int
