"""Brand icon, drawn with PIL so no SVG renderer / bundled asset is needed.

Reproduces ``frontend/public/logo.svg``: an open (right-gap) ring in faded
brand colour plus a solid checkmark, on a transparent background. Used for
the system-tray icon and, at build time, to generate the ``.ico`` embedded in
the packaged executable (and the installer).

The preview channel uses the same shape in an amber palette.
"""

from typing import Optional, Tuple

from PIL import Image, ImageDraw

RGBA = Tuple[int, int, int, int]

_STABLE = (0, 124, 132)  # #007C84, keep in sync with frontend/public/logo.svg
_PREVIEW = (180, 83, 9)  # #B45309 (Tailwind amber-700)
_RING_ALPHA = 77  # ring at ~0.3 opacity
# PIL 的 arc / line / ellipse 没有抗锯齿,所以先按倍数放大绘制再缩小,由缩小过程产生平滑边缘。
_SUPERSAMPLE = 8
_SUPERSAMPLE_LARGE = 4  # 大图本身像素足够,用较小的倍数控制内存与耗时
_LARGE_ICON = 256


def _palette(preview: bool) -> Tuple[RGBA, RGBA]:
    r, g, b = _PREVIEW if preview else _STABLE
    return (r, g, b, 255), (r, g, b, _RING_ALPHA)


def _resolve(preview: Optional[bool]) -> bool:
    if preview is None:
        from app.channel import PREVIEW

        return PREVIEW
    return preview


def make_icon(size: int = 256, preview: Optional[bool] = None) -> "Image.Image":
    """Draw the logo; ``preview`` defaults to the running channel (``app.channel.PREVIEW``)."""
    preview = _resolve(preview)
    solid, faded = _palette(preview)
    factor = _SUPERSAMPLE_LARGE if size > _LARGE_ICON else _SUPERSAMPLE
    canvas = size * factor
    scale = canvas / 100.0  # logo is authored in a 100x100 viewBox
    # stroke-width: 10;最终图上至少 2px,保证 16px 小图标的线条仍然清楚。
    width = max(2 * factor, round(10 * scale))

    img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    def pt(x: float, y: float) -> "tuple[float, float]":
        return (x * scale, y * scale)

    def dot(cx: float, cy: float, radius: float) -> None:
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=solid)

    # Open ring (the system / "Q"), faded. Circle r=30 centred at (50, 50),
    # drawn clockwise from ~32deg to ~332deg leaving a gap on the right.
    x0, y0 = pt(20, 20)
    x1, y1 = pt(80, 80)
    draw.arc([x0, y0, x1, y1], start=32, end=332, fill=faded, width=width)

    # Checkmark (the answer), solid, with round caps/joints.
    points = [pt(38, 52), pt(52, 66), pt(82, 30)]
    draw.line(points, fill=solid, width=width, joint="curve")
    for cx, cy in (points[0], points[2]):
        dot(cx, cy, width / 2)

    # reduce 会按透明度加权平均,边缘不会混入透明像素的黑色。
    return img.reduce(factor)


def save_ico(path: str, sizes=(16, 24, 32, 48, 64, 128, 256), preview: Optional[bool] = None) -> None:
    """Write a multi-resolution Windows ``.ico`` at ``path``.

    Each size is drawn natively (not downscaled from 256px) so strokes keep
    their minimum pixel width at small tray/taskbar sizes.
    """
    preview = _resolve(preview)
    images = [make_icon(s, preview) for s in sorted(sizes, reverse=True)]
    images[0].save(path, format="ICO", sizes=[(s, s) for s in sizes], append_images=images[1:])


