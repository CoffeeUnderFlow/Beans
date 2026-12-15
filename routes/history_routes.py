# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""History endpoints."""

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
import state
from ytdlp_opts import *
from subtitles import *
from extractors import *
from downloader import *

# 12.      ==============================           FLASK & PYWEBVIEW APPLICATION ENTRY POINT      =====================================

@app.route('/api/history/urls', methods=['GET', 'DELETE'])
def api_url_history():
    if request.method == 'DELETE':
        data = request.get_json(silent=True) or {}
        target = _url_key(data.get('url')) if data.get('url') else ''
        with HISTORY_LOCK:
            kept = [item for item in _read_json_list(URL_HISTORY_FILE)
                    if _url_key(item.get('url')) != target] if target else []
            _write_json_atomic(URL_HISTORY_FILE, kept)
        return jsonify({'success': True})
    with HISTORY_LOCK:
        return jsonify({'success': True, 'items': _read_json_list(URL_HISTORY_FILE)})


@app.route('/api/history/downloads', methods=['GET', 'DELETE'])
def api_download_history():
    if request.method == 'DELETE':
        with HISTORY_LOCK:
            _write_json_atomic(DOWNLOAD_HISTORY_FILE, [])
        return jsonify({'success': True})
    with HISTORY_LOCK:
        items = _read_json_list(DOWNLOAD_HISTORY_FILE)
    # Refresh active task snapshots, without exposing cookie data or filesystem internals.
    with TASKS_LOCK:
        active = {task_id: dict(task) for task_id, task in TASKS.items()}
    if active:
        for item in items:
            snapshot = active.get(item.get('task_id'))
            if snapshot:
                item.update({key: snapshot.get(key) for key in ('status', 'percent', 'overall_percent', 'title', 'filename', 'error', 'subtitle_notice', 'subtitles_embedded')})
    for item in items:
        item['error'] = strip_ansi(item.get('error'))
        if item.get('error') and str(item.get('status', '')).lower() in ('failed', 'error'):
            reason = classify_error(item['error'])
            item['error_code'] = reason['code']
            item['error_short'] = reason['message']
    items.sort(key=lambda item: item.get('updated_at', item.get('timestamp', 0)), reverse=True)
    return jsonify({'success': True, 'items': items[:HISTORY_LIMIT]})


@app.route('/api/history/downloads/<task_id>', methods=['DELETE'])
def api_delete_download_record(task_id):
    """Remove one finished download from history (never deletes the media file)."""
    with TASKS_LOCK:
        task = TASKS.get(task_id)
        if task and str(task.get('status', '')).lower() not in TERMINAL_TASK_STATUSES:
            return jsonify({'success': False, 'error': 'Cancel this download before removing it.'}), 409
        TASKS.pop(task_id, None)
    with HISTORY_LOCK:
        records = _read_json_list(DOWNLOAD_HISTORY_FILE)
        _write_json_atomic(DOWNLOAD_HISTORY_FILE, [item for item in records if item.get('task_id') != task_id])
    return jsonify({'success': True})



__all__ = [_n for _n in dir() if not _n.startswith('__')]
