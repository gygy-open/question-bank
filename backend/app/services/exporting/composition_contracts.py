"""组稿导出中间契约:把 CompositionVersion.snapshot 装配成渲染器无关的节点树。

与 Paper 的 `contracts.py` 相互独立(避免 `ExportQuestion` 等类名冲突);选项结构与
Paper 完全一致,直接复用其 `ExportOption`。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Union

from app.services.exporting.contracts import ExportOption

# RichDoc:一个 Tiptap doc(dict)或空。
RichDoc = Optional[dict[str, Any]]


@dataclass
class ExportRichTextNode:
    content: RichDoc


@dataclass
class ExportHeadingNode:
    level: int
    content: RichDoc


@dataclass
class ExportQuestionNode:
    number: str                       # ''  = 不显示(numbering_enabled 为假或未赋值)
    score: Optional[float]            # None = 不显示(scoring_enabled 为假或未赋值)
    q_type: str
    stem: RichDoc
    options: list[ExportOption]
    option_columns: int
    answer: Optional[dict[str, Any]]  # None = 不内联显示(effective show 解析后)
    thinking: RichDoc
    analysis: RichDoc
    summary: RichDoc
    score_text: Optional[str] = None  # 有值时取代 score 显示(选项匹配题按空位汇总)


@dataclass
class ExportPageBreakNode:
    pass


@dataclass
class ExportAnswerSpaceNode:
    """作答留白：按行数预留垂直空间（blank）或答题横线（lined）。"""
    lines: int
    style: str  # "blank" | "lined"


@dataclass
class ExportAnswerEntry:
    """question_details 模块内一条已解析的 answer_item:源题冻结内容 + 有效字段。"""
    question_id: int
    q_type: str
    stem: RichDoc
    options: list[ExportOption]
    answer: Optional[dict[str, Any]]
    thinking: RichDoc
    analysis: RichDoc
    summary: RichDoc
    number: str = ""  # ''  = 不显示(source question 无题号或 numbering_enabled 为假)


# question_details 的子节点:自定义 heading/rich_text 原样透传,或已解析的 answer_item。
QuestionDetailsChild = Union[ExportHeadingNode, ExportRichTextNode, ExportAnswerEntry]


@dataclass
class ExportQuestionDetailsNode:
    scope: str  # "before" | "all"
    children: list[QuestionDetailsChild] = field(default_factory=list)


# question_group 的子节点:小题、作答区,或用户在稿件内插入的说明块。
QuestionGroupChild = Union[
    ExportQuestionNode,
    ExportAnswerSpaceNode,
    ExportHeadingNode,
    ExportRichTextNode,
]


@dataclass
class ExportQuestionGroupNode:
    stimulus: RichDoc
    children: list[QuestionGroupChild] = field(default_factory=list)


CompositionExportNode = Union[
    ExportRichTextNode,
    ExportHeadingNode,
    ExportQuestionNode,
    ExportPageBreakNode,
    ExportAnswerSpaceNode,
    ExportQuestionDetailsNode,
    ExportQuestionGroupNode,
]


@dataclass
class CompositionExportDoc:
    title: str
    nodes: list[CompositionExportNode] = field(default_factory=list)
    # 正文前加一行姓名、学号填写栏。
    student_fields: bool = False


STUDENT_FIELDS_LABELS = ("姓名", "学号")
