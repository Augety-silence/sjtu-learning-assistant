# -*- mode: python ; coding: utf-8 -*-
import os
import subprocess
import sys
from pathlib import Path

# Fail closed before importing application code or running PyInstaller analysis.
ROOT = Path(SPECPATH).parent
CAMPUS_NATIVE = ROOT / "build" / "native" / "campus_web_callbacks.dylib"
subprocess.run((sys.executable, str(ROOT / "scripts" / "build_campus_web.py"), "--output", str(CAMPUS_NATIVE)), check=True)
FFMPEG_STAGE = Path(os.environ.get("SJTU_FFMPEG_STAGE", str(ROOT / "dist" / "ffmpeg"))).resolve()
subprocess.run(
    (sys.executable, str(ROOT / "scripts" / "verify_ffmpeg.py"), "--stage", str(FFMPEG_STAGE)),
    check=True,
)

from PyInstaller.building.osx import BUNDLE
from PyInstaller.utils import osx as pyinstaller_osx
from PyInstaller.utils.hooks import collect_data_files, copy_metadata

from sjtu_learning_assistant import __version__

APP_NAME = "SJTU Learning Assistant"


class PostSignedBundle(BUNDLE):
    """Let the build script clean bundle-local xattrs before ad-hoc signing."""

    def assemble(self):
        original_sign_binary = pyinstaller_osx.sign_binary
        bundle_path = Path(self.name).resolve()

        def defer_bundle_signing(filename, identity=None, entitlements_file=None, deep=False):
            if Path(filename).resolve() == bundle_path:
                return None
            return original_sign_binary(filename, identity, entitlements_file, deep)

        pyinstaller_osx.sign_binary = defer_bundle_signing
        try:
            return super().assemble()
        finally:
            pyinstaller_osx.sign_binary = original_sign_binary


datas = [
    (str(ROOT / "sjtu_learning_assistant" / "campus_web_dom.js"), "sjtu_learning_assistant"),
    (str(ROOT / "sjtu_learning_assistant" / "campus_questionnaire_transport.js"), "sjtu_learning_assistant"),
    (str(ROOT / "sjtu_learning_assistant" / "shuiyuan_transport.js"), "sjtu_learning_assistant"),
    (str(ROOT / "sjtu_learning_assistant" / "campus_facilities_transport.js"), "sjtu_learning_assistant"),
    (str(ROOT / "sjtu_learning_assistant" / "campus_facilities_booking_transport.js"), "sjtu_learning_assistant"),
    (str(ROOT / "sjtu_learning_assistant" / "campus_library_transport.js"), "sjtu_learning_assistant"),
    (str(ROOT / "sjtu_learning_assistant" / "sjtu_transcription_transport.js"), "sjtu_learning_assistant"),
    (str(FFMPEG_STAGE / "licenses"), "ffmpeg/licenses"),
    (str(FFMPEG_STAGE / "source"), "ffmpeg/source"),
    (str(FFMPEG_STAGE / "build-manifest.json"), "ffmpeg"),
    (str(ROOT / "dashboard-web" / "dist"), "dashboard-web/dist"),
    (str(ROOT / "resources" / "seed_glossary"), "resources/seed_glossary"),
    (str(ROOT / "resources" / "samples"), "resources/samples"),
    (str(ROOT / "LICENSE"), "licenses"),
    (str(ROOT / "THIRD_PARTY_NOTICES.md"), "licenses"),
    (str(ROOT / "AGENT.md"), "."),
    (str(ROOT / "agent_presets"), "agent_presets"),
    (str(ROOT / "migrations"), "migrations"),
    *collect_data_files("pypdfium2"),
    *copy_metadata("pypdfium2"),
]

datas += copy_metadata("imageio-ffmpeg", recursive=True)
datas += copy_metadata("pypdf", recursive=True)
datas += copy_metadata("Pillow", recursive=True)
datas += copy_metadata("mcp")
datas += copy_metadata("PyYAML")
datas += copy_metadata("cryptography")
for package in ("docx", "pptx"):
    datas += collect_data_files(package)
