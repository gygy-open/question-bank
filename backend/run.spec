# PyInstaller spec for the QuestionBank desktop build.
#
# Build with:  uv run pyinstaller run.spec --clean
#
# Produces a windowed app that shows a system-tray (menu-bar) icon, runs
# migrations, the API, the background worker and serves the bundled Nuxt SPA:
#   - Windows: an onedir dist/question-bank/ folder (wrapped by deploy/windows/installer.iss)
#   - macOS:   a dist/QuestionBank.app bundle (onedir; see deploy/macos/package.sh)
#
# Prerequisites:
#   1. Build the frontend:  (cd ../frontend && pnpm generate)
#   2. Copy/point the output so the datas entry below can find it.

from PyInstaller.utils.hooks import collect_all, collect_submodules

import os
import re
import sys

IS_MAC = sys.platform == "darwin"

# Make ``app`` importable so we can generate the brand icon below.
sys.path.insert(0, os.path.abspath("."))

# Channel of the build: pre-release versions are the preview app (app/channel.py).
# Pass frozen=True because the spec itself doesn't run frozen.
try:
    from app.channel import is_preview

    _PREVIEW = is_preview(frozen=True)
except Exception:
    _PREVIEW = False

# Render the brand logo (frontend/public/logo.svg) to the platform icon format
# (.ico on Windows, .icns on macOS). Drawn with PIL, so no SVG renderer is required.
# Preview builds get the amber variant. deploy/windows/installer.iss reuses the .ico.
_ICON = os.path.abspath(os.path.join("build", "logo.icns" if IS_MAC else "logo.ico"))
os.makedirs(os.path.dirname(_ICON), exist_ok=True)
try:
    from app.branding import save_icns, save_ico

    if IS_MAC:
        save_icns(_ICON, preview=_PREVIEW)
    else:
        save_ico(_ICON, preview=_PREVIEW)
except Exception:
    _ICON = None  # fall back to the default PyInstaller icon

datas, binaries, hiddenimports = [], [], []

# 运行时用不到、却会被 collect_all 整包拖进来的子包（以包目录相对路径表示）。
# 实测 CI 日志：onnxruntime 的 tools/transformers/quantization 会连带分析 sympy、torch、tensorflow 等
# 重型依赖，仅这部分就让 Intel runner 多花约 30 秒；chromadb.test 则会拉进 pytest。
# 应用本身只用到 onnxruntime.InferenceSession 与 chromadb 的客户端/本地存储，从不导入这些子包。
_SKIP_SUBPACKAGES = {
    "onnxruntime": ["tools", "transformers", "quantization"],
    "chromadb": ["test"],
}


def _collect_filters(pkg):
    """返回 collect_all 的 (filter_submodules, exclude_datas) 参数，用于跳过 _SKIP_SUBPACKAGES 中的子包。

    filter_submodules 返回 False 时，PyInstaller 不会导入/递归该子包，因此能同时省掉
    collect_all 阶段的子进程导入耗时与后续 Analysis 的依赖分析耗时；exclude_datas 则避免把
    这些子包里的数据文件复制进最终产物。
    """
    skipped = [f"{pkg}.{sub}" for sub in _SKIP_SUBPACKAGES.get(pkg, [])]

    def keep(name):
        # 子包本身及其所有后代模块都跳过；其他模块保持 collect_all 的默认行为（全部收集）。
        return not any(name == s or name.startswith(s + ".") for s in skipped)

    exclude_datas = [f"{sub}/**" for sub in _SKIP_SUBPACKAGES.get(pkg, [])]
    return keep, exclude_datas


# Packages that ship data files / native libs / dynamically imported submodules
# which PyInstaller's static analysis cannot discover on its own.
for pkg in [
    "chromadb",
    "onnxruntime",
    "tokenizers",
    "pypandoc",
    "google",
    "openai",
    "passlib",
    "aiosqlite",
    "aiomysql",
    "pystray",
    "PIL",
    "latex2mathml",
    "mutagen",
    "pymupdf",
    # MCP 服务(/api/mcp):SDK 内部有按协议版本动态加载的模块,并在运行时读取包元数据
    "mcp",
    "mcp_types",
    "sse_starlette",
]:
    try:
        _keep, _exclude_datas = _collect_filters(pkg)
        d, b, h = collect_all(pkg, filter_submodules=_keep, exclude_datas=_exclude_datas)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        # Optional packages (e.g. aiomysql if a build targets SQLite-only) may
        # be absent; skip them rather than failing the whole build.
        pass

# Alembic migration scripts and the built frontend must be shipped as data
# (they are read at runtime, not imported).
datas += [
    ("alembic", "alembic"),
    ("alembic.ini", "."),
    ("../frontend/.output/public", "frontend"),
    # Vendored MathType MTEF→MathML parser loads its XSLT/fontmaps from disk.
    ("app/services/importing/mathtype/xslt", "app/services/importing/mathtype/xslt"),
    # Built-in MCP workflow skills (SKILL.md + shared references).
    ("app/mcp_server/skills", "app/mcp_server/skills"),
]

