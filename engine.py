# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""Downloader engine: loads a newer yt-dlp wheel if one was installed, else the bundled copy."""

import os
import sys
import time
import uuid
import threading
import subprocess
import shutil
import urllib.request
import urllib.error
import json
import hashlib
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_from_directory

# A newer yt-dlp wheel in ENGINE_DIR is loaded instead of the bundled one.
ENGINE_DIR = os.path.join(
    os.environ.get('APPDATA', os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming')),
    'Beans Extractor', 'engine'
)


def _engine_wheels():
    """Wheel paths in ENGINE_DIR, newest first (by modification time)."""
    try:
        names = [n for n in os.listdir(ENGINE_DIR) if n.startswith('yt_dlp-') and n.endswith('.whl')]
    except OSError:
        return []
    paths = [os.path.join(ENGINE_DIR, n) for n in names]
    paths.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return paths


def _wheel_version(path):
    """'yt_dlp-2026.10.28-py3-none-any.whl' -> '2026.10.28'."""
    return os.path.basename(path).split('-')[1] if path else None


_wheels = _engine_wheels()
_engine_wheel = _wheels[0] if _wheels else None
for _old in _wheels[1:]:  # keep only the newest; older ones are not loaded
    try:
        os.remove(_old)
    except OSError:
        pass
ENGINE_STARTUP_WHEEL_VERSION = _wheel_version(_engine_wheel)
ENGINE_SOURCE = 'bundled'

if _engine_wheel:
    sys.path.insert(0, _engine_wheel)
try:
    import yt_dlp
    if _engine_wheel and os.path.abspath(getattr(yt_dlp, '__file__', '') or '').startswith(os.path.abspath(_engine_wheel)):
        ENGINE_SOURCE = 'updated'
except Exception:
    # Broken update: discard it and fall back to the copy bundled with the app.
    if not _engine_wheel:
        raise
    sys.path.remove(_engine_wheel)
    for _name in [m for m in sys.modules if m == 'yt_dlp' or m.startswith('yt_dlp.')]:
        del sys.modules[_name]
    try:
        os.remove(_engine_wheel)
    except OSError:
        pass
    ENGINE_STARTUP_WHEEL_VERSION = None
    import yt_dlp
ENGINE_VERSION = str(getattr(getattr(yt_dlp, 'version', None), '__version__', 'unknown'))
import gallery_dl
from flask import Flask, render_template, request, jsonify, send_from_directory
import urllib.error


__all__ = [_n for _n in dir() if not _n.startswith('__')]
