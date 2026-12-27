# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

extra_datas = [
    ('frontend/dist', 'frontend_dist'),
    ('engine', 'engine'),
    ('assets/app_icon.ico', 'assets'),
    ('assets/bgm', 'assets/bgm'),
    ('assets/host_packs', 'assets/host_packs'),
    ('data/default_master_prompt.md', 'data'),
    ('data/everyday_education_vi_master_prompt.md', 'data'),
    ('data/completed_topics.json', 'data'),
]
extra_datas += collect_data_files('faster_whisper')
extra_datas += collect_data_files('certifi')
extra_datas += collect_data_files('espeakng_loader')
extra_datas += collect_data_files('kokoro_onnx')
extra_datas += collect_data_files('language_tags') if False else []

extra_binaries = []
extra_binaries += collect_dynamic_libs('espeakng_loader')


a = Analysis(
    ['launcher.py'],
    pathex=[],
    binaries=extra_binaries,
    datas=extra_datas,
    hiddenimports=[
        'uvicorn.logging',
        'uvicorn.loops.auto',
        'uvicorn.protocols.http.auto',
        'uvicorn.protocols.websockets.auto',
        'uvicorn.lifespan.on',
        'kokoro_onnx',
        'espeakng_loader',
        'phonemizer',
        'soundfile',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['pytest', '_pytest', 'tkinter', 'matplotlib', 'scipy', 'IPython', 'notebook'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='StudioRenderVideoAI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon='assets/app_icon.ico',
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
    upx=True,
    upx_exclude=[],
    name='StudioRenderVideoAI',
)