for distribution in ("python-docx", "python-pptx", "lxml", "XlsxWriter", "openpyxl", "et-xmlfile"):
    datas += copy_metadata(distribution)
datas.append((str(ROOT / "licenses" / "FFmpeg.txt"), "licenses"))
for notice in ("PDFjs.txt", "DOCX-Preview.txt", "JSZip.txt", "PPTX-Preview.txt"):
    datas.append((str(ROOT / "licenses" / notice), "licenses"))
for notice in ("Python-DOCX.txt", "Python-PPTX.txt", "LXML.txt", "XlsxWriter.txt", "Openpyxl.txt"):
    datas.append((str(ROOT / "licenses" / notice), "licenses"))

hiddenimports = [
    "AVFoundation",
    "EventKit",
    "logging.config",
    "keyring.backends.chainer",
    "keyring.backends.fail",
    "keyring.backends.macOS",
    "keyring.backends.macOS.api",
    "Security",
    "imageio_ffmpeg",
    "PIL",
    "PIL.Image",
    "pypdf",
    "pypdfium2",
    "sqlalchemy.dialects.postgresql",
    "sqlalchemy.dialects.sqlite",
    "sqlalchemy.dialects.sqlite.pysqlite",
    "sqlalchemy.ext.baked",
    "sqlalchemy.sql.default_comparator",
    "unittest.mock",
    "webview.platforms.cocoa",
]

excludes = [
    "asyncpg",
    "fastapi",
    "psycopg",
    "psycopg2",
    "psycopg_binary",
    "psycopg_c",
    "uvicorn",
    "sqlalchemy.testing",
    "keyring.testing",
    "keyring.backends.KWallet",
    "keyring.backends.SecretService",
    "keyring.backends.Windows",
    "keyring.backends.kwallet",
    "keyring.backends.libsecret",
    "webview.platforms.android",
    "webview.platforms.cef",
    "webview.platforms.edgechromium",
    "webview.platforms.gtk",
    "webview.platforms.mshtml",
    "webview.platforms.qt",
    "webview.platforms.winforms",
]

analysis = Analysis(
    [str(ROOT / "desktop_app.py")],
    pathex=[str(ROOT)],
    binaries=[(str(FFMPEG_STAGE / "bin" / "ffmpeg"), "ffmpeg/bin"), (str(CAMPUS_NATIVE), "native")],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[str(ROOT / "packaging" / "common-hooks"), str(ROOT / "packaging" / "hooks")],
    hooksconfig={},
    runtime_hooks=[str(ROOT / "packaging" / "runtime_hooks" / "ffmpeg.py"), str(ROOT / "packaging" / "runtime_hooks" / "version_bridge.py")],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
collection = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name=APP_NAME,
)
app = PostSignedBundle(
    collection,
    name=f"{APP_NAME}.app",
    icon=str(ROOT / "packaging" / "app.icns"),
    bundle_identifier="io.github.sjtu-learning-assistant",
    version=__version__,
    info_plist={
        "CFBundleDisplayName": APP_NAME,
        "CFBundleURLTypes": [{"CFBundleURLName": "SJTU Market", "CFBundleURLSchemes": ["sjtu-assistant"]}],
        "CFBundleName": APP_NAME,
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": __version__,
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": "点击语音输入时录制短音频，停止后使用您配置的语音接口转换为草稿文字。",
        "NSCalendarsFullAccessUsageDescription": "学习助手需要读取和修改您授权的日历，让日程与 AI 助手双向同步并设置提醒。",
        "NSCalendarsUsageDescription": "学习助手需要访问日历以同步个人日程与提醒。",
        "NSHumanReadableCopyright": "Copyright 2026 周济睿",
    },
)
