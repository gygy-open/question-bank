"""Windows 托盘图标的清晰度增强(仅在 Windows 上由 ``app.tray`` 导入)。

pystray 自带的 Windows 实现有两处会让托盘看起来有锯齿,这里用一个子类分别修正:

1. **图标**:pystray 固定加载 32px(``LR_DEFAULTSIZE``)的图标,再由任务栏缩到 16px,细节会糊。
   这里改为按任务栏实际需要的像素尺寸现画一张,1:1 显示,不经过二次缩放。
2. **菜单文字**:系统菜单字体在非中文 Windows 上是 Segoe UI,它没有汉字,GDI 会按注册表 FontLink
   的顺序逐个找替补。没装日文 Meiryo 时会落到 MS UI Gothic——小字号下它用的是黑白点阵字形,
   于是中文出现锯齿,缺的简体字又换成雅黑,同一行混着两种字体。
   系统菜单不支持单独换字体,所以把文字用微软雅黑预先渲染成带透明度的位图,作为菜单项的图片。
   中文 Windows 的菜单字体本身就含汉字,继续走原生路径,外观不变。

不要改成自绘(``MFT_OWNERDRAW`` / ``HBMMENU_CALLBACK``):只要菜单里有一项自绘,
Windows 就会把整个菜单退回没有主题的老式灰底样式。

pystray 没有为这些行为提供公开接口,因此覆盖了它的内部方法(版本由 uv.lock 锁定);
升级 pystray 时需要在 Windows 上重新确认托盘图标与菜单。
"""

import ctypes
import os
import tempfile
from ctypes import wintypes
from typing import List, NamedTuple, Optional, Tuple

import pystray
from PIL import Image, ImageChops
from pystray._util import win32

from app.branding import make_icon
from app.channel import enable_high_dpi

# 替补字体:Windows 10 / 11 都自带,含完整简体汉字且有平滑的矢量轮廓。
_CJK_FACE = "Microsoft YaHei UI"
# 系统图标字体与其中的勾号,同样是 Windows 10 / 11 自带。
_SYMBOL_FACE = "Segoe MDL2 Assets"
_CHECK_GLYPH = "\uE73E"

_SM_CXSMICON = 49
_SM_CXMENUCHECK = 71
_SPI_GETSCREENREADER = 0x0046
_SPI_GETNONCLIENTMETRICS = 0x0029
_FW_BOLD = 700
_ANTIALIASED_QUALITY = 4
_GGI_MARK_NONEXISTING_GLYPHS = 1
_MISSING_GLYPH = 0xFFFF
_MENU_POPUPITEM = 14  # uxtheme "Menu" 主题中的弹出菜单项
_MPI_NORMAL = 1
_TMT_TEXTCOLOR = 3803


# region Win32 结构体


class _LOGFONTW(ctypes.Structure):
    _fields_ = [
        ("lfHeight", wintypes.LONG),
        ("lfWidth", wintypes.LONG),
        ("lfEscapement", wintypes.LONG),
        ("lfOrientation", wintypes.LONG),
        ("lfWeight", wintypes.LONG),
        ("lfItalic", wintypes.BYTE),
        ("lfUnderline", wintypes.BYTE),
        ("lfStrikeOut", wintypes.BYTE),
        ("lfCharSet", wintypes.BYTE),
        ("lfOutPrecision", wintypes.BYTE),
        ("lfClipPrecision", wintypes.BYTE),
        ("lfQuality", wintypes.BYTE),
        ("lfPitchAndFamily", wintypes.BYTE),
        ("lfFaceName", wintypes.WCHAR * 32),
    ]


class _NONCLIENTMETRICSW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("iBorderWidth", ctypes.c_int),
        ("iScrollWidth", ctypes.c_int),
        ("iScrollHeight", ctypes.c_int),
        ("iCaptionWidth", ctypes.c_int),
        ("iCaptionHeight", ctypes.c_int),
        ("lfCaptionFont", _LOGFONTW),
        ("iSmCaptionWidth", ctypes.c_int),
        ("iSmCaptionHeight", ctypes.c_int),
        ("lfSmCaptionFont", _LOGFONTW),
        ("iMenuWidth", ctypes.c_int),
        ("iMenuHeight", ctypes.c_int),
        ("lfMenuFont", _LOGFONTW),
        ("lfStatusFont", _LOGFONTW),
        ("lfMessageFont", _LOGFONTW),
        ("iPaddedBorderWidth", ctypes.c_int),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


# endregion

# region Win32 函数声明

# 用独立的 WinDLL 实例而不是 ctypes.windll:后者全进程共享,改 argtypes 会影响 pystray 的声明。
_user32 = ctypes.WinDLL("user32")
_gdi32 = ctypes.WinDLL("gdi32")
_uxtheme = ctypes.WinDLL("uxtheme")


