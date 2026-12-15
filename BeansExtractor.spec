# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_submodules, collect_all

# gallery-dl loads its site extractors dynamically, so PyInstaller cannot see them on its own.
gallery_dl_modules = collect_submodules('gallery_dl')

# curl_cffi lets yt-dlp impersonate a real browser (needed for TikTok's anti-bot page).
# It ships native libraries, so everything it needs has to be collected explicitly.
cffi_datas, cffi_binaries, cffi_hidden = collect_all('curl_cffi')

# ffmpeg.exe is required; ffprobe.exe is added too when it sits next to this file.
extra_data = [('ffmpeg.exe', '.')]
if os.path.exists('ffprobe.exe'):
    extra_data.append(('ffprobe.exe', '.'))

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=cffi_binaries,
    datas=[('templates', 'templates'), ('static', 'static')] + extra_data + cffi_datas,
    hiddenimports=gallery_dl_modules + cffi_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='BeansExtractor',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='BeansExtractor',
)
