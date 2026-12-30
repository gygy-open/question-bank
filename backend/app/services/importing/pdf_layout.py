"""按版面坐标还原 PDF 文字层里会丢失的信息:代码缩进、填空横线、代码中的方框。

纯文本提取只拿得到字符:缩进是靠坐标排出来的,横线和方框是单独绘制的图形。这里只改写
确实含有这些元素的页面,其余页面仍用 PyMuPDF 的默认提取结果。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

import pymupdf

from app.services.question_content_converter import BLANK_LABEL_PATTERN

_INDENT = "    "
_X_TOLERANCE = 2.0
_DOCSTRING_MAX_LINES = 30

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_STRING_RE = re.compile(r""""[^"]*"|'[^']*'|“[^”]*”|”[^”]*”|‘[^’]*’""")
_COMMENT_RE = re.compile(r"#.*")
_DOCSTRING_QUOTES = ("'''", '"""')
_CODE_LINE_RE = re.compile(
    r"^(?:(?:def|class|for|while|if|elif|else|try|except|finally|with|return|import|from|print|break|continue|pass)\b"
    r"|[A-Za-z_]\w*(?:\s*\.\s*\w+|\[[^\]]*\])*(?:\s*,\s*[A-Za-z_]\w*)*\s*(?:\*\*|//|[+\-*/%])?=(?!=)"
    r"|[A-Za-z_]\w*(?:\s*\.\s*\w+)*\s*\(.*\)\s*$)"
)
# 只凭赋值号会把数学式子当成代码,代码段里还必须出现这类 Python 特征。
_PYTHON_SIGNAL_RE = re.compile(
    r"\bdef \w+\s*\(|^(?:for|while|if|elif)\b.*:$|^else\s*:|^import \w|^from [\w.]+ import"
    r"|\b(?:print|input|len|range|int|str)\s*\(|\.(?:append|read_excel|groupby)\("
)
_BLANK_ONLY_RE = re.compile(rf"^_{{2,}}(?:{BLANK_LABEL_PATTERN})?_*\s*:?$")
_PAGE_NUMBER_RE = re.compile(r"^\d+\s*/\s*\d+$")


@dataclass
class _Char:
    text: str
    x0: float
    x1: float
    baseline: float


@dataclass
class _RawLine:
    y0: float
    y1: float
    size: float
    chars: List[_Char]


@dataclass
class _Line:
    page: int
    x: float
    y: float
    text: str
    barrier: bool = False  # 代码段不得跨越(表格单元格边界)
    box: bool = False  # 方框只在代码段里输出
    code: Optional[int] = None


@dataclass
class LayoutPage:
    text: str
    continues_code: bool = False  # 开头的代码段接续上一页末尾


@dataclass
class _Graphics:
    underlines: List[pymupdf.Rect] = field(default_factory=list)
    boxes: List[pymupdf.Rect] = field(default_factory=list)


def _read_graphics(page: pymupdf.Page) -> _Graphics:
    horizontals: List[pymupdf.Rect] = []
    verticals: List[pymupdf.Rect] = []
    result = _Graphics()
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        if rect.height <= 1.5 and rect.width >= 4:
            horizontals.append(rect)
        elif rect.width <= 1.5 and rect.height >= 8:
            verticals.append(rect)
        elif (
            "s" in drawing["type"]
            and [item[0] for item in drawing["items"]] == ["re"]
            and rect.width >= 40
            and 10 <= rect.height <= 80
        ):
            result.boxes.append(rect)

    merged: List[pymupdf.Rect] = []
    for rect in sorted(horizontals, key=lambda r: (round(r.y0), r.x0)):
        if merged and abs(merged[-1].y0 - rect.y0) < 1 and rect.x0 - merged[-1].x1 < 1.5:
            merged[-1] |= rect
        else:
            merged.append(pymupdf.Rect(rect))

    for rect in merged:
        # 两端挨着竖线的是表格框线,不是填空。
        is_border = any(
            min(abs(v.x0 - rect.x0), abs(v.x0 - rect.x1)) <= 1.5 and v.y0 - 2 <= rect.y0 <= v.y1 + 2
            for v in verticals
        )
        if not is_border and 12 <= rect.width < page.rect.width * 0.7:
            result.underlines.append(rect)
    return result


def _read_lines(page: pymupdf.Page) -> List[_RawLine]:
    flags = pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    lines: List[_RawLine] = []
    for block in page.get_text("rawdict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            chars = [
                _Char(c["c"], c["bbox"][0], c["bbox"][2], c["origin"][1])
                for span in line["spans"]
                for c in span["chars"]
            ]
            if chars:
                size = max(span["size"] for span in line["spans"])
                lines.append(_RawLine(line["bbox"][1], line["bbox"][3], size, chars))
    return lines


