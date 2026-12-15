# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""Settings and cookies endpoints."""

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

# 7.====================================    SETTINGS & HELP ENDPOINTS    =====================================================


@app.route('/api/settings', methods=['GET', 'POST'])
def api_settings():
    """Read/save persistent download and optional subtitle settings."""

    if request.method == 'POST':
        data = request.get_json(silent=True) or {}

        new_dir = data.get('download_dir')

        if isinstance(new_dir, str) and new_dir.strip():
            new_dir = normalize_download_dir(new_dir)

            try:
                os.makedirs(new_dir, exist_ok=True)
                CONFIG['download_dir'] = new_dir
            except Exception as exc:
                return jsonify({
                    'success': False,
                    'error': f'Invalid directory: {exc}'
                }), 400

        if 'include_subtitles' in data:
            value = data.get('include_subtitles')
            CONFIG['include_subtitles'] = (
                value is True
                or str(value).lower() in ('1', 'true', 'yes', 'on')
            )

        if 'subtitle_language' in data:
            language = str(
                data.get('subtitle_language') or 'en'
            ).strip()

            if language in SUBTITLE_LANGUAGE_NAMES:
                CONFIG['subtitle_language'] = language

        if 'max_parallel' in data:
            CONFIG['max_parallel'] = clamp_parallel(data.get('max_parallel'), CONFIG['max_parallel'])
            DOWNLOAD_SLOTS.set_limit(CONFIG['max_parallel'])

        try:
            save_config()
        except OSError as exc:
            return jsonify({
                'success': False,
                'error': f'Could not save settings: {exc}'
            }), 500

    return jsonify({
        'success': True,
        'config': CONFIG
    })



@app.route('/api/cookies/status', methods=['GET'])
def api_cookies_status():
    """Tell the Settings page whether a cookies file is saved."""
    return jsonify({'success': True, 'has_cookies': os.path.isfile(COOKIE_PATH)})


@app.route('/api/cookies', methods=['POST', 'DELETE'])
def api_cookies():
    """Upload or remove the optional cookies.txt file."""
    if request.method == 'DELETE':
        try:
            if os.path.exists(COOKIE_PATH):
                os.remove(COOKIE_PATH)
            return jsonify({'success': True})
        except OSError as exc:
            return jsonify({'success': False, 'error': str(exc)}), 500

    uploaded = request.files.get('file')

    if not uploaded or not uploaded.filename:
        return jsonify({
            'success': False,
            'error': 'Choose a cookies.txt file first.'
        }), 400

    try:
        os.makedirs(os.path.dirname(COOKIE_PATH), exist_ok=True)
        uploaded.save(COOKIE_PATH)

        if os.path.getsize(COOKIE_PATH) == 0:
            os.remove(COOKIE_PATH)
            return jsonify({
                'success': False,
                'error': 'The uploaded cookies file is empty.'
            }), 400

        return jsonify({'success': True})

    except OSError as exc:
        return jsonify({
            'success': False,
            'error': str(exc)
        }), 500


__all__ = [_n for _n in dir() if not _n.startswith('__')]
