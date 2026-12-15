# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""Link lookup endpoints."""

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

@app.route('/api/inspect', methods=['POST'])
def api_inspect():
    """Automatically inspect video URLs and fall back to image galleries."""
    data = request.get_json(silent=True) or {}
    url = str(data.get('url') or '').strip()

    if not url:
        return jsonify({
            'success': False,
            'error': 'Please provide a URL.'
        }), 400

    job_id = str(data.get('request_id') or uuid.uuid4())[:64]
    job = {'cancel': threading.Event(), 'done': threading.Event(), 'process': None, 'response': None}
    INSPECT_JOBS[job_id] = job

    def run():
        try:
            with app.app_context():
                job['response'] = _inspect_url(url, job)
        except Exception as exc:  # never leave the page waiting
            print(f'[Inspect] Unexpected error: {exc}')
            with app.app_context():
                job['response'] = (jsonify({'success': False, 'error': "Couldn't read this link."}), 500)
        finally:
            job['done'].set()

    threading.Thread(target=run, daemon=True).start()

    deadline = time.time() + INSPECT_TIMEOUT
    try:
        while not job['done'].wait(0.2):
            if job['cancel'].is_set():
                _terminate_inspect_process(job)
                return jsonify({'success': False, 'cancelled': True, 'error': 'Stopped.'}), 499
            if time.time() > deadline:
                job['cancel'].set()
                _terminate_inspect_process(job)
                return jsonify({
                    'success': False,
                    'code': 'timeout',
                    'error': 'This is taking too long. Check the link or try again.'
                }), 504
        return job['response']
    finally:
        INSPECT_JOBS.pop(job_id, None)


@app.route('/api/inspect/cancel', methods=['POST'])
def api_inspect_cancel():
    """Stop waiting for a link lookup that is still running."""
    data = request.get_json(silent=True) or {}
    job = INSPECT_JOBS.get(str(data.get('request_id') or '')[:64])
    if job:
        job['cancel'].set()
        _terminate_inspect_process(job)
    return jsonify({'success': True})


@app.route('/api/active-count', methods=['GET'])
def api_active_count():
    """How many downloads are running or waiting (used to warn before a restart)."""
    with TASKS_LOCK:
        count = sum(1 for task in TASKS.values() if task.get('status') not in TERMINAL_TASK_STATUSES)
    return jsonify({'success': True, 'count': count})



__all__ = [_n for _n in dir() if not _n.startswith('__')]
