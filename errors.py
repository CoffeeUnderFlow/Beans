# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""Turns raw download errors into short messages."""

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

ERROR_MESSAGES = {
    'offline': 'No internet connection. Check your network and try again.',
    'timeout': 'The connection timed out.',
    'connection': 'The connection was interrupted.',
    'private': 'This video is private.',
    'age_restricted': 'Age-restricted. Upload cookies in Settings.',
    'login': 'Sign-in required. Upload cookies in Settings.',
    'geo': 'Not available in your region.',
    'rate_limited': 'Too many requests. Try again later.',
    'unavailable': 'This media is unavailable or was removed.',
    'unsupported': "This link isn't supported.",
    'disk': 'Disk is full or the folder is not writable.',
    'unknown': 'Download failed.',
}

# Checked in order: the first group with a matching phrase wins.
_ERROR_PATTERNS = (
    ('unsupported', ('unsupported url',)),
    ('private', ('private video', 'is private')),
    ('age_restricted', ('age-restricted', 'age restricted', 'confirm your age', 'inappropriate for some users')),
    ('login', ('sign in to confirm', 'login required', 'requires authentication', '--cookies', "not a bot")),
    ('geo', ('your country', 'geo restriction', 'geo-restrict', 'not available in your region')),
    ('rate_limited', ('http error 429', 'too many requests')),
    ('unavailable', ('video unavailable', 'has been removed', 'no longer available', 'does not exist', 'http error 404', 'has been terminated')),
    ('disk', ('no space left', 'disk full', 'permission denied', 'errno 28')),
    ('offline', ('getaddrinfo', 'name or service not known', 'temporary failure in name resolution', 'network is unreachable', 'no route to host', 'nodename nor servname', 'failed to resolve', 'name resolution')),
    ('timeout', ('timed out', 'timeout')),
    ('connection', ('connection reset', 'connection aborted', 'connection refused', 'remote end closed', 'remotedisconnected', 'incompleteread', 'newconnectionerror', 'eof occurred')),
)


def strip_ansi(value):
    """Remove terminal colour codes (yt-dlp errors contain them)."""
    if value is None:
        return None
    import re
    return re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', str(value)).strip()


def classify_error(raw):
    """Return {'code': ..., 'message': ...} for a raw error string."""
    text = (strip_ansi(raw) or '').lower()
    for code, phrases in _ERROR_PATTERNS:
        if any(phrase in text for phrase in phrases):
            return {'code': code, 'message': ERROR_MESSAGES[code]}
    return {'code': 'unknown', 'message': ERROR_MESSAGES['unknown']}



__all__ = [_n for _n in dir() if not _n.startswith('__')]