def make_app_icon(size: int = 1024, preview: Optional[bool] = None) -> "Image.Image":
    """macOS app icon: the logo on a white rounded square, following Apple's icon grid.

    Dock/Finder icons are expected to carry their own background plate (a bare transparent
    glyph looks broken next to other apps), unlike the tray/menu-bar icon.
    """
    canvas = 1024
    img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    inset, radius = 100, 185  # 824px body with ~22.5% corner radius
    box = [inset, inset, canvas - inset, canvas - inset]

    shadow = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [box[0], box[1] + 12, box[2], box[3] + 12], radius=radius, fill=(0, 0, 0, 60)
    )
    from PIL import ImageFilter

    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(14)))
    ImageDraw.Draw(img).rounded_rectangle(box, radius=radius, fill=(255, 255, 255, 255))

    logo_size = 680
    logo = make_icon(logo_size, preview)
    offset = (canvas - logo_size) // 2
    img.alpha_composite(logo, (offset, offset))
    if size != canvas:
        img = img.resize((size, size), Image.LANCZOS)
    return img


def save_icns(path: str, preview: Optional[bool] = None) -> None:
    """Write the macOS ``.icns`` bundle icon (Pillow derives the smaller sizes)."""
    make_app_icon(1024, _resolve(preview)).save(path, format="ICNS")


def _load_splash_font(size: int, *, bold: bool = False) -> Tuple["ImageFont.ImageFont", bool]:
    """加载启动图字体，并返回 ``(font, supports_cjk)``。

    优先选用各平台清晰的无衬线中文字体（Windows 微软雅黑、macOS 苹方、Linux Noto CJK）；
    若构建环境缺少中文字体，则退回到英文无衬线字体或 Pillow 默认字体，并标记不支持 CJK，
    避免启动图渲染出方块乱码。
    """
    from pathlib import Path
    from PIL import ImageFont

    # 支持中英文的字体候选（含 Windows 打包机必装的微软雅黑）。
    cjk_candidates = (
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
        if bold
        else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    )
    for font_path in cjk_candidates:
        if Path(font_path).is_file():
            try:
                return ImageFont.truetype(font_path, size), True
            except OSError:
                continue

    # 仅支持拉丁字符的清晰回退字体（如无头 Linux 测试环境）。
    latin_candidates = (
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for font_path in latin_candidates:
        if Path(font_path).is_file():
            try:
                return ImageFont.truetype(font_path, size), False
            except OSError:
                continue

    return ImageFont.load_default(), False


def save_splash(path: str, width: int = 460, height: int = 220, preview: Optional[bool] = None) -> None:
    """生成简洁的静态启动卡片 PNG（Logo + 品牌名 + 引导文案，无动态文件名刷屏）。

    配合 ``run.spec`` 中 ``Splash(..., text_pos=None)`` 使用，彻底隐藏 PyInstaller 解压路径。
    """
    preview = _resolve(preview)
    solid, _ = _palette(preview)
    brand_rgb = solid[:3]

    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    # 外圈 1px 浅灰描边，防止白底启动卡与浅色桌面/窗口融为一体。
    draw.rectangle([0, 0, width - 1, height - 1], outline=(229, 231, 235), width=1)
    # 顶部 3px 品牌色强调条（正式版青绿 / 测试版琥珀色）。
    draw.rectangle([0, 0, width - 1, 2], fill=brand_rgb)

    # 居中品牌图标。
    logo_size = 76
    logo = make_icon(logo_size, preview)
    img.paste(logo, ((width - logo_size) // 2, 28), logo)

    # 标题与副标题（均水平居中；根据字体能力自动选择中英双语或纯英文，避免乱码）。
    title_font, _ = _load_splash_font(20, bold=True)
    sub_font, has_cjk = _load_splash_font(13, bold=False)

    title = "QuestionBank Preview" if preview else "QuestionBank"
    subtitle = "正在启动本地服务，稍后将自动打开界面…" if has_cjk else "Starting local service, opening shortly…"

    draw.text((width / 2, 128), title, fill=(17, 24, 39), font=title_font, anchor="mm")
    draw.text((width / 2, 162), subtitle, fill=(107, 114, 128), font=sub_font, anchor="mm")

    img.save(path, format="PNG")
