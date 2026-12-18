"""桌面端界面打开与剪贴板辅助工具。

桌面版把本地 Web 服务包装成贴近原生软件的体验：
* 默认优先使用系统已安装的 Edge / Chrome「应用模式」（``--app=<url>``）打开无地址栏、
  无书签栏的独立窗口，复用用户现有的浏览器配置（登录态、打印、下载目录等），
  同时避免引入额外运行时体积。
* 找不到可用 Chromium 系浏览器或启动失败时，自动回退到系统默认浏览器（``webbrowser.open``）。
* 额外提供显式「在浏览器中打开」与跨平台剪贴板复制能力，供托盘菜单调用。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Iterable, List, Optional


def _windows_candidates() -> List[Path]:
    """返回 Windows 上常见的 Edge / Chrome 安装路径（Edge 优先，Win10/11 默认自带）。"""
    # 依次检查常见的程序目录，去重并跳过空环境变量。
    roots = [
        os.environ.get("PROGRAMFILES(X86)"),
        os.environ.get("PROGRAMFILES"),
        os.environ.get("LOCALAPPDATA"),
    ]
    relative_bins = (
        Path("Microsoft") / "Edge" / "Application" / "msedge.exe",
        Path("Google") / "Chrome" / "Application" / "chrome.exe",
    )
    candidates: List[Path] = []
    seen = set()
    for rel in relative_bins:
        for root in roots:
            if not root:
                continue
            path = Path(root) / rel
            key = str(path).lower()
            if key not in seen:
                seen.add(key)
                candidates.append(path)
    return candidates


def _macos_candidates() -> List[Path]:
    """返回 macOS 上常见的 Chrome / Edge 可执行文件路径。"""
    home_apps = Path.home() / "Applications"
    system_apps = Path("/Applications")
    relative_bins = (
        Path("Google Chrome.app") / "Contents" / "MacOS" / "Google Chrome",
        Path("Microsoft Edge.app") / "Contents" / "MacOS" / "Microsoft Edge",
    )
    return [base / rel for rel in relative_bins for base in (system_apps, home_apps)]


def _which_first(names: Iterable[str]) -> Optional[str]:
    """按优先级在 PATH 中查找第一个存在的可执行文件。"""
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def find_app_browser(platform: Optional[str] = None) -> Optional[str]:
    """查找支持 ``--app=<url>`` 独立窗口模式的浏览器可执行文件路径。

    按平台返回最可靠的 Edge / Chrome 路径；均不存在时返回 ``None``。
    """
    plat = platform or sys.platform
    if plat == "win32":
        # Windows 优先查常见绝对路径（Edge/Chrome 通常不在 PATH 中），再查 PATH 兜底。
        for candidate in _windows_candidates():
            if candidate.is_file():
                return str(candidate)
        return _which_first(("msedge", "msedge.exe", "chrome", "chrome.exe"))

    if plat == "darwin":
        for candidate in _macos_candidates():
            if candidate.is_file():
                return str(candidate)
        return None

    return _which_first(
        ("microsoft-edge", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
    )


def open_in_browser(url: str) -> None:
    """使用系统默认浏览器打开指定地址。"""
    webbrowser.open(url)


def open_ui(url: str, *, prefer_app_mode: bool = True) -> str:
    """打开题库界面，优先使用 Edge / Chrome 应用模式独立窗口，不可用时回退默认浏览器。

    返回实际使用的模式：``"app"`` 表示独立应用窗口，``"browser"`` 表示系统默认浏览器。
    """
    if prefer_app_mode:
        browser = find_app_browser()
        if browser:
            kwargs: dict = {
                # 断开标准输入输出，避免浏览器子进程继承托盘重定向的 app.log 文件句柄导致锁文件。
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "close_fds": True,
            }
            if sys.platform == "win32":
                # 独立进程组启动，退出托盘时不会误杀已打开的窗口，也不会闪黑框。
                detached = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                kwargs["creationflags"] = detached | new_group
            else:
                kwargs["start_new_session"] = True
            try:
                subprocess.Popen([browser, f"--app={url}"], **kwargs)
                return "app"
            except OSError:
                pass

    open_in_browser(url)
    return "browser"


def copy_to_clipboard(text: str) -> bool:
    """将文本复制到系统剪贴板（零第三方依赖），成功返回 True。"""
    if sys.platform == "win32":
        # 带 BOM 的 UTF-16（Python "utf-16" 编码会自动写入 BOM），clip.exe 据此可靠地识别为 Unicode，
        # 不依赖它对无 BOM 文本的启发式猜测。
        cmd = ["clip"]
        kwargs: dict = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
        data = text.encode("utf-16")
    elif sys.platform == "darwin":
        cmd = ["pbcopy"]
        kwargs = {}
        data = text.encode("utf-8")
    else:
        tool = _which_first(("wl-copy", "xclip", "xsel"))
        if not tool:
            return False
        if tool.endswith("xclip"):
            cmd = [tool, "-selection", "clipboard"]
        elif tool.endswith("xsel"):
            cmd = [tool, "--clipboard", "--input"]
        else:
            cmd = [tool]
        kwargs = {}
        data = text.encode("utf-8")

    try:
        result = subprocess.run(
            cmd,
            input=data,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            **kwargs,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
