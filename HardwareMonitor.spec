# -*- mode: python ; coding: utf-8 -*-
"""Empacotamento do Hardware Monitor Overlay (executavel unico, sem console)."""

import os

ONEDIR = os.environ.get("HM_ONEDIR") == "1"

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[("assets/hm.ico", "assets")],
    hiddenimports=["pythoncom", "pywintypes", "win32com", "win32com.client"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "tkinter", "unittest", "pydoc_data", "PIL", "numpy", "pytest",
        "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick",
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtOpenGL",
        "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtPdf", "PySide6.QtCharts",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

if ONEDIR:
    exe = EXE(
        pyz, a.scripts, [],
        exclude_binaries=True,
        name="HardwareMonitor",
        debug=False,
        strip=False,
        upx=False,
        console=False,
        icon="assets/hm.ico",
    )
    coll = COLLECT(
        exe, a.binaries, a.datas,
        strip=False, upx=False, name="HardwareMonitor",
    )
else:
    exe = EXE(
        pyz, a.scripts, a.binaries, a.datas, [],
        name="HardwareMonitor",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        runtime_tmpdir=None,
        console=False,
        icon="assets/hm.ico",
    )
