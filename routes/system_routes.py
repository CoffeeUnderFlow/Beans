# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""Progress, file serving, folder picker, theme, clipboard and the main page."""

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
import webview

# 10.     ==============================           PROGRESS POLLING ENDPOINT       =======================================

@app.route('/api/progress/<task_id>')
def api_progress(task_id):
    """Return current status and percentage of a running task to the frontend."""
    with TASKS_LOCK:
        task = TASKS.get(task_id)
        snapshot = dict(task) if task else None
    return jsonify(snapshot) if snapshot else (jsonify({'error': 'Task not found'}), 404)


# 11. ==============================         FILE SERVING           ==========================================

@app.route('/api/serve/<task_id>')
def api_serve(task_id):
    """Serve completed download file to the client as an attachment."""
    with TASKS_LOCK:
        task = dict(TASKS.get(task_id) or {})

    if not task or task.get('status') != 'completed':
        return "File not found or expired", 404

    download_dir = CONFIG['download_dir']
    filename = task.get('filename')

    if not filename:
        return "File not found or expired", 404

    filepath = os.path.join(download_dir, filename)

    if not os.path.isfile(filepath):
        return "File not found or expired", 404

    return send_from_directory(
        download_dir,
        filename,
        as_attachment=True
    )


# 11.1. NATIVE FOLDER SELECTOR ENDPOINT

@app.route('/api/select-folder', methods=['POST'])
def api_select_folder():
    """Open the native folder picker and return the exact selected path."""
    try:
        if not webview.windows:
            return jsonify({
                'success': False,
                'error': 'The folder selector is unavailable.'
            }), 500

        directory = webview.windows[0].create_file_dialog(
            webview.FOLDER_DIALOG
        )

        if not directory:
            return jsonify({'success': False, 'cancelled': True})

        selected_path = (
            directory[0]
            if isinstance(directory, (tuple, list))
            else directory
        )

        selected_path = os.path.abspath(os.path.normpath(selected_path))

        return jsonify({
            'success': True,
            'path': normalize_download_dir(selected_path)
        })

    except Exception as e:
        print(f'Folder dialog error: {e}')
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500




@app.route('/api/ping', methods=['GET'])
def api_ping():
    return jsonify({'success': True, 'online': is_online()})


@app.route('/api/clipboard', methods=['GET'])
def api_clipboard():
    from urllib.parse import urlsplit
    origin = request.headers.get('Origin')
    if origin and urlsplit(origin).netloc not in ALLOWED_HOSTS:
        return jsonify({'success': False, 'error': 'Cross-origin requests are not allowed.'}), 403
    try:
        text = read_clipboard_text() or ''
    except Exception as exc:
        return jsonify({'success': False, 'error': str(exc)}), 500
    return jsonify({'success': True, 'text': text[:4096]})


@app.route('/api/theme', methods=['GET', 'POST'])
def api_theme():
    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        theme = str(data.get('theme') or '').lower()
        if theme not in ('dark', 'light'):
            return jsonify({'success': False, 'error': 'Theme must be dark or light.'}), 400
        try:
            _write_json_atomic(THEME_FILE, {'theme': theme})
        except OSError as exc:
            return jsonify({'success': False, 'error': str(exc)}), 500
        return jsonify({'success': True, 'theme': theme})
    try:
        with open(THEME_FILE, 'r', encoding='utf-8') as handle:
            theme = json.load(handle).get('theme', 'dark')
    except (OSError, ValueError, TypeError):
        theme = 'dark'
    return jsonify({'success': True, 'theme': theme if theme in ('dark', 'light') else 'dark'})


@app.route('/api/reveal/<task_id>', methods=['POST'])
def api_reveal_download(task_id):
    with HISTORY_LOCK:
        records = _read_json_list(DOWNLOAD_HISTORY_FILE)
    record = next((item for item in records if item.get('task_id') == task_id), None)
    with TASKS_LOCK:
        live = TASKS.get(task_id)
        live_name = live.get('filename') if live and live.get('status') == 'completed' else None
    filename = live_name or (record or {}).get('filename')
    if not filename:
        return jsonify({'success': False, 'error': 'No completed filename is recorded for this task.'}), 404
    download_dir = os.path.abspath(CONFIG['download_dir'])
    filepath = os.path.abspath(os.path.join(download_dir, filename))
    try:
        inside_download_dir = os.path.commonpath([download_dir, filepath]) == download_dir
    except ValueError:
        inside_download_dir = False
    if not inside_download_dir or not os.path.isfile(filepath):
        return jsonify({'success': False, 'error': 'The completed file could not be found in the download folder.'}), 404
    try:
        if os.name == 'nt':
            subprocess.Popen(['explorer.exe', '/select,', filepath])
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', '-R', filepath])
        else:
            subprocess.Popen(['xdg-open', download_dir])
        return jsonify({'success': True})
    except OSError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 500


# 10b.    ==============================           LICENSE FILES (About -> Licenses)       ===========================

def _install_dir():
    """Folder that holds the exe and the license files (not the _internal bundle)."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _license_files():
    """Whitelist of openable files: LICENSE, THIRD_PARTY_NOTICES.md and everything in licenses/."""
    root = _install_dir()
    found = []
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.md'):
        if os.path.isfile(os.path.join(root, name)):
            found.append((name, 'License' if name == 'LICENSE' else 'Third-party notices'))
    folder = os.path.join(root, 'licenses')
    if os.path.isdir(folder):
        for entry in sorted(os.listdir(folder)):
            if os.path.isfile(os.path.join(folder, entry)):
                found.append(('licenses/' + entry, os.path.splitext(entry)[0].replace('_', ' ')))
    return root, found


@app.route('/api/license-files')
def api_license_files():
    _, found = _license_files()
    return jsonify({'success': True, 'files': [{'name': n, 'label': l} for n, l in found]})


@app.route('/api/license-files/open', methods=['POST'])
def api_open_license_file():
    name = (request.get_json(silent=True) or {}).get('name')
    root, found = _license_files()
    if name not in [n for n, _ in found]:
        return jsonify({'success': False, 'error': 'That file is not available.'}), 404
    path = os.path.join(root, *name.split('/'))
    try:
        if os.name == 'nt':
            if os.path.splitext(path)[1].lower() in ('', '.txt', '.md'):
                subprocess.Popen(['notepad.exe', path])
            else:
                os.startfile(path)
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', path])
        else:
            subprocess.Popen(['xdg-open', path])
        return jsonify({'success': True})
    except OSError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 500


@app.route('/')
def index():
    """Render the main application UI interface."""
    try:
        with open(THEME_FILE, 'r', encoding='utf-8') as handle:
            theme = json.load(handle).get('theme', 'dark')
    except (OSError, ValueError, TypeError, AttributeError):
        theme = 'dark'
    return render_template('index.html', app_version=APP_VERSION,
                           theme=theme if theme in ('dark', 'light') else 'dark')


__all__ = [_n for _n in dir() if not _n.startswith('__')]
