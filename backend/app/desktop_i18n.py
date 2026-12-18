"""桌面外壳(托盘、启动对话框、窗口标题)的界面文案。

网页界面的翻译在前端(vue-i18n),这里只管 Python 进程自己弹出的文字。语言按以下顺序决定:

1. 用户在网页里切换的语言(前端调 ``PUT /system/desktop-locale``,存入 config.json);
2. 安装包选择的语言(installer.iss 写入 ``HKLM\\Software\\<AppDir>\\InstallerLanguage``);
3. 系统界面语言(Windows UI 语言 / macOS 首选语言 / LANG 等环境变量);
4. ``FALLBACK``(与前端的回退语言一致)。

与 ``app.channel`` 一样会在 ``app.core.config`` 之前被使用,模块级不得导入 config。
"""
from __future__ import annotations

import functools
import os
import sys
import threading
from typing import Callable, Dict, List, Optional

SUPPORTED = ("zh-CN", "en-US")
FALLBACK = "zh-CN"
CONFIG_KEY = "desktop_locale"
# 与 deploy/windows/installer.iss 的 MyAppDir 保持一致。
_REGISTRY_KEYS = {False: r"Software\QuestionBank", True: r"Software\QuestionBank Preview"}
_REGISTRY_VALUE = "InstallerLanguage"
_LANG_CHINESE = 0x04

