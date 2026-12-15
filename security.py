# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""Local-only access rules and port selection."""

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
from state import *

ALLOWED_HOSTS = {'127.0.0.1:5000', 'localhost:5000'}


def pick_free_port(preferred=5000):
    """Use the preferred port when it is free, otherwise any free local port."""
    import socket as _sock
    for candidate in (preferred, 0):
        with _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM) as probe:
            try:
                probe.bind(('127.0.0.1', candidate))
                return probe.getsockname()[1]
            except OSError:
                continue
    return preferred


@app.before_request
def reject_foreign_requests():
    if request.host not in ALLOWED_HOSTS:
        return jsonify({'success': False, 'error': 'Unexpected host.'}), 403
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        from urllib.parse import urlsplit
        origin = request.headers.get('Origin') or request.headers.get('Referer')
        if origin and urlsplit(origin).netloc not in ALLOWED_HOSTS:
            return jsonify({'success': False, 'error': 'Cross-origin requests are not allowed.'}), 403


@app.after_request
def add_header(response):
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response
    


__all__ = [_n for _n in dir() if not _n.startswith('__')]
