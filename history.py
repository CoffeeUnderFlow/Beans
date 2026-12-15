# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""URL and download history files."""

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
from config import *
from state import *
from errors import *


# Persistent app history lives outside the download directory. Clearing history never deletes media.
URL_HISTORY_FILE = os.path.join(APP_DATA_DIR, 'url_history.json')
DOWNLOAD_HISTORY_FILE = os.path.join(APP_DATA_DIR, 'download_history.json')
THEME_FILE = os.path.join(APP_DATA_DIR, 'theme.json')
HISTORY_LIMIT = 100
HISTORY_LOCK = threading.RLock()


def _read_json_list(path):
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            value = json.load(handle)
        return value if isinstance(value, list) else []
    except (OSError, ValueError, TypeError):
        return []


def _write_json_atomic(path, value):
    os.makedirs(APP_DATA_DIR, exist_ok=True)
    temporary = path + '.tmp'
    with open(temporary, 'w', encoding='utf-8') as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, path)


def _url_key(url):
    from urllib.parse import urlsplit, urlunsplit
    raw = str(url or '').strip()
    if not raw:
        return ''
    if '://' not in raw:
        raw = 'https://' + raw
    try:
        parsed = urlsplit(raw)
        # Ignore fragments; keep query parameters because they can identify the media.
        return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip('/') or '/', parsed.query, ''))
    except ValueError:
        return raw




def update_url_history(url, title='Unknown title', duration=0, thumbnail=''):
    key = _url_key(url)
    if not key:
        return
    now = time.time()
    with HISTORY_LOCK:
        records = _read_json_list(URL_HISTORY_FILE)
        old = next((item for item in records if _url_key(item.get('url')) == key), {})
        record = {
            'url': str(url), 'key': key,
            'title': str(title or old.get('title') or 'Unknown title'),
            'duration': duration or old.get('duration') or 0,
            'thumbnail': str(thumbnail or old.get('thumbnail') or ''),
            'timestamp': now,
        }
        records = [record] + [item for item in records if _url_key(item.get('url')) != key]
        _write_json_atomic(URL_HISTORY_FILE, records[:HISTORY_LIMIT])


# overall_progress_refinement_v1: persist a single monotonic overall progress value.
def upsert_download_history(task):
    if not isinstance(task, dict) or not task.get('task_id'):
        return
    now = time.time()
    record = {
        'task_id': str(task.get('task_id')),
        'url': str(task.get('url') or ''),
        'title': str(task.get('title') or task.get('url') or 'Media download'),
        'mode': str(task.get('mode') or 'video'),
        'height': task.get('height'),
        'format_id': task.get('format_id'),
        'image_url': task.get('image_url'),
        'cache_key': task.get('cache_key'),
        'playlist': task.get('playlist'),
        'status': str(task.get('status') or 'starting'),
        'percent': str(task.get('percent') or '0%'),
        'overall_percent': str(task.get('overall_percent') or task.get('percent') or '0%'),
        'subtitles_embedded': bool(task.get('subtitles_embedded')),
        'filename': task.get('filename'),
        'error': strip_ansi(task.get('error')),
        'subtitle_notice': task.get('subtitle_notice'),
        'timestamp': task.get('timestamp') or now,
        'updated_at': now,
    }
    with HISTORY_LOCK:
        records = _read_json_list(DOWNLOAD_HISTORY_FILE)
        records = [item for item in records if item.get('task_id') != record['task_id']]
        stale = {'failed', 'error', 'cancelled', 'interrupted'}
        if record.get('cache_key') and record['status'] not in stale:
            records = [
                item for item in records
                if not (item.get('cache_key') == record['cache_key']
                        and str(item.get('status', '')).lower() in stale)
            ]
        records.insert(0, record)
        _write_json_atomic(DOWNLOAD_HISTORY_FILE, records[:HISTORY_LIMIT])


# A previous process cannot still be downloading after a restart. Keep its record, but mark it interrupted.
try:
    _startup_downloads = _read_json_list(DOWNLOAD_HISTORY_FILE)
    _startup_changed = False
    for _record in _startup_downloads:
        if str(_record.get('status', '')).lower() not in TERMINAL_TASK_STATUSES:
            _record['status'] = 'interrupted'
            _record['error'] = 'The app closed before this download finished. Start it again to resume from retained partial files.'
            _record['updated_at'] = time.time()
            _startup_changed = True
    if _startup_changed:
        _write_json_atomic(DOWNLOAD_HISTORY_FILE, _startup_downloads[:HISTORY_LIMIT])
except Exception as _history_error:
    print(f'[History] Could not reconcile previous tasks: {_history_error}')



__all__ = [_n for _n in dir() if not _n.startswith('__')]
