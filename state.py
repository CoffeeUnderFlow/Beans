# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""The Flask app and the shared download state (tasks, locks, cancel flags)."""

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

# 2. ==============================   FLASK APPLICATION INITIALIZATION    =============================================

app = Flask(__name__, template_folder=os.path.join(BASE_DIR, 'templates'), static_folder=os.path.join(BASE_DIR, 'static'))

# Global task registry. Up to two downloads run at once (DOWNLOAD_SLOTS); extra tasks
# wait in the queue. Two tasks with identical URL + options are refused, because they
# would share one .beans cache folder and one output filename.
TASKS = {}
CURRENT_TASK_ID = None

class DownloadLimiter:
    """Like a semaphore, but the limit can be changed while the app runs."""

    def __init__(self, limit):
        self._cond = threading.Condition()
        self._limit = limit
        self._active = 0

    def set_limit(self, limit):
        with self._cond:
            self._limit = limit
            self._cond.notify_all()

    def acquire(self, blocking=True, timeout=None):
        with self._cond:
            if self._active >= self._limit:
                if not blocking:
                    return False
                self._cond.wait_for(lambda: self._active < self._limit, timeout)
                if self._active >= self._limit:
                    return False
            self._active += 1
            return True

    def release(self):
        with self._cond:
            self._active = max(0, self._active - 1)
            self._cond.notify()


DOWNLOAD_SLOTS = DownloadLimiter(CONFIG['max_parallel'])
TASKS_LOCK = threading.RLock()
CANCEL_EVENTS = {}
ACTIVE_PROCESSES = {}  # cancellable external processes, e.g. FFmpeg subtitle muxing
TERMINAL_TASK_STATUSES = {'completed', 'failed', 'error', 'cancelled', 'interrupted'}


class DownloadCancelled(Exception):
    """Raised inside a worker when the user cancels its task."""


def task_cancel_requested(task_id):
    with TASKS_LOCK:
        event = CANCEL_EVENTS.get(task_id)
        task = TASKS.get(task_id, {})
        return bool((event and event.is_set()) or task.get('cancelled'))


def raise_if_cancelled(task_id):
    if task_cancel_requested(task_id):
        raise DownloadCancelled('Download cancelled by user.')



__all__ = [_n for _n in dir() if not _n.startswith('__')]
