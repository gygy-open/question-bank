"""DOCX 中“带下划线格式的空白”(Word/WPS 的 U 按钮画出的填空横线)→ 下划线字符。

pandoc 会把只含空白的下划线 run 压成一个普通空格,横线信息(和宽度)就此丢失。这里在 pandoc
之前预处理 docx:把连续的、只含空格/制表符的下划线 run 合并成一个由 ``_`` 组成的 run(并去掉
下划线格式),下游沿用「连续下划线 = 填空」的约定(见 question_content_converter)。
带序号的空(``   ①   ``)改写为 ``___①___``。带其他文字的下划线 run(如被强调的词)保持原样。
"""
from __future__ import annotations

import logging
import re
import zipfile
from pathlib import Path
from typing import List

from lxml import etree

from app.services.question_content_converter import BLANK_LABEL_PATTERN

logger = logging.getLogger(__name__)

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_XML_NS = "http://www.w3.org/XML/1998/namespace"
_W = f"{{{_W_NS}}}"

_PART_RE = re.compile(r"^word/(document|footnotes|endnotes)\.xml$")

# 制表符宽度近似为若干个空格;少于该数量的下划线空白更像排版间隔而不是填空。
_TAB_CHARS = 4
_MIN_BLANK_CHARS = 3
# 带序号的下划线两侧至少要有这么多空白才算填空,避免把加下划线的序号当成空。
_MIN_LABEL_PADDING = 2
_WHITESPACE = " \t\u00a0\u3000"


def _has_underline(run: etree._Element) -> bool:
    rpr = run.find(f"{_W}rPr")
    if rpr is None:
        return False
    u = rpr.find(f"{_W}u")
    if u is None:
        return False
    return u.get(f"{_W}val", "single") not in ("none", "0", "false")


def _underlined_text(run: etree._Element) -> str | None:
    """只含空白,或只含一个填空序号的下划线 run 返回其文本(制表符展开);否则返回 None。"""
    if not _has_underline(run):
        return None
    text = ""
    for child in run:
        if child.tag == f"{_W}rPr":
            continue
        if child.tag == f"{_W}t":
            text += child.text or ""
        elif child.tag == f"{_W}tab":
            text += " " * _TAB_CHARS
        else:
            return None
    core = text.strip(_WHITESPACE)
    if core and not re.fullmatch(BLANK_LABEL_PATTERN, core):
        return None
    return text or None


def _rewrite_group(group: List[etree._Element], replacement: str) -> None:
    first = group[0]
    for child in list(first):
        if child.tag != f"{_W}rPr":
            first.remove(child)
    rpr = first.find(f"{_W}rPr")
    if rpr is not None:
        for u in rpr.findall(f"{_W}u"):
            rpr.remove(u)
    t = etree.SubElement(first, f"{_W}t")
    t.set(f"{{{_XML_NS}}}space", "preserve")
    t.text = replacement
    for run in group[1:]:
        run.getparent().remove(run)


def _rewrite_blanks(group: List[tuple[etree._Element, str]]) -> int:
    """处理一组连续的下划线 run,返回改写出的填空数。"""
    text = "".join(part for _, part in group)
    core = text.strip(_WHITESPACE)
    if not core:
        if len(text) < _MIN_BLANK_CHARS:
            return 0
        _rewrite_group([run for run, _ in group], "_" * len(text))
        return 1

    left = len(text) - len(text.lstrip(_WHITESPACE))
    right = len(text) - len(text.rstrip(_WHITESPACE))
    if re.fullmatch(BLANK_LABEL_PATTERN, core) and left + right >= _MIN_LABEL_PADDING:
        line = f"{'_' * max(2, left)}{core}{'_' * max(2, right)}"
        _rewrite_group([run for run, _ in group], line)
        return 1

    # 一组里有多个序号等情况:只改写其中的纯空白段。
    changed = 0
    spaces: List[tuple[etree._Element, str]] = []
    for run, part in [*group, (None, "x")]:
        if not part.strip(_WHITESPACE):
            spaces.append((run, part))
            continue
        if spaces:
            changed += _rewrite_blanks(spaces)
            spaces = []
    return changed


def _convert_part(root: etree._Element) -> int:
    changed = 0
    for parent in list(root.iter()):
        children = list(parent)
        group: List[tuple[etree._Element, str]] = []

        for child in [*children, None]:
            text = _underlined_text(child) if child is not None and child.tag == f"{_W}r" else None
            if text is not None:
                group.append((child, text))
                continue
            if group:
                changed += _rewrite_blanks(group)
                group = []
    return changed


def preprocess_underline_blanks(docx_path: Path, output_path: Path) -> Path:
    """把下划线空白 run 改写为 ``_`` 字符,写出到 output_path。

    没有任何改动时不写新文件,返回原路径。
    """
    with zipfile.ZipFile(docx_path) as zf:
        changed_parts: dict[str, bytes] = {}
        for part in zf.namelist():
            if not _PART_RE.match(part):
                continue
            root = etree.fromstring(zf.read(part))
            if _convert_part(root):
                changed_parts[part] = etree.tostring(
                    root, xml_declaration=True, encoding="UTF-8", standalone=True
                )

        if not changed_parts:
            return docx_path

        with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as out:
            for item in zf.infolist():
                out.writestr(item, changed_parts.get(item.filename) or zf.read(item.filename))
    return output_path