# App modules are frequently referenced dynamically (CRUD, models, endpoints).
hiddenimports += collect_submodules("app")
hiddenimports += collect_submodules("scripts")
hiddenimports += [
    "aiosqlite",
    "passlib.handlers.bcrypt",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "pystray._darwin" if IS_MAC else "pystray._win32",
]

a = Analysis(
    ["run.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # 运行时从不导入、但会经由可选导入（try/except）被静态分析扫到的重型模块，一并排除以缩短分析时间与包体：
    #   - sympy/mpmath/torch/tensorflow：onnxruntime 工具脚本的依赖（见 _SKIP_SUBPACKAGES）
    #   - pytest/_pytest：开发依赖，本地构建时位于同一虚拟环境中
    #   - sentry_sdk/fastapi_cli/fastapi_cloud_cli：fastapi[standard] 附带的 CLI 工具链，桌面版直接启动 uvicorn
    # 新增排除项前，请确认 `import app.main, app.worker, app.tray` 后它们不在 sys.modules 中。
    excludes=[
        "sympy",
        "mpmath",
        "torch",
        "tensorflow",
        "pytest",
        "_pytest",
        "sentry_sdk",
        "fastapi_cli",
        "fastapi_cloud_cli",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

# 静态启动卡片（仅 Windows；macOS 不支持 PyInstaller Splash）：
# 设 text_pos=None 彻底关闭 PyInstaller 默认的文件路径刷屏，所有标题/引导文案由 save_splash() 直接绘制在图片上。
_SPLASH = None
if not IS_MAC:
    try:
        import tkinter  # noqa: F401

        from app.branding import save_splash

        _splash_img = os.path.abspath(os.path.join("build", "splash.png"))
        save_splash(_splash_img, preview=_PREVIEW)
        _SPLASH = Splash(
            _splash_img,
            binaries=a.binaries,
            datas=a.datas,
            text_pos=None,
            minify_script=True,
            always_on_top=False,
        )
    except Exception:
        _SPLASH = None  # build without a splash rather than failing

if IS_MAC:
    from app._version import __version__

    # Bundle identity mirrors the Windows installer's stable/preview split so both can be installed.
    _APP_NAME = "QuestionBank Preview" if _PREVIEW else "QuestionBank"
    _BUNDLE_ID = "io.github.gygy-open.questionbank" + (".preview" if _PREVIEW else "")
    # CFBundleShortVersionString must be numeric (1.2.3); the full version stays in app/_version.py.
    _match = re.match(r"\d+(?:\.\d+){0,2}", __version__)
    _SHORT_VERSION = _match.group(0) if _match else "0.0.0"

    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="question-bank",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,  # UPX breaks code signatures on macOS
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,  # build for the host architecture (separate arm64 / x86_64 builds)
        # Ad-hoc signed here; deploy/macos/package.sh re-signs with a Developer ID when available.
        codesign_identity=None,
        entitlements_file=None,
    )
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="question-bank")
    app = BUNDLE(
        coll,
        name=f"{_APP_NAME}.app",
        icon=_ICON,
        bundle_identifier=_BUNDLE_ID,
        version=_SHORT_VERSION,
        info_plist={
            "CFBundleName": _APP_NAME,
            "CFBundleDisplayName": _APP_NAME,
            "CFBundleShortVersionString": _SHORT_VERSION,
            "CFBundleVersion": _SHORT_VERSION,
            "QBFullVersion": __version__,
            # onnxruntime wheels require macOS 13+.
            "LSMinimumSystemVersion": "13.0",
            "LSApplicationCategoryType": "public.app-category.education",
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "Released under the project LICENSE.",
            "CFBundleDevelopmentRegion": "zh_CN",
            "CFBundleLocalizations": ["zh_CN", "en"],
            # LAN sharing advertises an mDNS (Bonjour) service; macOS 15+ asks for Local Network access.
            "NSLocalNetworkUsageDescription": (
                "QuestionBank uses the local network to share the question bank with other devices "
                "when LAN sharing is turned on."
            ),
            "NSBonjourServices": ["_http._tcp"],
        },
    )
else:
    # Windows 与 macOS 保持一致采用 onedir 目录模式，由 Inno Setup 统一封装压缩：
    # 避免每次启动与二次双击快捷方式都要重新解压数百 MB，显著提升冷/热启动速度并减少杀软误报。
    exe = EXE(
        pyz,
        a.scripts,
        *([_SPLASH] if _SPLASH else []),
        [],
        exclude_binaries=True,
        name="question-bank",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,  # tray app: no console window
        disable_windowed_traceback=False,
        argv_emulation=False,
        icon=_ICON,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        *([_SPLASH.binaries] if _SPLASH else []),
        strip=False,
        upx=False,
        name="question-bank",
    )
