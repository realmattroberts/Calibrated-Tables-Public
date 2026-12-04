# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Calibrated Tables (one-folder build, no console).

Build with build.ps1 (it also makes the desktop shortcut), or:
    python -m PyInstaller --noconfirm --clean "Calibrated Tables.spec"
"""

from PyInstaller.utils.hooks import collect_submodules

# comtypes generates Python wrappers for Windows' UI Automation on first use; bundle the
# ones already generated in the build venv (helpers.py / uia.py).
hidden = collect_submodules("comtypes.gen")

# Qt modules the app never touches, and the network stack. QLocalServer is not used;
# a second copy asks the running one to show via RegisterWindowMessage (win32.py).
# scripts/check_dist.py fails the build if a network library is still collected.
excludes = [
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "PySide6.QtMultimedia", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebSockets",
    "PySide6.QtWebChannel", "PySide6.QtNetwork", "PySide6.QtNetworkAuth",
    "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner",
    "PySide6.QtHelp", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.Qt3DCore",
    "tkinter", "unittest", "pydoc", "email", "http", "urllib", "xmlrpc", "socket", "ssl",
    "ftplib", "smtplib", "imaplib", "poplib", "webbrowser", "asyncio",
]

a = Analysis(
    ["Calibrated Tables.pyw"],
    pathex=["."],
    binaries=[],
    datas=[
        ("assets", "assets"),   # fonts, logo mark, icons (calibrated_tables/brand.py)
        ("README.md", "."),
        ("SECURITY_REVIEW.md", "."),
        ("LICENSE", "."),
    ],
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
# Drop network libraries if a Qt binary pulled them in. The app does not call them.
_NETWORK = ("qt6network", "qt6websockets", "qt6webengine", "qt6webchannel", "qt6qml",
            "_socket", "_ssl", "libssl", "libcrypto", "winhttp", "wininet")


def _keep(entries):
    kept = []
    for entry in entries:
        name = (entry[0] if isinstance(entry, tuple) else str(entry)).lower().replace("\\", "/")
        if any(tok in name for tok in _NETWORK):
            continue
        kept.append(entry)
    return kept


a.binaries = _keep(a.binaries)
a.datas = _keep(a.datas)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Calibrated Tables",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    uac_admin=False,   # asInvoker: never asks for administrator
    icon="assets/app.ico",
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Calibrated Tables",
)
