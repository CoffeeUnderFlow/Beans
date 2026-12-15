# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""Removes stale partial files from the .beans cache."""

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

# 4. =================================     BACKGROUND UTILITY: CLEANUP ENGINE    ====================================

CACHE_MAX_AGE_SECONDS = 30 * 24 * 60 * 60


def purge_stale_cache_files():
    """Delete only files inside .beans older than 30 days; preserve recent resumable parts."""
    cache_root = os.path.join(CONFIG['download_dir'], '.beans')
    if not os.path.isdir(cache_root):
        return

    cutoff = time.time() - CACHE_MAX_AGE_SECONDS
    purged = 0

    # Walk bottom-up so empty subfolders can be removed after stale files are purged.
    for current_dir, subdirs, filenames in os.walk(cache_root, topdown=False):
        for filename in filenames:
            filepath = os.path.join(current_dir, filename)
            try:
                if os.path.isfile(filepath) and os.path.getmtime(filepath) < cutoff:
                    os.remove(filepath)
                    purged += 1
                    print(f'[Cache cleanup] Removed file older than 30 days: {filepath}')
            except OSError as exc:
                print(f'[Cache cleanup] Could not remove {filepath}: {exc}')

        for dirname in subdirs:
            dirpath = os.path.join(current_dir, dirname)
            try:
                # Remove empty cache subfolders only. Never remove a folder containing a recent part.
                if os.path.isdir(dirpath) and not os.listdir(dirpath):
                    os.rmdir(dirpath)
            except OSError:
                pass

    if purged:
        print(f'[Cache cleanup] Purged {purged} stale file(s) from .beans.')


def cleanup_engine():
    """Run the cache cleanup daily; the first purge is performed synchronously at startup."""
    while True:
        time.sleep(86400)
        purge_stale_cache_files()


# On startup, purge old partials before accepting downloads, then repeat once per day.
purge_stale_cache_files()
threading.Thread(target=cleanup_engine, daemon=True).start()


__all__ = [_n for _n in dir() if not _n.startswith('__')]
