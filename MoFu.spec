# -*- mode: python ; coding: utf-8 -*-
# Build:  .venv\Scripts\python.exe -m PyInstaller MoFu.spec --noconfirm
# then:   .venv\Scripts\python.exe installer\bundle_models.py   (copies only the models the app reads)
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

datas = [("src/mofu/web", "mofu/web")]
binaries = []
hiddenimports = collect_submodules("mofu")
for package in ("webview", "onnxruntime", "tokenizers"):
    d, b, h = collect_all(package)
    datas += d; binaries += b; hiddenimports += h

a = Analysis(
    ["src/mofu/__main__.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    runtime_hooks=["installer/rthook_onnxruntime.py"],
    excludes=["torch", "ultralytics", "matplotlib", "customtkinter", "google", "tkinterdnd2", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="MoFu",
    icon="src/mofu/web/mofu.ico",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="MoFu", upx=False)

# beside MoFu.exe, or the app does not open after a downloaded zip is extracted by Windows
import shutil
shutil.copy("installer/MoFu.exe.config", coll.name)
