"""桌面端启动体验单元测试：应用模式窗口、默认浏览器回退、静态启动图与打包配置校验。"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, List

import pytest
from PIL import Image

from app import branding, channel, desktop_browser


def test_open_ui_prefers_app_mode_when_browser_available(monkeypatch: pytest.MonkeyPatch) -> None:
    """检测到 Edge/Chrome 时，应通过 --app=<url> 启动独立窗口，不调用 webbrowser.open。"""
    launched: List[tuple[list[str], dict[str, Any]]] = []
    browser_calls: List[str] = []

    monkeypatch.setattr(desktop_browser, "find_app_browser", lambda: "/usr/bin/msedge")
    monkeypatch.setattr(
        desktop_browser.subprocess,
        "Popen",
        lambda cmd, **kwargs: launched.append((cmd, kwargs)),
    )
    monkeypatch.setattr(desktop_browser.webbrowser, "open", lambda url: browser_calls.append(url))

    mode = desktop_browser.open_ui("http://127.0.0.1:8000/")

    assert mode == "app"
    assert len(launched) == 1
    assert launched[0][0] == ["/usr/bin/msedge", "--app=http://127.0.0.1:8000/"]
    assert browser_calls == []


def test_open_ui_falls_back_to_default_browser_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """未找到 Edge/Chrome 时，应平滑回退到系统默认浏览器。"""
    browser_calls: List[str] = []

    monkeypatch.setattr(desktop_browser, "find_app_browser", lambda: None)
    monkeypatch.setattr(desktop_browser.webbrowser, "open", lambda url: browser_calls.append(url))

    mode = desktop_browser.open_ui("http://127.0.0.1:8000/")

    assert mode == "browser"
    assert browser_calls == ["http://127.0.0.1:8000/"]


def test_open_ui_falls_back_when_app_launch_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """即使找到了浏览器路径，若 Popen 抛 OSError 也必须自动回退默认浏览器。"""
    browser_calls: List[str] = []

    def _raise_oserror(*_args: Any, **_kwargs: Any) -> None:
        raise OSError("cannot execute")

    monkeypatch.setattr(desktop_browser, "find_app_browser", lambda: "/broken/chrome")
    monkeypatch.setattr(desktop_browser.subprocess, "Popen", _raise_oserror)
    monkeypatch.setattr(desktop_browser.webbrowser, "open", lambda url: browser_calls.append(url))

    mode = desktop_browser.open_ui("http://127.0.0.1:8000/")

    assert mode == "browser"
    assert browser_calls == ["http://127.0.0.1:8000/"]


def test_open_in_browser_always_uses_default_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    """托盘「在浏览器中打开」应绕过应用模式，直接调用默认浏览器。"""
    browser_calls: List[str] = []
    monkeypatch.setattr(desktop_browser.webbrowser, "open", lambda url: browser_calls.append(url))

    desktop_browser.open_in_browser("http://127.0.0.1:8000/")

    assert browser_calls == ["http://127.0.0.1:8000/"]


def test_find_app_browser_windows_prefers_edge_over_chrome(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows 上同时存在 Edge 与 Chrome 时优先选系统自带的 Edge，仅存在 Chrome 时也能命中。"""
    pf86 = tmp_path / "pf86"
    pf = tmp_path / "pf"
    edge = pf86 / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    chrome = pf / "Google" / "Chrome" / "Application" / "chrome.exe"
    edge.parent.mkdir(parents=True)
    chrome.parent.mkdir(parents=True)
    edge.write_bytes(b"")
    chrome.write_bytes(b"")

    monkeypatch.setenv("PROGRAMFILES(X86)", str(pf86))
    monkeypatch.setenv("PROGRAMFILES", str(pf))
    monkeypatch.delenv("LOCALAPPDATA", raising=False)

    assert desktop_browser.find_app_browser(platform="win32") == str(edge)

    edge.unlink()
    assert desktop_browser.find_app_browser(platform="win32") == str(chrome)


@pytest.mark.parametrize("size", [16, 20, 32, 256])
def test_make_icon_has_smooth_edges(size: int) -> None:
    """图标边缘应有抗锯齿过渡，且缩小时不能混入透明像素的黑色。"""
    img = branding.make_icon(size, preview=False)
    assert img.size == (size, size)

    # 没有抗锯齿时只会出现 透明 / 圆环 / 对勾 三种不透明度。
    alphas = {alpha for _count, alpha in img.getchannel("A").getcolors()}
    assert alphas - {0, branding._RING_ALPHA, 255}

    # 较不透明的像素都应接近品牌色；低透明度像素受 8 位取整影响较大，不参与比较。
    for _count, (r, g, b, alpha) in img.getcolors(maxcolors=size * size):
        if alpha >= branding._RING_ALPHA:
            assert all(abs(got - want) <= 3 for got, want in zip((r, g, b), branding._STABLE))


def test_save_splash_generates_branded_card(tmp_path: Path) -> None:
    """静态启动图应生成带顶部品牌色条与浅灰边框的 460x220 PNG。"""
    stable_path = tmp_path / "splash-stable.png"
    preview_path = tmp_path / "splash-preview.png"

    branding.save_splash(str(stable_path), preview=False)
    branding.save_splash(str(preview_path), preview=True)

    with Image.open(stable_path) as img:
        assert img.size == (460, 220)
        # 顶部强调条应为正式版品牌青绿色。
        assert img.getpixel((230, 1)) == branding._STABLE
        # 底部 1px 描边应为浅灰色而非纯白。
        assert img.getpixel((230, 219)) == (229, 231, 235)

    with Image.open(preview_path) as img:
        assert img.size == (460, 220)
        # 测试版顶部强调条应为琥珀色。
        assert img.getpixel((230, 1)) == branding._PREVIEW


def test_has_splash_reflects_pyinstaller_ipc_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """has_splash 应准确反映 PyInstaller Splash IPC 环境变量是否存在。"""
    monkeypatch.delenv("_PYI_SPLASH_IPC", raising=False)
    assert channel.has_splash() is False

    monkeypatch.setenv("_PYI_SPLASH_IPC", "12345")
    assert channel.has_splash() is True


def test_run_spec_uses_static_splash_and_onedir_collect() -> None:
    """防回归校验：run.spec 必须保持 text_pos=None（禁止刷文件名）并启用 Windows onedir COLLECT。"""
    spec_path = Path(__file__).resolve().parent.parent / "run.spec"
    source = spec_path.read_text(encoding="utf-8")
    tree = ast.parse(source)

    splash_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Splash"
    ]
    assert len(splash_calls) == 1
    splash_kw = {kw.arg: kw.value for kw in splash_calls[0].keywords}
    assert "text_pos" in splash_kw
    assert isinstance(splash_kw["text_pos"], ast.Constant) and splash_kw["text_pos"].value is None

    collect_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "COLLECT"
    ]
    # macOS 与 Windows 两个分支均应使用 COLLECT（onedir）。
    assert len(collect_calls) == 2
