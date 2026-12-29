"""学生作答:识别结果与 AssessmentResponse.answer_payload 之间的转换(纯函数,不碰数据库)。

answer_payload 的结构为 AnswerContent 的字段加上:
- `source`:`recognition`(成绩确认时由识别结果转来)/ `teacher`(老师更正);
- `original`:仅老师更正时有,记录更正前的识别结果,撤销时据此恢复。

识别结果在成绩确认之前只是建议;确认后随成绩一起成为正式作答,老师更正过的不再被识别结果覆盖。
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Mapping, Optional

from pydantic import ValidationError

from app.models.assessment import AssessmentItem
from app.models.submission import GradeSuggestion, SuggestionMethod
from app.schemas.submission import AnswerContent, AnswerReading
from app.services import grading_rules
from app.services.question_content import parse_json_field

SOURCE_RECOGNITION = "recognition"
SOURCE_TEACHER = "teacher"

_CHOICE_KINDS = frozenset({"single_choice", "multiple_choice", "true_false"})
_PART_KINDS = frozenset({"fill_in_the_blank", "option_matching"})


# region 公共方法

def reading_payload(reading: AnswerReading) -> Dict[str, Any]:
    """建议里保存的结构化识别结果;state 可能为 unreadable,这类结果不会成为正式作答。"""
    return {
        "state": reading.state,
        "choices": list(reading.choices),
        "parts": list(reading.parts),
        "text": reading.answer,
    }


def suggestion_content(suggestion: GradeSuggestion, item: AssessmentItem) -> Optional[Dict[str, Any]]:
    """建议中可作为作答的内容;看不清等认不出作答的结果返回 None。"""
    if isinstance(suggestion.reading, dict):
        if suggestion.reading.get("state") not in ("answered", "blank"):
            return None
        return _content(suggestion.reading)
    # 早期记录只存了展示文本,按 recognition_runner._recognized 的拼接方式拆回。
    text = suggestion.recognized_answer
    if not text:
        return None
    kind = _answer_kind(item)
    if kind in _CHOICE_KINDS:
        return _content({"choices": text.split("、")})
    if kind in _PART_KINDS:
        return _content({"parts": ["" if part == "—" else part for part in text.split("；")]})
    return _content({"text": text})


def formal(payload: Any) -> Optional[Dict[str, Any]]:
    """读取 answer_payload;格式不认识时视为没有正式作答。"""
    if not isinstance(payload, dict) or payload.get("source") not in (SOURCE_RECOGNITION, SOURCE_TEACHER):
        return None
    content = _content(payload)
    if content is None:
        return None
    original = _content(payload.get("original")) if payload.get("source") == SOURCE_TEACHER else None
    return {**content, "source": payload["source"], "original": original}


def recognized(content: Mapping[str, Any]) -> Dict[str, Any]:
    return {**_strip(content), "source": SOURCE_RECOGNITION}


def corrected(content: Mapping[str, Any], original: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    return {
        **_strip(content),
        "source": SOURCE_TEACHER,
        "original": _strip(original) if original is not None else None,
    }


def expected_score(
    item: AssessmentItem, content: Mapping[str, Any], context: Optional[Mapping[str, Any]] = None
) -> Optional[Decimal]:
    """按标准答案为这份作答判分;解答题、没有标准答案或作答无法对上选项时返回 None。"""
    reading = AnswerReading.model_validate(
        {
            "ref": "",
            "state": content.get("state") or "answered",
            "answer": content.get("text") or "",
            "choices": list(content.get("choices") or []),
            "parts": list(content.get("parts") or []),
            "score": None,
            "reason": "",
            "confidence": "high",
        }
    )
    verdict = grading_rules.judge(
        answer=(item.scoring_spec or {}).get("answer"),
        options=(item.prompt_snapshot or {}).get("options"),
        max_score=Decimal(item.max_score),
        reading=reading,
        slot_scores=(context or {}).get("slot_scores") or {},
    )
    if verdict.method != SuggestionMethod.RULE:
        return None
    return verdict.score


def answer_read(
    item: AssessmentItem, answer: Mapping[str, Any], context: Optional[Mapping[str, Any]] = None
) -> Dict[str, Any]:
    """返回给批改页的一道题作答;answer 为 formal() 的结果或带 source 的识别内容。"""
    return {
        **_strip(answer),
        "item_id": item.id,
        "source": answer["source"],
        "original": answer.get("original"),
        "expected_score": expected_score(item, answer, context),
    }

# endregion


# region 私有方法

def _content(data: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(data, Mapping):
        return None
    try:
        return AnswerContent.model_validate(_strip(data)).model_dump()
    except ValidationError:
        return None


def _strip(data: Mapping[str, Any]) -> Dict[str, Any]:
    return {key: data[key] for key in ("state", "choices", "parts", "text") if key in data}


def _answer_kind(item: AssessmentItem) -> Any:
    spec = parse_json_field((item.scoring_spec or {}).get("answer"))
    return spec.get("kind") if isinstance(spec, dict) else None

# endregion
