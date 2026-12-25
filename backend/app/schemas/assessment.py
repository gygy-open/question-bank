"""名册的请求 / 响应模型。名册归属个人或团队空间(owner_type + owner_id),不挂题库。"""
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


# --------------------------------------------------------------------------- #
# 学生 / 班级名册
# --------------------------------------------------------------------------- #
class StudentCreateRequest(BaseModel):
    student_no: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    user_id: Optional[int] = None


class StudentUpdateRequest(BaseModel):
    student_no: Optional[str] = Field(default=None, min_length=1, max_length=64)
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)


class ClassroomBrief(BaseModel):
    id: int
    name: str


class StudentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_type: str
    owner_id: int
    user_id: Optional[int] = None
    student_no: str
    name: str


class StudentBatchCreateRequest(BaseModel):
    """批量导入/粘贴名单:已存在的学号复用原档案(不报错),可选一并加入某个班级。"""

    students: List[StudentCreateRequest] = Field(min_length=1, max_length=500)
    classroom_id: Optional[int] = None


class StudentBatchResult(BaseModel):
    created_count: int
    existing_count: int
    items: List[StudentRead] = Field(default_factory=list)


class StudentListItem(StudentRead):
    # 学生所在的全部班级(可同时在行政班、走班等多个班);空列表即“未分班”。
    classrooms: List[ClassroomBrief] = Field(default_factory=list)


class StudentPage(BaseModel):
    items: List[StudentListItem]
    total: int
    page: int
    page_size: int


class ClassroomCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class ClassroomUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class ClassroomRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_type: str
    owner_id: int
    name: str
    member_count: int = 0


class ClassroomStudentsAddRequest(BaseModel):
    student_ids: List[int] = Field(min_length=1, max_length=500)
