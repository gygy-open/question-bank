"""客观题规则判分:把识别出的作答与标准答案比对,得出建议分(纯函数,不碰数据库与模型)。

模型只负责“认出学生写了什么”,对错由这里判定。识别不可靠或无法确定时给出 review_reason,
该题不参与一键确认,交由老师处理(docs/specs/assessment-grading.md §3.6)。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Sequence

from app.models.submission import ReviewReason, SuggestionMethod
from app.schemas.submission import AnswerReading
from app.services.question_content import parse_json_field
from app.services.question_render import rich_doc_to_markdown

_CENT = Decimal("0.01")
_TRUE_WORDS = frozenset({"对", "正确", "√", "✓", "✔", "T", "TRUE", "YES", "Y"})
_FALSE_WORDS = frozenset({"错", "错误", "×", "✗", "✘", "X", "F", "FALSE", "NO", "N"})
_SIMPLE_FRAC = re.compile(r"\\[dt]?frac\{([^{}]+)\}\{([^{}]+)\}")


@dataclass(frozen=True)
class Verdict:
    score: Optional[Decimal]
    method: SuggestionMethod
    review_reason: Optional[ReviewReason] = None


# region 公共方法

def judge(
    *,
    answer: Any,
    options: Any,
    max_score: Decimal,
    reading: AnswerReading,
    slot_scores: Optional[Dict[str, Any]] = None,
    has_reference: bool = False,
) -> Verdict:
    """得出一道题的建议分。has_reference 表示解答题有参考答案或解析可供模型对照。"""
    spec = parse_json_field(answer)
    spec = spec if isinstance(spec, dict) else {}
    kind = spec.get("kind")
    method = SuggestionMethod.AI if kind == "free_response" else SuggestionMethod.RULE

    if reading.state == "blank":
        return Verdict(Decimal("0"), method, ReviewReason.BLANK)
    if reading.state == "unreadable":
        return Verdict(None, method, ReviewReason.UNREADABLE)

    verdict = _judge_kind(kind, spec, options, max_score, reading, slot_scores or {}, has_reference)
    if verdict.review_reason is None and reading.confidence == "low":
        return Verdict(verdict.score, verdict.method, ReviewReason.LOW_CONFIDENCE)
    return verdict


def normalize_text(value: str, *, ignore_case: bool = False) -> str:
    """填空比对用的规范化:统一全半角、去空白与公式定界符、归一常见 LaTeX 写法。"""
    text = unicodedata.normalize("NFKC", value or "")
    text = text.replace("−", "-").replace("–", "-")
    text = re.sub(r"\\(?:left|right|displaystyle|quad)(?![a-zA-Z])|\\[,;!]", "", text)
    text = _SIMPLE_FRAC.sub(r"\1/\2", text)
    text = re.sub(r"[\s$]+", "", text).rstrip(".。;；,，")
    return text.casefold() if ignore_case else text

# endregion


# region 私有方法

def _judge_kind(
    kind: Any,
    spec: Dict[str, Any],
    options: Any,
    max_score: Decimal,
    reading: AnswerReading,
    slot_scores: Dict[str, Any],
    has_reference: bool,
) -> Verdict:
    rule = SuggestionMethod.RULE
    if kind == "single_choice" and spec.get("correct"):
        chosen = _option_ids(reading.choices, options)
        if chosen is None or len(chosen) != 1:
            return Verdict(None, rule, ReviewReason.UNREADABLE)
        return Verdict(max_score if chosen == {str(spec["correct"])} else Decimal("0"), rule)

    if kind == "multiple_choice" and spec.get("correct"):
        chosen = _option_ids(reading.choices, options)
        if not chosen:
            return Verdict(None, rule, ReviewReason.UNREADABLE)
        correct = {str(c) for c in spec["correct"]}
        if chosen == correct:
            return Verdict(max_score, rule)
        # 漏选且无错选得一半分,仅在题目设置为 partial 时适用。
        if spec.get("grading") == "partial" and chosen < correct:
            return Verdict(_round(max_score / 2), rule)
        return Verdict(Decimal("0"), rule)

    if kind == "true_false" and isinstance(spec.get("correct"), bool):
        said = _truth(reading.choices)
        if said is None:
            return Verdict(None, rule, ReviewReason.UNREADABLE)
        return Verdict(max_score if said == spec["correct"] else Decimal("0"), rule)

    if kind == "fill_in_the_blank" and spec.get("blanks"):
        return _judge_blanks(spec["blanks"], max_score, reading.parts)

    if kind == "option_matching" and spec.get("slots"):
        return _judge_slots(spec["slots"], options, max_score, reading.parts, slot_scores)

    if kind == "free_response":
        if not has_reference:
            return Verdict(None, SuggestionMethod.AI, ReviewReason.NO_ANSWER)
        score = _model_score(reading.score, max_score)
        reason = ReviewReason.NO_SCORE if score is None else None
        return Verdict(score, SuggestionMethod.AI, reason)

    return Verdict(None, rule, ReviewReason.NO_ANSWER)


def _round(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def _option_ids(labels: Sequence[str], options: Any) -> Optional[set[str]]:
    """选项字母 → 选项 id;出现题目里没有的选项时返回 None。"""
    by_label = {
        normalize_text(str(o.get("label") or o.get("id")), ignore_case=True): str(o.get("id"))
        for o in parse_json_field(options) or []
        if isinstance(o, dict)
    }
    found: set[str] = set()
    for label in labels:
        option_id = by_label.get(normalize_text(label, ignore_case=True))
        if option_id is None:
            return None
        found.add(option_id)
    return found


def _truth(choices: Sequence[str]) -> Optional[bool]:
    if len(choices) != 1:
        return None
    word = unicodedata.normalize("NFKC", choices[0]).strip().upper()
    if word in _TRUE_WORDS:
        return True
    if word in _FALSE_WORDS:
        return False
    return None


def _number(text: str) -> Optional[Decimal]:
    try:
        if text.count("/") == 1:
            top, bottom = text.split("/")
            return Decimal(top) / Decimal(bottom)
        return Decimal(text)
    except (InvalidOperation, ZeroDivisionError):
        return None


def _blank_matches(blank: Dict[str, Any], written: str) -> bool:
    match = blank.get("match")
    ignore_case = match == "ignore_case"
    got = normalize_text(written, ignore_case=ignore_case)
    for accept in blank.get("accept") or []:
        want = normalize_text(rich_doc_to_markdown(accept), ignore_case=ignore_case)
        if not want:
            continue
        if got == want:
            return True
        if match == "numeric":
            left, right = _number(got), _number(want)
            if left is not None and left == right:
                return True
    return False


def _judge_blanks(blanks: List[Any], max_score: Decimal, parts: Sequence[str]) -> Verdict:
    """逐空比对并按空均分。对不上的可能是等价写法,不直接判错,交老师看。"""
    rule = SuggestionMethod.RULE
    if len(parts) != len(blanks):
        return Verdict(None, rule, ReviewReason.UNREADABLE)
    hits = sum(_blank_matches(b, p) for b, p in zip(blanks, parts) if isinstance(b, dict))
    if hits == len(blanks):
        return Verdict(max_score, rule)
    return Verdict(_round(max_score * hits / len(blanks)), rule, ReviewReason.MISMATCH)


def _judge_slots(
    slots: List[Any],
    options: Any,
    max_score: Decimal,
    parts: Sequence[str],
    slot_scores: Dict[str, Any],
) -> Verdict:
    rule = SuggestionMethod.RULE
    if len(parts) != len(slots):
        return Verdict(None, rule, ReviewReason.UNREADABLE)
    if any(not s.get("correct") for s in slots):
        return Verdict(None, rule, ReviewReason.NO_ANSWER)
    # 小题分不全时按空位均分,避免部分小题没有分值。
    scored = all(slot_scores.get(s["id"]) is not None for s in slots)
    total = Decimal("0")
    reason: Optional[ReviewReason] = None
    for slot, part in zip(slots, parts):
        if not part.strip():
            reason = ReviewReason.BLANK
            continue
        chosen = _option_ids([part], options)
        if chosen is None:
            reason = reason or ReviewReason.UNREADABLE
            continue
        if chosen == {str(slot["correct"])}:
            total += Decimal(str(slot_scores[slot["id"]])) if scored else max_score / len(slots)
    return Verdict(min(_round(total), max_score), rule, reason)


def _model_score(raw: Optional[float], max_score: Decimal) -> Optional[Decimal]:
    """模型给的分数;缺失或越界视为无效,不做截断以免掩盖错误。"""
    if raw is None:
        return None
    try:
        score = _round(Decimal(str(raw)))
    except InvalidOperation:
        return None
    return score if 0 <= score <= max_score else None

# endregion
