# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""ffmpeg lookup and base yt-dlp options."""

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
from core import *

# 5.  ==============================        BASE OPTS CONFIGURATION FOR YTDLP       ===================================

def find_program(name):
    """Find ffmpeg/ffprobe in PATH or alongside the application."""
    executable_names = [name]
    if os.name == 'nt' and not name.lower().endswith('.exe'):
        executable_names.insert(0, name + '.exe')

    # The copy shipped with the app comes first, so the version we tested (and listed in
    # THIRD_PARTY_NOTICES.md) is the one that runs. PATH is only a fallback.
    search_dirs = [BASE_DIR, os.path.dirname(sys.executable)]
    internal = os.path.join(os.path.dirname(sys.executable), '_internal')
    if os.path.isdir(internal):
        search_dirs.append(internal)
    for directory in search_dirs:
        for candidate_name in executable_names:
            path = os.path.join(directory, candidate_name)
            if os.path.isfile(path):
                return os.path.abspath(path)

    for candidate_name in executable_names:
        path = shutil.which(candidate_name)
        if path and os.path.isfile(path):
            return os.path.abspath(path)
    return None

def get_base_opts():
    """Return clean, unauthenticated options. No browser extraction."""
    opts = {
        'noplaylist': True,
        'socket_timeout': 15,
        # Match yt-dlp CLI's resumable .part behavior.
        'continuedl': True,
        'nopart': False,
    }
    ffmpeg_path = find_program('ffmpeg')
    if ffmpeg_path:
        opts['ffmpeg_location'] = ffmpeg_path
    # Optional manual fallback if cookies.txt exists
    if os.path.exists(COOKIE_PATH) and os.path.getsize(COOKIE_PATH) > 0:
        opts['cookiefile'] = COOKIE_PATH
    return opts
    


__all__ = [_n for _n in dir() if not _n.startswith('__')]
