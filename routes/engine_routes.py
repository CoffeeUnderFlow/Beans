# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""App update check, downloader engine update, restart."""

import os
import sys
import time
import uuid
import threading
import subprocess
import shutil
import tempfile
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

def _release_notes(body, limit=6, width=150):
    """Turn a GitHub release description into a few plain-text lines (never HTML)."""
    import re
    lines = []
    in_code = False
    for raw in str(body or '').splitlines():
        line = raw.strip()
        if line.startswith('```'):
            in_code = not in_code
            continue
        if lines and line.startswith('#'):
            break  # a heading after the bullets (for example "## Details") ends the short notes
        if in_code or not line or line.startswith(('---', '***', '|', '<')):
            continue
        if line.startswith('#'):
            continue  # skip title headings that come before the bullets
        line = re.sub(r'^(#{1,6}\s*|[-*+]\s+|\d+[.)]\s+|>\s*)', '', line)
        line = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', line)      # [text](url) -> text
        line = re.sub(r'https?://\S+', '', line)
        line = re.sub(r'[*_`~]+', '', line).strip(' :')
        if len(line) < 3 or line.lower() in ('what\'s changed', 'full changelog', 'changelog'):
            continue
        lines.append(line if len(line) <= width else line[:width - 1].rstrip() + '…')
        if len(lines) >= limit:
            break
    return lines


@app.route('/api/update-check')
def api_update_check():
    """Ask GitHub for the latest release. Never downloads or installs anything."""
    request_obj = urllib.request.Request(UPDATE_API_URL, headers={
        'User-Agent': f'BeansExtractor/{APP_VERSION}',
        'Accept': 'application/vnd.github+json',
    })
    try:
        with urllib.request.urlopen(request_obj, timeout=6) as response:
            release = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return jsonify({'success': True, 'current': APP_VERSION, 'latest': APP_VERSION,
                            'update_available': False, 'note': 'No releases published yet.'})
        return jsonify({'success': False, 'error': 'Could not reach the update server.'}), 502
    except (urllib.error.URLError, OSError, ValueError):
        return jsonify({'success': False, 'error': 'Could not check for updates. Are you online?'}), 502

    latest = str(release.get('tag_name') or '').lstrip('vV')
    page = str(release.get('html_url') or '')
    if not latest or not page.startswith('https://github.com/'):
        return jsonify({'success': False, 'error': 'The update server sent an unexpected reply.'}), 502

    return jsonify({
        'success': True,
        'current': APP_VERSION,
        'latest': latest,
        'update_available': _version_tuple(latest) > _version_tuple(APP_VERSION),
        'url': page,
        'notes': _release_notes(release.get('body')),
        'installer': bool(_pick_installer(release)),
    })



@app.route('/api/engine')
def api_engine():
    """Which yt-dlp is running, and whether a newer one is waiting for a restart."""
    wheels = _engine_wheels()
    staged = _wheel_version(wheels[0]) if wheels else None
    return jsonify({
        'success': True,
        'version': ENGINE_VERSION,
        'source': ENGINE_SOURCE,
        'pending_restart': bool(staged and staged != ENGINE_VERSION and staged != ENGINE_STARTUP_WHEEL_VERSION),
        'staged_version': staged,
        # A wheel that existed at launch but is not the running copy did not take effect.
        'failed': bool(ENGINE_STARTUP_WHEEL_VERSION and ENGINE_SOURCE != 'updated'),
    })


def _fetch_pypi_release():
    """Latest yt-dlp wheel info from PyPI: (version, wheel_url, sha256, filename, size)."""
    import re
    request_obj = urllib.request.Request('https://pypi.org/pypi/yt-dlp/json', headers={
        'User-Agent': f'BeansExtractor/{APP_VERSION}', 'Accept': 'application/json'})
    with urllib.request.urlopen(request_obj, timeout=8) as response:
        data = json.loads(response.read().decode('utf-8'))
    version = str(data['info']['version'])
    for entry in data.get('urls', []):
        name = str(entry.get('filename', ''))
        url = str(entry.get('url', ''))
        if (entry.get('packagetype') == 'bdist_wheel'
                and re.fullmatch(r'yt_dlp-[0-9][0-9.]*-py3-none-any\.whl', name)
                and url.startswith('https://files.pythonhosted.org/')):
            return version, url, str(entry['digests']['sha256']), name, int(entry.get('size') or 0)
    raise ValueError('No suitable yt-dlp wheel found.')