def _apply_underlines(lines: List[_RawLine], underlines: List[pymupdf.Rect]) -> bool:
    """把“下面画了线、上面只有空白或序号”的位置换成下划线字符。"""
    applied = False
    for rule in underlines:
        def on_rule(char: _Char) -> bool:
            return -1.5 <= rule.y0 - char.baseline <= 6

        def overlaps(char: _Char) -> bool:
            return rule.x0 - 1 <= (char.x0 + char.x1) / 2 <= rule.x1 + 1

        row = [line for line in lines if any(on_rule(c) for c in line.chars)]
        if not row:
            continue
        covered = [(line, c) for line in row for c in line.chars if on_rule(c) and overlaps(c)]
        label = "".join(c.text for _, c in sorted(covered, key=lambda item: item[1].x0)).strip()
        if label and not re.fullmatch(BLANK_LABEL_PATTERN, label):
            continue
        # 分数线下方紧挨着分母。
        if any(
            rule.y0 - 1 <= line.y0 <= rule.y0 + 2 and any(overlaps(c) and c.text.strip() for c in line.chars)
            for line in lines
        ):
            continue

        target = covered[0][0] if covered else row[0]
        baseline = next(c.baseline for c in target.chars if on_rule(c))
        for line, char in covered:
            line.chars.remove(char)
        total = max(4, round(rule.width / (target.size * 0.5)))
        if label:
            side = "_" * max(2, (total - 1) // 2)
            text = f"{side}{label}{side}"
        else:
            text = "_" * total
        target.chars.append(_Char(text, rule.x0, rule.x1, baseline))
        applied = True
    return applied


def _join_chars(chars: List[_Char], size: float) -> Tuple[float, str]:
    chars = sorted(chars, key=lambda c: c.x0)
    parts: List[str] = []
    previous: Optional[_Char] = None
    for char in chars:
        if previous is not None:
            gap = char.x0 - previous.x1
            if gap > size * 0.5 and not previous.text.isspace() and not char.text.isspace():
                parts.append(" " * max(1, round(gap / (size * 0.25))))
        parts.append(char.text)
        previous = char
    x = next((c.x0 for c in chars if not c.text.isspace()), chars[0].x0 if chars else 0.0)
    return x, "".join(parts).replace("\u00a0", " ").strip()


def _group_rows(page_index: int, lines: List[_RawLine]) -> List[_Line]:
    """把同一视觉行上的多段文字合成一行。"""
    rows: List[_RawLine] = []
    for line in sorted(lines, key=lambda item: (item.y0 + item.y1) / 2):
        if not line.chars:
            continue
        if rows:
            last = rows[-1]
            overlap = min(last.y1, line.y1) - max(last.y0, line.y0)
            if overlap > 0.5 * min(last.y1 - last.y0, line.y1 - line.y0):
                last.chars.extend(line.chars)
                last.size = max(last.size, line.size)
                continue
        rows.append(_RawLine(line.y0, line.y1, line.size, list(line.chars)))
    result = []
    for row in rows:
        x, text = _join_chars(row.chars, row.size)
        result.append(_Line(page_index, x, row.y0, text))
    return result


def _skeleton(text: str) -> str:
    return _COMMENT_RE.sub("", _STRING_RE.sub("''", text)).strip()


def _is_code_line(text: str) -> bool:
    skeleton = _skeleton(text)
    return bool(_CODE_LINE_RE.match(skeleton)) and not _CJK_RE.search(skeleton)


def _has_python_signal(text: str) -> bool:
    return bool(_PYTHON_SIGNAL_RE.search(_skeleton(text)))


def _code_table_lines(
    page: pymupdf.Page, page_index: int, lines: List[_RawLine]
) -> Tuple[List[_Line], List[_RawLine]]:
    """含代码的表格按单元格展开,否则左右两栏代码会串成一行。返回 (表格行, 剩余行)。"""
    result: List[_Line] = []
    for table in page.find_tables().tables:
        cells = sorted((c for c in table.cells if c), key=lambda c: (round(c[1]), c[0]))
        if len(cells) < 2:
            continue
        cell_lines: List[List[_Line]] = []
        for x0, y0, x1, y1 in cells:
            inside = [
                _RawLine(line.y0, line.y1, line.size, chars)
                for line in lines
                if (chars := [
                    c for c in line.chars
                    if x0 <= (c.x0 + c.x1) / 2 < x1 and y0 < c.baseline <= y1
                ])
            ]
            cell_lines.append(_group_rows(page_index, inside))
        if not any(_has_python_signal(line.text) for group in cell_lines for line in group):
            continue
        top = table.bbox[1]
        for group in cell_lines:
            if group:
                group[0].barrier = True
            for line in group:
                line.y = top + len(result) * 1e-3
                result.append(line)
        bbox = pymupdf.Rect(table.bbox)
        for line in lines:
            line.chars = [c for c in line.chars if not bbox.contains(pymupdf.Point((c.x0 + c.x1) / 2, c.baseline))]
    return result, [line for line in lines if line.chars]


def _page_lines(page: pymupdf.Page, page_index: int) -> Tuple[List[_Line], bool]:
    graphics = _read_graphics(page)
    raw = _read_lines(page)
    changed = _apply_underlines(raw, graphics.underlines)
    table_lines: List[_Line] = []
    if any(_has_python_signal(_join_chars(line.chars, line.size)[1]) for line in raw):
        table_lines, raw = _code_table_lines(page, page_index, raw)

    lines = _group_rows(page_index, raw)
    for rect in graphics.boxes:
        if any(rect.contains(pymupdf.Point(c.x0, c.baseline)) and c.text.strip() for r in raw for c in r.chars):
            continue
        inner = max(4, round(rect.width / 6) - 2)
        for offset, text in enumerate(
            (f"┌{'─' * inner}┐", f"│{' ' * inner}│", f"└{'─' * inner}┘")
        ):
            lines.append(_Line(page_index, rect.x0, rect.y0 + offset * 0.1, text, box=True))
    lines.sort(key=lambda line: line.y)

    if table_lines:
        top = table_lines[0].y
        position = next((i for i, line in enumerate(lines) if line.y > top), len(lines))
        if position < len(lines):
            lines[position].barrier = True
        lines[position:position] = table_lines

    footer = page.rect.height * 0.9
    return [l for l in lines if not (l.y > footer and _PAGE_NUMBER_RE.match(l.text))], changed


def _opens_docstring(lines: List[_Line], index: int) -> Optional[int]:
    """lines[index] 开启的文档字符串在哪一行闭合;不是开头或找不到闭合时返回 None。"""
    text = lines[index].text
    quote = next((q for q in _DOCSTRING_QUOTES if text.startswith(q)), None)
    if quote is None:
        return None
    if text.count(quote) >= 2:
        return index
    for end in range(index + 1, min(len(lines), index + _DOCSTRING_MAX_LINES)):
        if lines[end].barrier:
            break
        if quote in lines[end].text:
            return end
    return None


def _mark_code(lines: List[_Line]) -> None:
    index, block = 0, 0
    while index < len(lines):
        if not (_is_code_line(lines[index].text) or _opens_docstring(lines, index) is not None):
            index += 1
            continue
        end = index
        while end < len(lines) and not (end > index and lines[end].barrier):
            line = lines[end]
            closing = _opens_docstring(lines, end)
            if closing is not None:
                end = closing + 1
            elif (
                not line.text
                or line.box
                or line.text.startswith(("#",) + _DOCSTRING_QUOTES)
                or _BLANK_ONLY_RE.match(line.text)
                or _is_code_line(line.text)
                or (line.x > lines[index].x + _X_TOLERANCE and not _CJK_RE.search(_skeleton(line.text)))
            ):
                end += 1
            else:
                break
        last = end
        while last > index and not lines[last - 1].text:
            last -= 1
        segment = lines[index:last]
        if sum(1 for l in segment if l.text and not l.box) >= 2 and any(_has_python_signal(l.text) for l in segment):
            for line in segment:
                line.code = block
            block += 1
        index = max(end, index + 1)


def _indented(segment: List[_Line]) -> List[str]:
    """按行首横坐标的嵌套关系生成缩进,不依赖原稿用了几个空格或制表符。"""
    stack = [min(line.x for line in segment if line.text)]
    result = []
    for line in segment:
        if not line.text:
            result.append("")
            continue
        while len(stack) > 1 and line.x < stack[-1] - _X_TOLERANCE:
            stack.pop()
        if line.x > stack[-1] + _X_TOLERANCE:
            stack.append(line.x)
        result.append(_INDENT * (len(stack) - 1) + line.text)
    return result


def extract_layout_pages(doc: pymupdf.Document) -> Dict[int, LayoutPage]:
    """返回需要用版面重建结果替换默认提取文本的页面(页下标 → 内容)。"""
    lines: List[_Line] = []
    changed: Set[int] = set()
    for page_index, page in enumerate(doc):
        page_lines, has_blank = _page_lines(page, page_index)
        lines.extend(page_lines)
        if has_blank:
            changed.add(page_index)
    _mark_code(lines)
    changed.update(line.page for line in lines if line.code is not None)

    indented: Dict[int, str] = {}
    for block in {line.code for line in lines if line.code is not None}:
        segment = [line for line in lines if line.code == block]
        indented.update({id(line): text for line, text in zip(segment, _indented(segment))})

    result: Dict[int, LayoutPage] = {}
    for page_index in sorted(changed):
        page_lines = [l for l in lines if l.page == page_index and (l.code is not None or not l.box)]
        out: List[str] = []
        current: Optional[int] = None
        for line in page_lines:
            if line.code != current:
                if current is not None:
                    out.append("```")
                if line.code is not None:
                    out.append("```python")
                current = line.code
            out.append(indented.get(id(line), line.text))
        if current is not None:
            out.append("```")

        first = next((l for l in page_lines if l.text), None)
        continues = first is not None and first.code is not None and any(
            l.code == first.code and l.page < page_index for l in lines
        )
        result[page_index] = LayoutPage("\n".join(out).strip("\n"), continues)
    return result
