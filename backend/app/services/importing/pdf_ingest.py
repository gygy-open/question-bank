"""PDF 摄取:电子版文本与内嵌图提取、文字层健康度检测、以及视觉分页渲染。

采用「电子版优先走文本,扫描件/严重乱码/手动强制走视觉」的混合策略:
- structured(按标签):只走本地文本层,扫描件直接报错;
- auto / ai:若 force_vision=True 则渲染页图走视觉;否则先检查文字层健康度,
  扫描件或严重乱码自动降级为视觉,正常电子版走文本并在检测到数学字体时给出核对提示。
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable, Dict, List, Optional, Set, Tuple

import pymupdf

from app.core import storage

from .pdf_layout import LayoutPage, extract_layout_pages

logger = logging.getLogger(__name__)

# 视觉分页识别的单次 PDF 页数上限,避免误传超长教辅导致高额 Token 消耗或超时。
PDF_VISION_MAX_PAGES = 30
PDF_VISION_DPI = 150
PDF_VISION_JPEG_QUALITY = 85

# 每页平均有效非空白字符数低于该阈值时判定为扫描件。
_SCANNED_AVG_CHARS_THRESHOLD = 30.0
# 替换字符/私用区字符占比达到该阈值且数量不少于 5 个时,判定文字层严重乱码。
_GARBLED_RATIO_THRESHOLD = 0.08
_GARBLED_MIN_COUNT = 5
# 自定义字体编码(如方正书版 FzBookMaker 缺 ToUnicode 映射)常抽出制表符/方块符 + Latin-1 + 随机符号。
_MOJIBAKE_MIN_CHARS = 40
_BOX_DRAWING_RATIO_THRESHOLD = 0.03
_MOJIBAKE_NOISE_RATIO_THRESHOLD = 0.25
_MOJIBAKE_READABLE_MAX_RATIO = 0.60
_NORMAL_ASCII_PUNCT = set(".,?!;:()-'\"")
# 过滤小于 32x32 像素的装饰/占位小图,减少无意义媒体入库。
_MIN_IMAGE_DIM = 32

_MATH_FONT_HINTS = (
    "cambriamath",
    "cmmi",
    "cmsy",
    "cmex",
    "mt-extra",
    "mtex",
    "symbol",
    "euclid",
    "stix",
    "mathjax",
    "latinmodern-math",
    "xits-math",
    "asana-math",
)

ImageStore = Callable[[bytes, str], Awaitable[Optional[str]]]


@dataclass
class _PdfTextInspection:
    page_count: int
    page_texts: List[str]
    page_images_raw: List[List[Tuple[bytes, str]]]
    is_scanned: bool
    is_garbled: bool
    has_math_fonts: bool
    continued_pages: Set[int] = field(default_factory=set)  # 开头接续上一页代码段的页


@dataclass
class PdfIngestOutput:
    markdown: str = ""
    page_images: List[bytes] = field(default_factory=list)
    pdf_mode: str = "text"  # "text" | "vision"
    warnings: List[str] = field(default_factory=list)


def _is_garbled_char(ch: str) -> bool:
    code = ord(ch)
    return code == 0xFFFD or (0xE000 <= code <= 0xF8FF) or (code < 0x20) or (0x7F <= code <= 0x9F)


def _is_garbled_text(page_texts: List[str]) -> bool:
    """判断提取出的 PDF 文字层是否严重乱码(覆盖 U+FFFD/PUA 以及方正书版等缺 ToUnicode 的自定义编码)。"""
    total_effective = 0
    explicit_garbled = 0
    box_drawing = 0
    latin1_ext = 0
    rare_ascii_sym = 0
    readable_core = 0

    for text in page_texts:
        for ch in text:
            if ch.isspace():
                continue
            total_effective += 1
            code = ord(ch)
            if _is_garbled_char(ch):
                explicit_garbled += 1
            elif 0x2500 <= code <= 0x259F:
                box_drawing += 1
            elif 0x00A0 <= code <= 0x00FF:
                latin1_ext += 1
            elif 0x4E00 <= code <= 0x9FFF or (ch.isascii() and ch.isalnum()):
                readable_core += 1
            elif ch.isascii() and ch not in _NORMAL_ASCII_PUNCT:
                rare_ascii_sym += 1

    if total_effective == 0:
        return False
    if (
        explicit_garbled >= _GARBLED_MIN_COUNT
        and (explicit_garbled / total_effective) >= _GARBLED_RATIO_THRESHOLD
    ):
        return True
    if total_effective >= _MOJIBAKE_MIN_CHARS:
        if (box_drawing / total_effective) >= _BOX_DRAWING_RATIO_THRESHOLD:
            return True
        noise_ratio = (explicit_garbled + box_drawing + latin1_ext + rare_ascii_sym) / total_effective
        readable_ratio = readable_core / total_effective
        if noise_ratio >= _MOJIBAKE_NOISE_RATIO_THRESHOLD and readable_ratio < _MOJIBAKE_READABLE_MAX_RATIO:
            return True
    return False


def _font_looks_math(font_name: str) -> bool:
    normalized = (font_name or "").lower().replace(" ", "")
    return any(hint in normalized for hint in _MATH_FONT_HINTS)


def _open_pdf(file_path: Path) -> pymupdf.Document:
    try:
        doc = pymupdf.open(str(file_path), filetype="pdf")
    except Exception as exc:
        raise ValueError(f"无法打开 PDF 文件，文件可能已损坏: {exc}") from exc
    if doc.is_encrypted:
        doc.close()
        raise ValueError("该 PDF 已加密或受密码保护，请先解除密码后再导入")
    if len(doc) == 0:
        doc.close()
        raise ValueError("PDF 文件不包含任何页面")
    return doc


def _inspect_and_extract_text(file_path: Path) -> _PdfTextInspection:
    doc = _open_pdf(file_path)
    try:
        page_count = len(doc)
        page_texts: List[str] = []
        page_images_raw: List[List[Tuple[bytes, str]]] = []
        total_effective = 0
        has_math_fonts = False

        for page_idx, page in enumerate(doc):
            text = (page.get_text("text", sort=True) or "").strip()
            page_texts.append(text)
            for ch in text:
                if not ch.isspace():
                    total_effective += 1

            if not has_math_fonts:
                try:
                    for font_info in page.get_fonts(full=False):
                        if len(font_info) >= 4 and _font_looks_math(str(font_info[3])):
                            has_math_fonts = True
                            break
                except Exception:  # noqa: BLE001
                    pass

            imgs: List[Tuple[bytes, str]] = []
            seen_xrefs: set[int] = set()
            for img_info in page.get_images(full=True):
                xref = img_info[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                try:
                    extracted = doc.extract_image(xref)
                except Exception:  # noqa: BLE001
                    continue
                if not extracted or not extracted.get("image"):
                    continue
                width = int(extracted.get("width") or 0)
                height = int(extracted.get("height") or 0)
                if width < _MIN_IMAGE_DIM or height < _MIN_IMAGE_DIM:
                    continue
                ext = (extracted.get("ext") or "png").lower()
                imgs.append((extracted["image"], f"pdf-p{page_idx + 1}-img{xref}.{ext}"))
            page_images_raw.append(imgs)

        layout_pages: Dict[int, LayoutPage] = {}
        try:
            layout_pages = extract_layout_pages(doc)
        except Exception:  # noqa: BLE001 - 版面重建失败时沿用默认提取结果
            logger.warning("PDF layout reconstruction failed: %s", file_path.name, exc_info=True)

        avg_chars = total_effective / page_count if page_count else 0.0
        is_scanned = avg_chars < _SCANNED_AVG_CHARS_THRESHOLD
        is_garbled = _is_garbled_text(page_texts)
        continued_pages: Set[int] = set()
        for index, layout in layout_pages.items():
            page_texts[index] = layout.text
            if layout.continues_code:
                continued_pages.add(index)
        return _PdfTextInspection(
            page_count=page_count,
            page_texts=page_texts,
            page_images_raw=page_images_raw,
            is_scanned=is_scanned,
            is_garbled=is_garbled,
            has_math_fonts=has_math_fonts,
            continued_pages=continued_pages,
        )
    finally:
        doc.close()


def _render_pages_to_images(file_path: Path, *, max_pages: int = PDF_VISION_MAX_PAGES) -> List[bytes]:
    doc = _open_pdf(file_path)
    try:
        page_count = len(doc)
        if page_count > max_pages:
            raise ValueError(
                f"该 PDF 共 {page_count} 页，超过视觉识别上限（{max_pages} 页）。请拆分 PDF 后分批导入，或转换为 Word(.docx) 后再导入"
            )
        zoom = PDF_VISION_DPI / 72.0
        matrix = pymupdf.Matrix(zoom, zoom)
        images: List[bytes] = []
        for page in doc:
            pix = page.get_pixmap(matrix=matrix, colorspace=pymupdf.csRGB, alpha=False)
            images.append(pix.tobytes("jpeg", jpg_quality=PDF_VISION_JPEG_QUALITY))
        return images
    finally:
        doc.close()


def render_pdf_pages(data: bytes, *, max_pages: int) -> List[bytes]:
    """把 PDF 逐页转成 JPEG;无法打开、已加密或超过页数上限时抛 ValueError。"""
    with storage.job_dir() as job:
        path = job / "source.pdf"
        path.write_bytes(data)
        return _render_pages_to_images(path, max_pages=max_pages)


async def _assemble_markdown(
    inspection: _PdfTextInspection,
    *,
    store: Optional[ImageStore],
) -> str:
    sections: List[str] = []
    for page_idx, text in enumerate(inspection.page_texts):
        parts: List[str] = []
        if text:
            parts.append(text)
        for img_bytes, img_name in inspection.page_images_raw[page_idx]:
            if store is None:
                continue
            url = await store(img_bytes, img_name)
            if url:
                parts.append(f"![]({url})")
        if not parts:
            continue
        section = "\n\n".join(parts)
        # 跨页的代码段并回一个代码块(上一页末尾有配图时保持两个)。
        if page_idx in inspection.continued_pages and sections and sections[-1].endswith("\n```"):
            section = sections.pop().removesuffix("\n```") + "\n" + section.removeprefix("```python\n")
        sections.append(section)
    return "\n\n".join(sections)


async def ingest_pdf(
    file_path: Path,
    *,
    store: Optional[ImageStore] = None,
    method: str = "auto",
    force_vision: bool = False,
    max_vision_pages: int = PDF_VISION_MAX_PAGES,
) -> PdfIngestOutput:
    """按 method 与 force_vision 执行 PDF 摄取。"""
    if force_vision and method != "structured":
        pages = await asyncio.to_thread(_render_pages_to_images, file_path, max_pages=max_vision_pages)
        return PdfIngestOutput(
            page_images=pages,
            pdf_mode="vision",
            warnings=[
                f"已按图像逐页识别（共 {len(pages)} 页）。视觉识别不会自动裁切题目中的配图，请在审核时按需手动补图。"
            ],
        )

    inspection = await asyncio.to_thread(_inspect_and_extract_text, file_path)

    if method == "structured":
        if inspection.is_scanned:
            raise ValueError("该 PDF 为扫描件（缺少可提取文字），无法按标签解析，请改用「自动」或「AI 识别」模式")
        markdown = await _assemble_markdown(inspection, store=store)
        warnings: List[str] = []
        if inspection.is_garbled:
            warnings.append("检测到 PDF 文字层存在较多异常/乱码字符，按标签解析结果可能不完整，请重点核对或改用视觉重新识别。")
        elif inspection.has_math_fonts:
            warnings.append("检测到 PDF 包含数学符号字体，纯文本提取可能导致公式或排版偏差，请重点核对。")
        return PdfIngestOutput(markdown=markdown, pdf_mode="text", warnings=warnings)

    if inspection.is_scanned or inspection.is_garbled:
        reason = "扫描件（缺少有效文字层）" if inspection.is_scanned else "文字层存在较多乱码字符"
        pages = await asyncio.to_thread(_render_pages_to_images, file_path, max_pages=max_vision_pages)
        return PdfIngestOutput(
            page_images=pages,
            pdf_mode="vision",
            warnings=[
                f"检测到该 PDF 为{reason}，已自动切换为图像逐页识别（共 {len(pages)} 页）。题目配图不会自动裁切，请在审核时按需手动补图。"
            ],
        )

    markdown = await _assemble_markdown(inspection, store=store)
    warnings = []
    if inspection.has_math_fonts:
        warnings.append(
            "本次按 PDF 文字层提取，但检测到页面包含数学符号字体，公式或双栏排版可能存在偏差。如效果不理想，可点击「改用视觉重新识别」。"
        )
    return PdfIngestOutput(markdown=markdown, pdf_mode="text", warnings=warnings)