def _declare(dll: ctypes.WinDLL, name: str, restype: object, *argtypes: object) -> None:
    """声明函数签名。句柄是指针宽度,缺少声明时 ctypes 会按 32 位 int 截断。"""
    fn = getattr(dll, name)
    fn.restype = restype
    fn.argtypes = argtypes


_declare(
    _user32, "SystemParametersInfoW",
    wintypes.BOOL, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT,
)
_declare(_user32, "GetDpiForWindow", wintypes.UINT, wintypes.HWND)
_declare(_user32, "GetDpiForSystem", wintypes.UINT)
_declare(_user32, "GetSystemMetricsForDpi", ctypes.c_int, ctypes.c_int, wintypes.UINT)
_declare(
    _user32, "SystemParametersInfoForDpi",
    wintypes.BOOL, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT, wintypes.UINT,
)
_declare(_gdi32, "CreateCompatibleDC", wintypes.HDC, wintypes.HDC)
_declare(_gdi32, "DeleteDC", wintypes.BOOL, wintypes.HDC)
_declare(
    _gdi32, "CreateDIBSection",
    wintypes.HBITMAP, wintypes.HDC, ctypes.POINTER(_BITMAPINFOHEADER), wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
)
_declare(_gdi32, "CreateFontIndirectW", wintypes.HFONT, ctypes.POINTER(_LOGFONTW))
_declare(_gdi32, "SelectObject", wintypes.HGDIOBJ, wintypes.HDC, wintypes.HGDIOBJ)
_declare(_gdi32, "DeleteObject", wintypes.BOOL, wintypes.HGDIOBJ)
_declare(_gdi32, "TextOutW", wintypes.BOOL, wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.LPCWSTR, ctypes.c_int)
_declare(_gdi32, "GdiFlush", wintypes.BOOL)
_declare(
    _gdi32, "GetTextExtentPoint32W",
    wintypes.BOOL, wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.SIZE),
)
_declare(
    _gdi32, "GetGlyphIndicesW",
    wintypes.DWORD, wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.WORD), wintypes.DWORD,
)
_declare(_uxtheme, "OpenThemeData", wintypes.HANDLE, wintypes.HWND, wintypes.LPCWSTR)
_declare(_uxtheme, "CloseThemeData", ctypes.c_long, wintypes.HANDLE)
_declare(
    _uxtheme, "GetThemeColor",
    ctypes.c_long, wintypes.HANDLE, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(wintypes.DWORD),
)

# endregion


class _TextStyle(NamedTuple):
    """一次菜单生成中所有文字图片共用的样式。"""

    font: _LOGFONTW
    color: Tuple[int, int, int]
    gutter: int  # 左侧留给勾选标记的宽度
    width: int  # 图片统一宽度;系统会把宽度不同的图片居中/靠右,等宽才能左对齐