@app.route('/api/engine/check')
def api_engine_check():
    import re
    try:
        latest, _url, _sha, _name, _size = _fetch_pypi_release()
    except (urllib.error.URLError, OSError):
        return jsonify({'success': False, 'error': 'Could not check for updates. Are you online?'}), 502
    except (ValueError, KeyError, TypeError):
        return jsonify({'success': False, 'error': 'The update server sent an unexpected reply.'}), 502
    wheels = _engine_wheels()
    have = _wheel_version(wheels[0]) if wheels else None
    newest_known = max([ENGINE_VERSION, have or ''], key=_engine_tuple)
    return jsonify({'success': True, 'current': ENGINE_VERSION, 'latest': latest,
                    'update_available': _engine_tuple(latest) > _engine_tuple(newest_known),
                    'notes_url': f'https://github.com/yt-dlp/yt-dlp/releases/tag/{latest}'
                                 if re.fullmatch(r'[0-9][0-9.]*', str(latest)) else None})


@app.route('/api/engine/update', methods=['POST'])
def api_engine_update():
    """Download + verify the newest yt-dlp wheel. It is used after the next restart."""
    import hashlib as _hashlib
    import zipfile
    try:
        latest, url, sha256, name, size = _fetch_pypi_release()
        if size > 25 * 1024 * 1024:
            raise ValueError('Download is unexpectedly large.')
        with urllib.request.urlopen(urllib.request.Request(
                url, headers={'User-Agent': f'BeansExtractor/{APP_VERSION}'}), timeout=30) as response:
            blob = response.read(25 * 1024 * 1024 + 1)
    except (urllib.error.URLError, OSError):
        return jsonify({'success': False, 'error': 'Download failed. Are you online?'}), 502
    except (ValueError, KeyError, TypeError) as exc:
        return jsonify({'success': False, 'error': str(exc) or 'The update server sent an unexpected reply.'}), 502

    if len(blob) > 25 * 1024 * 1024 or _hashlib.sha256(blob).hexdigest() != sha256:
        return jsonify({'success': False, 'error': 'The download failed its integrity check.'}), 502

    os.makedirs(ENGINE_DIR, exist_ok=True)
    target = os.path.join(ENGINE_DIR, name)
    temp = target + '.part'
    try:
        with open(temp, 'wb') as handle:
            handle.write(blob)
        with zipfile.ZipFile(temp) as archive:
            if 'yt_dlp/__init__.py' not in archive.namelist():
                raise ValueError('The downloaded file is not a yt-dlp package.')
        os.replace(temp, target)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        try:
            os.remove(temp)
        except OSError:
            pass
        return jsonify({'success': False, 'error': f'Could not save the update: {exc}'}), 500

    return jsonify({'success': True, 'version': latest, 'restart_required': True})


@app.route('/api/restart', methods=['POST'])
def api_restart():
    """Relaunch Beans Extractor. The reply is sent first, then this process exits."""
    def relaunch():
        time.sleep(0.6)  # let the HTTP response reach the page
        # Installed .exe: start itself. Running from source: python + absolute script path.
        target = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, os.path.abspath(sys.argv[0])]
        env = dict(os.environ, BEANS_RESTARTED='1')
        try:
            if os.name == 'nt':
                DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP = 0x00000008, 0x00000200
                subprocess.Popen(target, env=env, cwd=os.path.dirname(os.path.abspath(target[-1])),
                                 creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
                                 close_fds=True)
            else:
                subprocess.Popen(target, env=env, cwd=os.path.dirname(os.path.abspath(target[-1])),
                                 start_new_session=True, close_fds=True)
        except OSError as exc:
            print(f'Restart failed: {exc}')
            return
        os._exit(0)

    threading.Thread(target=relaunch, daemon=True).start()
    return jsonify({'success': True})




# ======================================   IN-APP APP UPDATE (download + run installer)   ======================================

APP_UPDATE = {'phase': 'idle', 'percent': 0, 'message': '', 'path': None, 'version': None}
APP_UPDATE_LOCK = threading.Lock()
_ASSET_PREFIX = f'https://github.com/{GITHUB_REPO}/releases/download/'


