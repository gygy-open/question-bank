"""发布通道:带预发布后缀(如 1.5.0-alpha.1)的打包桌面版是"测试版",与正式版完全隔离。

隔离项:数据目录、单实例锁、默认端口、托盘名称(见 app.desktop_i18n.display_name)、局域网主机名。安装包侧的隔离见
deploy/windows/installer.iss 的 Preview 开关。

本模块在 app.core.config 之前被使用(config 导入时就会在数据目录写 config.json),
所以不能导入 config,也不能导入任何会间接导入它的模块。
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Literal, Optional

from app._version import __version__

STABLE_DIR_NAME = "QuestionBank"
PREVIEW_DIR_NAME = "QuestionBank-Preview"
_DECLINED_MARKER = ".seed-declined"
# 不复制:数据库另走 SQLite 在线备份;config.json 最后改写后再写(中途失败也不会指向正式版库);日志与临时文件无需带过去。
_SKIP = {
    "app.db", "app.db-wal", "app.db-shm", "app.db-journal", "config.json", "logs", "tmp", _DECLINED_MARKER,
}


def is_preview(version: str = __version__, frozen: Optional[bool] = None) -> bool:
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    return frozen and "-" in version


PREVIEW = is_preview()
DEFAULT_PORT = 8001 if PREVIEW else 8000
# 必须用 Local\:Global\ 命名空间需要 SeCreateGlobalPrivilege,普通(未提权)启动的桌面程序没有这项
# 权限,CreateMutexW 会直接失败,单实例判断形同虚设。跨用户会话的实例由端口探测兜底(app.tray)。
INSTANCE_MUTEX = "Local\\QuestionBankTrayPreview" if PREVIEW else "Local\\QuestionBankTray"
MDNS_HOST = "questionbank-preview" if PREVIEW else "questionbank"
# 与 deploy/windows/installer.iss 的 MyFwRule / MyLegacyFwRule 保持一致。
FIREWALL_RULE = "QuestionBank Preview" if PREVIEW else "QuestionBank"
LEGACY_FIREWALL_RULE = f"QuestionBank ({DEFAULT_PORT})"  # 旧版按端口放行时的规则名

MB_YESNO = 0x4
MB_ICONERROR = 0x10
MB_ICONQUESTION = 0x20
MB_ICONINFO = 0x40
IDOK = 1
IDYES = 6


def has_splash() -> bool:
    """当前进程是否由带 PyInstaller Splash 的 bootloader 启动。"""
    return "_PYI_SPLASH_IPC" in os.environ


def close_splash() -> None:
    """关闭 PyInstaller 启动画面;未打包或构建时没启用 Splash(如 macOS)时什么都不做。"""
    if not has_splash():
        return  # 没有启动画面时 import pyi_splash 会往日志里打一段 traceback
    try:
        import pyi_splash  # type: ignore

        pyi_splash.close()
    except Exception:  # noqa: BLE001
        pass


def message_box(text: str, flags: int = MB_ICONINFO) -> int:
    """原生对话框(Windows: MessageBoxW;macOS: osascript)。其他平台返回 0。"""
    if sys.platform == "darwin":
        return _mac_alert(text, flags)
    if os.name != "nt":
        return 0
    close_splash()  # 启动画面会盖住对话框
    import ctypes

    from app.desktop_i18n import display_name

    mb_setforeground = 0x10000
    return ctypes.windll.user32.MessageBoxW(None, text, display_name(), flags | mb_setforeground)


def _mac_alert_script(flags: int) -> str:
    """AppleScript 模板;所有文字走 argv 传入,不拼进脚本,避免引号转义问题。"""
    style = "critical" if flags & MB_ICONERROR == MB_ICONERROR else "informational"
    if flags & MB_YESNO:
        buttons = "buttons {item 4 of argv, item 3 of argv} default button 2"
    else:
        buttons = "buttons {item 3 of argv} default button 1"
    return (
        "on run argv\n"
        "activate\n"
        f"set r to display alert (item 1 of argv) message (item 2 of argv) as {style} {buttons}\n"
        "return button returned of r\n"
        "end run"
    )


def _mac_alert(text: str, flags: int) -> int:
    import subprocess

    from app.desktop_i18n import display_name, tr

    yes_no = bool(flags & MB_YESNO)
    first = tr("dialog.yes") if yes_no else tr("dialog.ok")
    args = ["osascript", "-e", _mac_alert_script(flags), display_name(), text, first, tr("dialog.no")]
    try:
        result = subprocess.run(args, capture_output=True, text=True)
    except OSError:
        return 0
    if result.returncode != 0:
        return 0
    if yes_no:
        return IDYES if result.stdout.strip() == first else 0
    return IDOK


def desktop_data_root() -> Path:
    if sys.platform == "win32":
        return Path(os.getenv("APPDATA", str(Path.home())))
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path(os.getenv("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))


def desktop_data_dir(preview: bool = PREVIEW) -> Path:
    return desktop_data_root() / (PREVIEW_DIR_NAME if preview else STABLE_DIR_NAME)


SeedState = Literal["not_needed", "available", "mysql"]


def seed_state(stable: Path, preview: Path) -> SeedState:
    """测试版首次启动时,能否从正式版复制一份数据。"""
    if (preview / "config.json").exists() or (preview / _DECLINED_MARKER).exists():
        return "not_needed"
    config = _read_json(stable / "config.json")
    if not config.get("db_url"):
        return "not_needed"
    return "available" if config.get("db_type", "sqlite") == "sqlite" else "mysql"


def decline_seed(preview: Path) -> None:
    preview.mkdir(parents=True, exist_ok=True)
    (preview / _DECLINED_MARKER).write_text("", encoding="utf-8")


def seed_from_stable(stable: Path, preview: Path) -> None:
    """把正式版数据复制到测试版目录;正式版只读不改,运行中复制也一致。"""
    config = _read_json(stable / "config.json")
    source_db = _sqlite_path(config.get("db_url", "")) or stable / "app.db"
    preview.mkdir(parents=True, exist_ok=True)
    shutil.copytree(stable, preview, ignore=lambda _d, names: [n for n in names if n in _SKIP], dirs_exist_ok=True)

    target_db = preview / "app.db"
    if source_db.exists():
        src = sqlite3.connect(f"file:{source_db.as_posix()}?mode=ro", uri=True)
        try:
            dst = sqlite3.connect(target_db)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()

    # 复制来的路径仍指向正式版数据库,必须改写,否则测试版会把正式版数据升级掉。
    config["db_url"] = f"sqlite+aiosqlite:///{target_db.as_posix()}"
    config["lan_share"] = False
    (preview / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _sqlite_path(db_url: str) -> Optional[Path]:
    prefix = "sqlite+aiosqlite:///"
    return Path(db_url[len(prefix):]) if db_url.startswith(prefix) else None
