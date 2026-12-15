# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""Version, paths and persistent settings."""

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
from engine import *


# Single source of truth for the version shown in Settings > About.
# Keep installer.iss (AppVersion) in step with this when you release.
APP_VERSION = '1.0.2'
GITHUB_REPO = 'CoffeeUnderFlow/Beans'
UPDATE_API_URL = f'https://api.github.com/repos/{GITHUB_REPO}/releases/latest'

# 1. ==============================    PATH RESOLUTION & DIRECTORY SETUP   ==========================================

def get_base_path():
    """Determine base path whether running as script or PyInstaller bundle."""
    return sys._MEIPASS if getattr(sys, 'frozen', False) else os.path.dirname(os.path.abspath(__file__))

BASE_DIR = get_base_path()
USER_HOME = os.path.expanduser('~')
COOKIE_PATH = os.path.join(
    os.environ.get(
        'APPDATA',
        os.path.join(USER_HOME, 'AppData', 'Roaming')
    ),
    'Beans Extractor',
    'cookies.txt'
)


# Persistent settings are stored outside the application folder, so they survive restarts
# and also work when the app is bundled with PyInstaller.
APP_DATA_DIR = os.path.join(
    os.environ.get('APPDATA', os.path.join(USER_HOME, 'AppData', 'Roaming')),
    'Beans Extractor'
)
SETTINGS_FILE = os.path.join(APP_DATA_DIR, 'settings.json')

def normalize_download_dir(path):
    """Ensure downloads are stored inside a Beans Extractor subfolder."""
    path = os.path.abspath(
        os.path.normpath(
            os.path.expanduser(str(path).strip())
        )
    )

    if os.path.basename(path).casefold() != 'beans extractor':
        path = os.path.join(path, 'Beans Extractor')

    return path

DEFAULT_CONFIG = {
    'download_dir': os.path.join(USER_HOME, 'Downloads', 'Beans Extractor'),
    'include_subtitles': False,
    'subtitle_language': 'en',
    'max_parallel': 2,
}


MAX_PARALLEL_LIMIT = 4


def clamp_parallel(value, default=2):
    try:
        return max(1, min(MAX_PARALLEL_LIMIT, int(value)))
    except (TypeError, ValueError):
        return default


def load_config():
    config = DEFAULT_CONFIG.copy()

    try:
        with open(SETTINGS_FILE, 'r', encoding='utf-8') as settings_file:
            saved = json.load(settings_file)

        if isinstance(saved, dict):
            config.update({
                key: saved[key]
                for key in DEFAULT_CONFIG
                if key in saved
            })

    except (OSError, ValueError, TypeError):
        pass

    if not isinstance(config.get('include_subtitles'), bool):
        config['include_subtitles'] = False

    if (
        not isinstance(config.get('subtitle_language'), str)
        or not config['subtitle_language']
    ):
        config['subtitle_language'] = 'en'

    config['max_parallel'] = clamp_parallel(config.get('max_parallel'))

    if (
        not isinstance(config.get('download_dir'), str)
        or not config['download_dir'].strip()
    ):
        config['download_dir'] = DEFAULT_CONFIG['download_dir']

    config['download_dir'] = normalize_download_dir(
        config['download_dir']
    )

    return config

def save_config():
    os.makedirs(APP_DATA_DIR, exist_ok=True)
    temporary_file = SETTINGS_FILE + '.tmp'
    with open(temporary_file, 'w', encoding='utf-8') as settings_file:
        json.dump(CONFIG, settings_file, ensure_ascii=False, indent=2)
    os.replace(temporary_file, SETTINGS_FILE)


CONFIG = load_config()
os.makedirs(CONFIG['download_dir'], exist_ok=True)


__all__ = [_n for _n in dir() if not _n.startswith('__')]