MESSAGES: Dict[str, Dict[str, str]] = {
    "zh-CN": {
        "app.name": "QuestionBank",
        "app.name_preview": "QuestionBank 测试版",
        "status.starting": "● 正在启动服务…",
        "status.running_local": "● 运行中 · 仅本机访问",
        "status.running_lan": "● 局域网共享中 · {url}",
        "menu.open": "打开题库",
        "menu.update_available": "发现新版本 v{version}",
        "menu.open_in_browser": "在浏览器中打开",
        "menu.copy_url": "复制访问地址",
        "menu.open_data_dir": "打开数据目录",
        "menu.lan_share": "局域网共享",
        "menu.launch_at_login": "登录时启动",
        "menu.restart": "重启",
        "menu.quit": "退出",
        "menu.quit_app": "退出 {name}",
        "dialog.ok": "好",
        "dialog.yes": "是",
        "dialog.no": "否",
        "notify.lan_on": "局域网共享已开启\n{url}",
        "notify.lan_on_with_host": "局域网共享已开启\n{url} 或 {host_url}",
        "notify.lan_off": "局域网共享已关闭",
        "notify.url_copied": "已复制访问地址\n{url}",
        "notify.update_available": "发现新版本 v{version}，点击托盘菜单可查看更新内容并一键升级。",
        "notify.restarted": "已重启",
        "notify.login_item_approval": "请在「系统设置 → 通用 → 登录项」中允许 {name} 在登录时打开。",
        "notify.starting": "正在启动，请稍候…\n首次启动可能需要一两分钟，准备好后会自动打开。",
        "notify.still_starting": "仍在启动中，请稍候…",
        "notify.import_ready": "「{name}」识别完成，共 {count} 题，可以开始审核",
        "notify.imports_ready_many": "{count} 个导入识别完成，可以开始审核",
        "notify.import_saved": "「{name}」已入库 {count} 题",
        "notify.import_failed": "「{name}」识别失败，可在导入页面查看原因",
        "notify.imports_paused": "AI 服务暂时不可用，已暂停 {count} 个导入",
        "tray.starting": "{name}（正在启动…）",
        "error.start_failed": "服务未能启动。\n\n请把日志发给我们排查：\n{log}",
        "error.migration_failed": (
            "数据库升级失败，部分功能可能无法正常使用（例如提示“表不存在”）。\n\n"
            "原因：{error}\n\n"
            "请完全退出后重新启动重试；仍然失败请把日志发给我们排查：\n{log}"
        ),
        "error.migration_failed_rolled_back": (
            "数据库升级未完成，但已自动恢复到升级前的状态，你的题库数据没有受损。\n\n"
            "原因：{error}\n\n"
            "请完全退出后重新启动重试，或退回上一版本；仍然失败请把日志发给我们排查：\n{log}"
        ),
        "error.ports_busy": "端口 {first}~{last} 都被其他程序占用，无法启动。\n\n请关闭占用这些端口的程序后重试。",
        "info.port_fallback": "端口 {default} 已被其他程序占用，本次改用 {port}。",
        "error.login_item_failed": "无法更改「登录时启动」设置：{error}",
        "seed.ask": (
            "检测到正式版的题库数据。\n\n"
            "是否复制一份到测试版中使用？\n"
            "· 选「是」：测试版使用这份副本，正式版的数据不会被修改。\n"
            "· 选「否」：测试版以全新状态启动。"
        ),
        "seed.failed": "复制正式版数据失败：{error}\n\n测试版将以全新状态启动。",
        "seed.mysql": (
            "正式版使用的是 MySQL 数据库，无法自动复制。\n\n"
            "测试版将以全新状态启动。如需使用正式版数据，请先复制一个数据库，"
            "再在设置向导中连接它；不要连接正式版正在使用的数据库。"
        ),
    },
    "en-US": {
        "app.name": "QuestionBank",
        "app.name_preview": "QuestionBank Preview",
        "status.starting": "● Starting service…",
        "status.running_local": "● Running · Local only",
        "status.running_lan": "● LAN sharing · {url}",
        "menu.open": "Open QuestionBank",
        "menu.update_available": "Update available: v{version}",
        "menu.open_in_browser": "Open in Browser",
        "menu.copy_url": "Copy Access URL",
        "menu.open_data_dir": "Open Data Folder",
        "menu.lan_share": "LAN sharing",
        "menu.launch_at_login": "Open at Login",
        "menu.restart": "Restart",
        "menu.quit": "Quit",
        "menu.quit_app": "Quit {name}",
        "dialog.ok": "OK",
        "dialog.yes": "Yes",
        "dialog.no": "No",
        "notify.lan_on": "LAN sharing is on\n{url}",
        "notify.lan_on_with_host": "LAN sharing is on\n{url} or {host_url}",
        "notify.lan_off": "LAN sharing is off",
        "notify.url_copied": "Access URL copied\n{url}",
        "notify.update_available": "Version v{version} is available. Open the tray menu to review release notes and update.",
        "notify.restarted": "Restarted",
        "notify.login_item_approval": "Allow {name} under System Settings → General → Login Items to open it at login.",
        "notify.starting": "Starting, please wait…\nThe first launch can take a minute or two; it will open automatically when ready.",
        "notify.still_starting": "Still starting, please wait…",
        "notify.import_ready": "“{name}” is ready for review ({count} questions)",
        "notify.imports_ready_many": "{count} imports are ready for review",
        "notify.import_saved": "“{name}”: {count} questions saved",
        "notify.import_failed": "“{name}” could not be recognized; see the Import page for details",
        "notify.imports_paused": "The AI service is unavailable; {count} import(s) paused",
        "tray.starting": "{name} (starting…)",
        "error.start_failed": "The service failed to start.\n\nPlease send us the log file:\n{log}",
        "error.migration_failed": (
            "The database upgrade failed, so some features may not work (for example \"table doesn't exist\" errors).\n\n"
            "Reason: {error}\n\n"
            "Please quit completely and start again; if it still fails, send us the log file:\n{log}"
        ),
        "error.migration_failed_rolled_back": (
            "The database upgrade did not finish, but your data was automatically restored to its pre-upgrade state and is safe.\n\n"
            "Reason: {error}\n\n"
            "Please quit completely and try again, or switch back to the previous version. If it still fails, send us the log file:\n{log}"
        ),
        "error.ports_busy": (
            "Ports {first}-{last} are all in use by other programs, so QuestionBank cannot start.\n\n"
            "Close the programs using these ports and try again."
        ),
        "info.port_fallback": "Port {default} is in use by another program; using {port} this time.",
        "error.login_item_failed": "Could not change the Open at Login setting: {error}",
        "seed.ask": (
            "Data from the stable version of QuestionBank was found.\n\n"
            "Copy it into the Preview version?\n"
            "· Yes: the Preview uses a copy; the stable version's data is not modified.\n"
            "· No: the Preview starts fresh."
        ),
        "seed.failed": "Failed to copy the stable version's data: {error}\n\nThe Preview will start fresh.",
        "seed.mysql": (
            "The stable version uses a MySQL database, which cannot be copied automatically.\n\n"
            "The Preview will start fresh. To use the stable data, make a copy of the database first "
            "and connect to the copy in the setup wizard; do not connect to the database the stable version is using."
        ),
    },
}