def _pick_installer(release):
    """The release's Setup .exe, only if it is hosted on this project's GitHub releases."""
    for asset in release.get('assets') or []:
        name = str(asset.get('name') or '')
        url = str(asset.get('browser_download_url') or '')
        if name.lower().endswith('-setup.exe') and url.startswith(_ASSET_PREFIX):
            digest = str(asset.get('digest') or '')
            return {'name': name, 'url': url, 'size': int(asset.get('size') or 0),
                    'sha256': digest.split(':', 1)[1].lower() if digest.startswith('sha256:') else ''}
    return None


def _set_app_update(**values):
    with APP_UPDATE_LOCK:
        APP_UPDATE.update(values)


def _app_update_worker():
    """Fetch the latest release again (never trust the page), then download and verify its installer."""
    try:
        req = urllib.request.Request(UPDATE_API_URL, headers={
            'User-Agent': f'BeansExtractor/{APP_VERSION}', 'Accept': 'application/vnd.github+json'})
        with urllib.request.urlopen(req, timeout=10) as response:
            release = json.loads(response.read().decode('utf-8'))
        version = str(release.get('tag_name') or '').lstrip('vV')
        info = _pick_installer(release)
        if not info or _version_tuple(version) <= _version_tuple(APP_VERSION):
            raise ValueError('No installer is available for this update.')
        folder = os.path.join(tempfile.gettempdir(), 'BeansExtractorUpdate')
        os.makedirs(folder, exist_ok=True)
        target = os.path.join(folder, os.path.basename(info['name']))
        part = target + '.part'
        digest = hashlib.sha256()
        done = 0
        dl_req = urllib.request.Request(info['url'], headers={'User-Agent': f'BeansExtractor/{APP_VERSION}'})
        with urllib.request.urlopen(dl_req, timeout=30) as response, open(part, 'wb') as out:
            total = int(response.headers.get('Content-Length') or info['size'] or 0)
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if total:
                    _set_app_update(percent=min(99, int(done * 100 / total)))
        if info['size'] and done != info['size']:
            raise ValueError('The download was incomplete. Please try again.')
        if info['sha256'] and digest.hexdigest() != info['sha256']:
            os.remove(part)
            raise ValueError('The downloaded file did not pass the safety check.')
        os.replace(part, target)
        _set_app_update(phase='ready', percent=100, path=target, version=version, message='')
    except (OSError, ValueError, urllib.error.URLError) as exc:
        _set_app_update(phase='error', message=str(exc) or 'The update could not be downloaded.')


@app.route('/api/app-update/start', methods=['POST'])
def api_app_update_start():
    with APP_UPDATE_LOCK:
        if APP_UPDATE['phase'] == 'downloading':
            return jsonify({'success': True})
        APP_UPDATE.update(phase='downloading', percent=0, message='', path=None)
    threading.Thread(target=_app_update_worker, daemon=True).start()
    return jsonify({'success': True})


@app.route('/api/app-update/status')
def api_app_update_status():
    with APP_UPDATE_LOCK:
        return jsonify({'success': True, 'phase': APP_UPDATE['phase'], 'percent': APP_UPDATE['percent'],
                        'message': APP_UPDATE['message'], 'version': APP_UPDATE['version']})


@app.route('/api/app-update/install', methods=['POST'])
def api_app_update_install():
    """Run the downloaded installer, then exit so it can replace the app files."""
    with APP_UPDATE_LOCK:
        path, phase = APP_UPDATE['path'], APP_UPDATE['phase']
    if os.name != 'nt' or phase != 'ready' or not path or not os.path.isfile(path):
        return jsonify({'success': False, 'error': 'The update is not ready yet.'}), 409

    def launch():
        time.sleep(0.6)
        try:
            subprocess.Popen([path, '/SILENT', '/SUPPRESSMSGBOXES', '/NOCANCEL', '/CLOSEAPPLICATIONS'],
                             creationflags=0x00000008 | 0x00000200, close_fds=True)
        except OSError as exc:
            print(f'Installer failed to start: {exc}')
            return
        os._exit(0)

    threading.Thread(target=launch, daemon=True).start()
    return jsonify({'success': True})



__all__ = [_n for _n in dir() if not _n.startswith('__')]
