# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_data_files

HERE = SPECPATH  # noqa: F821 - provided by PyInstaller
PROJECT = os.path.abspath(os.path.join(HERE, '..', '..'))
datas = collect_data_files('jieba')

hiddenimports = [
    'uvicorn.logging',
    'uvicorn.loops.auto',
    'uvicorn.loops.asyncio',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.http.h11_impl',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan.on',
    'multipart',
    'python_multipart',
    'pydantic_settings',
    'alembic.ddl.sqlite',
    'alembic.ddl.postgresql',
    'app.main',
    'app.settings_store',
    'app.platform_auth',
    'app.account',
]

a = Analysis(
    [os.path.join(HERE, 'backend_entry.py')],
    pathex=[os.path.join(PROJECT, 'backend'), HERE],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'pandas', 'fastembed', 'onnxruntime', 'faster_whisper', 'torch', 'IPython'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='metis-backend',
    console=True,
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
    name='metis-backend',
)