class CrispIcon(pystray.Icon):
    """图标按实际像素尺寸绘制、中文菜单用雅黑渲染的 pystray 图标。"""

    def __init__(self, *args, **kwargs) -> None:
        # 销毁菜单不会释放其中的图片,需由我们记录并清理。
        self._text_bitmaps: List[int] = []
        # None 表示当前菜单使用系统原生文字。
        self._text_style: Optional[_TextStyle] = None
        super().__init__(*args, **kwargs)

    # region 图标

    def _show(self) -> None:
        # 显示设置变化、资源管理器重启后 pystray 都会重新 _show:丢弃旧图标,按新的 DPI 重画。
        self._release_icon()
        super()._show()

    def _assert_icon_handle(self) -> None:
        if self._icon_handle:
            return
        size = _user32.GetSystemMetricsForDpi(_SM_CXSMICON, self._dpi())
        fd, path = tempfile.mkstemp(".ico")
        os.close(fd)
        try:
            # 显式传 sizes:Pillow 默认只写入 16/24/32… 等固定尺寸,20px(125% 缩放)会被丢掉。
            make_icon(size).save(path, format="ICO", sizes=[(size, size)])
            self._icon_handle = win32.LoadImage(
                None, path, win32.IMAGE_ICON, size, size, win32.LR_LOADFROMFILE
            )
        finally:
            os.unlink(path)

    # endregion

    # region 菜单

    def _on_notify(self, wparam, lparam):
        # 图片里的字号和颜色是固定的,每次打开前重建,才能跟上缩放、主题和读屏软件的变化。
        if lparam == win32.WM_RBUTTONUP:
            self._update_menu()
        return super()._on_notify(wparam, lparam)

    def _update_menu(self) -> None:
        # 刷新菜单可能发生在后台线程(服务就绪、发现新版本),而 DPI 设置是按线程的。
        enable_high_dpi()
        # 旧菜单在 super() 里才销毁,之后才能释放它引用的图片。
        old_bitmaps, self._text_bitmaps = self._text_bitmaps, []
        super()._update_menu()
        for bitmap in old_bitmaps:
            _gdi32.DeleteObject(bitmap)

    def _create_menu(self, descriptors, callbacks):
        if descriptors:
            try:
                self._text_style = self._resolve_text_style(
                    [item.text for item in descriptors if item is not pystray.Menu.SEPARATOR]
                )
            except Exception:  # noqa: BLE001 - 渲染失败只影响美观,退回系统原生文字
                self._log.error("Failed to prepare tray menu text", exc_info=True)
                self._text_style = None
        return super()._create_menu(descriptors, callbacks)

    def _create_menu_item(self, descriptor, callbacks):
        item = super()._create_menu_item(descriptor, callbacks)
        if descriptor is pystray.Menu.SEPARATOR or self._text_style is None:
            return item
        bitmap = self._draw_bitmap(
            self._text_style, descriptor.text, bold=descriptor.default, checked=bool(descriptor.checked)
        )
        if not bitmap:
            return item

        # 用图片代替原生文字;悬停背景、禁用时变淡仍由系统处理。
        self._text_bitmaps.append(bitmap)
        item.fMask = (item.fMask & ~win32.MIIM_STRING) | win32.MIIM_BITMAP
        item.dwTypeData = None
        item.hbmpItem = bitmap
        # 有图片时系统不再画勾,勾号已画进图片;去掉该状态,避免部分系统在图片后面加选中底色。
        item.fState &= ~win32.MFS_CHECKED
        return item

    def _resolve_text_style(self, texts: List[str]) -> Optional[_TextStyle]:
        """判断菜单是否需要用图片文字,需要时返回样式;系统能正常显示时返回 None。"""
        joined = "".join(texts)
        if joined.isascii():
            return None
        # 图片没有可朗读的文字,开启读屏软件时必须保留原生文字。
        screen_reader = wintypes.BOOL()
        _user32.SystemParametersInfoW(_SPI_GETSCREENREADER, 0, ctypes.byref(screen_reader), 0)
        if screen_reader.value:
            return None
        color = self._theme_text_color()
        if color is None:
            return None  # 高对比度等无主题环境下悬停会反色,固定颜色的图片可能看不清

        # 沿用系统菜单字体的字号(已含 DPI 和用户的文字大小设置),只换字体名。
        native_font = self._menu_logfont()
        cjk_font = _LOGFONTW.from_buffer_copy(native_font)
        cjk_font.lfFaceName = _CJK_FACE
        cjk_font.lfQuality = _ANTIALIASED_QUALITY  # 透明底无法用 ClearType 的彩色次像素,用灰度抗锯齿

        hdc = _gdi32.CreateCompatibleDC(None)
        try:
            if self._covers(hdc, native_font, joined) or not self._covers(hdc, cjk_font, joined):
                return None
            # 统一按更宽的粗体测量,默认项加粗后也不会被截断。
            text_width = max(self._measure(hdc, self._bold(cjk_font), text)[0] for text in texts)
        finally:
            _gdi32.DeleteDC(hdc)
        check_width = _user32.GetSystemMetricsForDpi(_SM_CXMENUCHECK, self._dpi())
        gutter = check_width * 3 // 2  # 勾号加上与文字的间距
        return _TextStyle(cjk_font, color, gutter, gutter + text_width)

    @staticmethod
    def _bold(logfont: _LOGFONTW) -> _LOGFONTW:
        bold = _LOGFONTW.from_buffer_copy(logfont)
        bold.lfWeight = _FW_BOLD
        return bold

    @staticmethod
    def _measure(hdc: int, logfont: _LOGFONTW, text: str) -> Tuple[int, int]:
        font = _gdi32.CreateFontIndirectW(ctypes.byref(logfont))
        old = _gdi32.SelectObject(hdc, font)
        try:
            extent = wintypes.SIZE()
            _gdi32.GetTextExtentPoint32W(hdc, text, len(text), ctypes.byref(extent))
            return extent.cx, extent.cy
        finally:
            _gdi32.SelectObject(hdc, old)
            _gdi32.DeleteObject(font)

    @staticmethod
    def _covers(hdc: int, logfont: _LOGFONTW, text: str) -> bool:
        """字体自身(不含系统回退)是否包含 ``text`` 的全部字形。"""
        font = _gdi32.CreateFontIndirectW(ctypes.byref(logfont))
        old = _gdi32.SelectObject(hdc, font)
        try:
            glyphs = (wintypes.WORD * len(text))()
            _gdi32.GetGlyphIndicesW(hdc, text, len(text), glyphs, _GGI_MARK_NONEXISTING_GLYPHS)
            return _MISSING_GLYPH not in glyphs
        finally:
            _gdi32.SelectObject(hdc, old)
            _gdi32.DeleteObject(font)

    @staticmethod
    def _text_out(hdc: int, logfont: _LOGFONTW, x: int, y: int, text: str) -> None:
        font = _gdi32.CreateFontIndirectW(ctypes.byref(logfont))
        old = _gdi32.SelectObject(hdc, font)
        try:
            _gdi32.TextOutW(hdc, x, y, text, len(text))
        finally:
            _gdi32.SelectObject(hdc, old)
            _gdi32.DeleteObject(font)

    def _draw_bitmap(self, style: _TextStyle, text: str, bold: bool, checked: bool) -> Optional[int]:
        """渲染一项菜单文字,返回预乘 alpha 的 32 位位图句柄。"""
        font = self._bold(style.font) if bold else style.font
        hdc = _gdi32.CreateCompatibleDC(None)
        try:
            width, height = style.width, self._measure(hdc, font, text)[1]
            # biHeight 取负表示自上而下存储,与 PIL 的行序一致。
            header = _BITMAPINFOHEADER(ctypes.sizeof(_BITMAPINFOHEADER), width, -height, 1, 32)
            pixels = ctypes.c_void_p()
            bitmap = _gdi32.CreateDIBSection(hdc, ctypes.byref(header), 0, ctypes.byref(pixels), None, 0)
            if not bitmap:
                return None

            # GDI 不写 alpha 通道:先画成白底黑字,再把"有多黑"换算成不透明度。
            byte_count = width * height * 4
            ctypes.memset(pixels, 0xFF, byte_count)
            old_bitmap = _gdi32.SelectObject(hdc, bitmap)
            self._text_out(hdc, font, style.gutter, 0, text)
            if checked:
                symbol = _LOGFONTW.from_buffer_copy(style.font)
                symbol.lfFaceName = _SYMBOL_FACE
                check_height = self._measure(hdc, symbol, _CHECK_GLYPH)[1]
                self._text_out(hdc, symbol, 0, (height - check_height) // 2, _CHECK_GLYPH)
            _gdi32.GdiFlush()  # 确保绘制已落到内存,再直接读像素
            _gdi32.SelectObject(hdc, old_bitmap)
        finally:
            _gdi32.DeleteDC(hdc)

        drawn = Image.frombuffer(
            "RGB", (width, height), ctypes.string_at(pixels, byte_count), "raw", "BGRX", 0, 1
        )
        alpha = ImageChops.invert(drawn.convert("L"))
        # 菜单要求预乘 alpha,即颜色分量先乘以不透明度。
        r, g, b = (alpha.point([value * channel // 255 for value in range(256)]) for channel in style.color)
        ctypes.memmove(pixels, Image.merge("RGBA", (b, g, r, alpha)).tobytes(), byte_count)
        return bitmap

    @staticmethod
    def _theme_text_color() -> Optional[Tuple[int, int, int]]:
        """当前主题的菜单文字颜色 (r, g, b);没有主题时返回 None。"""
        theme = _uxtheme.OpenThemeData(None, "Menu")
        if not theme:
            return None
        try:
            color = wintypes.DWORD()
            if _uxtheme.GetThemeColor(theme, _MENU_POPUPITEM, _MPI_NORMAL, _TMT_TEXTCOLOR, ctypes.byref(color)) != 0:
                return None
            value = color.value  # COLORREF 的字节序是 0x00BBGGRR
            return value & 0xFF, value >> 8 & 0xFF, value >> 16 & 0xFF
        finally:
            _uxtheme.CloseThemeData(theme)

    # endregion

    # region 字体与 DPI

    def _dpi(self) -> int:
        # 首次创建菜单时窗口还不存在(run() 之后才有),先用主屏的系统 DPI。
        return (_user32.GetDpiForWindow(self._hwnd) if self._hwnd else 0) or _user32.GetDpiForSystem()

    def _menu_logfont(self) -> _LOGFONTW:
        """当前 DPI 下的系统菜单字体。"""
        metrics = _NONCLIENTMETRICSW()
        metrics.cbSize = ctypes.sizeof(metrics)
        _user32.SystemParametersInfoForDpi(
            _SPI_GETNONCLIENTMETRICS, metrics.cbSize, ctypes.byref(metrics), 0, self._dpi()
        )
        return metrics.lfMenuFont

    # endregion
