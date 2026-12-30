"""答卷照片的图像处理:疑似空白判断、缩略图、旋转与缩小。均为同步函数,调用方放到线程里执行。"""
from __future__ import annotations

import io

from PIL import Image, ImageStat

THUMBNAIL_EDGE = 360
JPEG_QUALITY = 85

# 页边常有扫描阴影或装订孔,判断空白时忽略这一比例的边缘。
_BLANK_MARGIN = 0.04
# 比纸面底色暗这么多才算笔迹;铅笔字较淡,阈值不能太大。
_BLANK_CONTRAST = 40
# 笔迹像素占比低于该值视为疑似空白。只作提示,默认仍然入库。
_BLANK_INK_RATIO = 0.002

_TRANSPOSE = {
    90: Image.Transpose.ROTATE_270,
    180: Image.Transpose.ROTATE_180,
    270: Image.Transpose.ROTATE_90,
}


def looks_blank(data: bytes) -> bool:
    with Image.open(io.BytesIO(data)) as source:
        source.draft("L", (800, 800))
        image = source.convert("L")
    image.thumbnail((800, 800))
    width, height = image.size
    dx, dy = int(width * _BLANK_MARGIN), int(height * _BLANK_MARGIN)
    image = image.crop((dx, dy, max(width - dx, dx + 1), max(height - dy, dy + 1)))
    background = ImageStat.Stat(image).median[0]
    histogram = image.histogram()
    ink = sum(histogram[: max(int(background) - _BLANK_CONTRAST, 0)])
    return ink / (image.width * image.height) < _BLANK_INK_RATIO


def shrink(data: bytes, max_edge: int, *, rotation: int = 0) -> bytes:
    """按顺时针角度旋转并缩小到长边不超过 max_edge,返回 JPEG。"""
    with Image.open(io.BytesIO(data)) as source:
        source.draft("RGB", (max_edge, max_edge))
        image = source.convert("RGB")
    image.thumbnail((max_edge, max_edge))
    if rotation % 360:
        image = image.transpose(_TRANSPOSE[rotation % 360])
    return _encode(image)


def rotate(data: bytes, rotation: int) -> bytes:
    """按顺时针角度旋转,不缩放;角度为 0 时原样返回。"""
    if not rotation % 360:
        return data
    with Image.open(io.BytesIO(data)) as source:
        image = source.convert("RGB").transpose(_TRANSPOSE[rotation % 360])
    return _encode(image)


def _encode(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()