_lock = threading.Lock()
_preferred: Optional[str] = None
_listeners: List[Callable[[], None]] = []


def normalize(tag: object) -> Optional[str]:
    """把 ``zh`` / ``zh-Hans-CN`` / ``en_GB`` 等归到受支持的语言;无法识别返回 None。"""
    if not isinstance(tag, str) or not tag.strip():
        return None
    primary = tag.strip().replace("_", "-").split("-")[0].lower()
    if primary == "zh":
        return "zh-CN"
    if primary == "en":
        return "en-US"
    return None


@functools.lru_cache(maxsize=None)
def installer_locale() -> Optional[str]:
    if os.name != "nt":
        return None
    from app.channel import PREVIEW

    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _REGISTRY_KEYS[PREVIEW]) as key:
            value, _type = winreg.QueryValueEx(key, _REGISTRY_VALUE)
    except OSError:
        return None
    return normalize(value)


@functools.lru_cache(maxsize=None)
def system_locale() -> Optional[str]:
    if os.name == "nt":
        try:
            import ctypes

            langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        except Exception:  # noqa: BLE001
            return None
        return "zh-CN" if langid & 0x3FF == _LANG_CHINESE else "en-US"
    if sys.platform == "darwin":
        # Finder/Dock 启动的 .app 没有 LANG 等环境变量,系统语言只能从偏好里读。
        try:
            from Foundation import NSLocale  # type: ignore

            for tag in NSLocale.preferredLanguages() or []:
                found = normalize(str(tag))
                if found:
                    return found
        except Exception:  # noqa: BLE001
            pass
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        found = normalize(os.environ.get(var))
        if found:
            return found
    return None


def current_locale() -> str:
    return _preferred or installer_locale() or system_locale() or FALLBACK


def set_preferred(tag: object) -> Optional[str]:
    """设置用户选择的语言并通知托盘刷新;返回归一化后的语言,不支持时返回 None 且不做改动。"""
    global _preferred
    locale = normalize(tag)
    if locale is None:
        return None
    with _lock:
        changed = locale != _preferred
        _preferred = locale
        listeners = list(_listeners)
    if changed:
        for listener in listeners:
            try:
                listener()
            except Exception:  # noqa: BLE001 - 刷新托盘失败不应影响调用方
                pass
    return locale


def load_saved_preference() -> None:
    """从 config.json 读取网页端保存的语言。只能在允许导入 config 之后调用。"""
    from app.core.config import load_runtime_config

    set_preferred(load_runtime_config().get(CONFIG_KEY))


def save_preference(tag: object) -> Optional[str]:
    locale = normalize(tag)
    if locale is None:
        return None
    from app.core.config import save_runtime_config

    save_runtime_config({CONFIG_KEY: locale})
    return set_preferred(locale)


def on_change(listener: Callable[[], None]) -> None:
    with _lock:
        _listeners.append(listener)


def tr(key: str, **params: object) -> str:
    message = MESSAGES.get(current_locale(), {}).get(key) or MESSAGES[FALLBACK].get(key, key)
    return message.format(**params) if params else message


def display_name() -> str:
    from app.channel import PREVIEW

    return tr("app.name_preview" if PREVIEW else "app.name")
