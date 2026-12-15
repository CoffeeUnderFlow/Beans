# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""Reading links: yt-dlp, gallery-dl image posts, playlists."""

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
from ytdlp_opts import *
from subtitles import *

def extract_images(url, job=None):
    """Extract image URLs with gallery-dl, excluding obvious video streams."""
    from urllib.parse import urlsplit, parse_qs

    if getattr(sys, 'frozen', False):
        # Installed app: run the gallery-dl bundled inside this exe (handled at the top of app.py).
        command = [sys.executable, '--gallery-dl', '-g', url]
    else:
        executable = shutil.which('gallery-dl')
        if executable:
            command = [executable, '-g', url]
        else:
            command = [sys.executable, '-m', 'gallery_dl', '-g', url]

    if os.environ.get('USE_PROXY', 'false').lower() == 'true':
        command.extend([
            '--proxy',
            os.environ.get('PROXY_URL', 'socks5://127.0.0.1:1080')
        ])

    if os.path.isfile(COOKIE_PATH) and os.path.getsize(COOKIE_PATH) > 0:
        command.extend(['--cookies', COOKIE_PATH])

    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
            errors='replace'
        )
        if job is not None:
            job['process'] = process   # lets the Stop button terminate it
        try:
            out_text, err_text = process.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise RuntimeError('Image extraction timed out after 120 seconds.')
        result = subprocess.CompletedProcess(command, process.returncode, out_text, err_text)
    except OSError as exc:
        raise RuntimeError(f'Could not start gallery-dl: {exc}')

    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(
            detail or f'gallery-dl exited with code {result.returncode}.'
        )

    video_extensions = {
        '.mp4', '.m4v', '.mov', '.webm', '.mkv',
        '.avi', '.flv', '.m3u8', '.mpd', '.ts'
    }

    images = []
    seen = set()

    for line in result.stdout.splitlines():
        media_url = line.strip()

        if not media_url.startswith(('https://', 'http://')):
            continue

        try:
            parsed = urlsplit(media_url)
            extension = os.path.splitext(parsed.path)[1].lower()
            query = parse_qs(parsed.query)

            # Some services specify the media type in the query string.
            query_format = str(
                (query.get('format') or [''])[0]
            ).lower().lstrip('.')

            if extension in video_extensions:
                continue

            if query_format in {
                'mp4', 'm4v', 'mov', 'webm', 'mkv',
                'm3u8', 'mpd', 'ts'
            }:
                continue

            if media_url not in seen:
                seen.add(media_url)
                images.append(media_url)

        except ValueError:
            continue

    return images


def make_image_gallery_data(url, images, title='Image Gallery'):
    """Build the metadata structure expected by the existing image gallery UI."""
    from urllib.parse import urlsplit
    import mimetypes

    formats = []

    for index, image_url in enumerate(images):
        path = urlsplit(image_url).path
        extension = os.path.splitext(path)[1].lower().lstrip('.')

        if extension not in {'jpg', 'jpeg', 'png', 'webp', 'gif', 'avif', 'bmp'}:
            extension = 'jpg'

        formats.append({
            'format_id': f'image_{index}',
            'resolution': f'Image {index + 1}',
            'ext': extension,
            'height': 0,
            'size_mb': None,
            'url': image_url
        })

    return {
        'original_url': url,
        'title': title or 'Image Gallery',
        'duration': 'N/A',
        'thumbnail': images[0] if images else '',
        'formats': formats
    }


PLAYLIST_LIMIT = 300
# Only real playlist / channel extractors become a picker. Multi-item posts
# (Instagram, Twitter, TikTok slideshows ...) keep using the old video/gallery path.
PLAYLIST_EXTRACTOR_SUFFIXES = (
    'tab', 'playlist', 'set', 'album', 'channel', 'user', 'showcase', 'series',
)
UNAVAILABLE_ENTRY_TITLES = {
    '[private video]', '[deleted video]', '[unavailable video]', '[hidden video]',
}


def _playlist_entry_thumbnail(entry):
    """Pick a small thumbnail from a flat playlist entry."""
    if entry.get('thumbnail'):
        return str(entry['thumbnail'])
    chosen = ''
    for thumb in entry.get('thumbnails') or []:
        link = thumb.get('url') if isinstance(thumb, dict) else None
        if not link:
            continue
        width = (thumb.get('width') or 0) if isinstance(thumb, dict) else 0
        if not chosen or 100 <= width <= 480:
            chosen = link
    return chosen


def make_playlist_data(url, info):
    """Return picker data for a real playlist, or None for anything else."""
    if not isinstance(info, dict) or info.get('_type') != 'playlist':
        return None

    extractor = str(info.get('extractor_key') or '').lower()
    if not extractor.endswith(PLAYLIST_EXTRACTOR_SUFFIXES):
        return None

    raw_entries = [e for e in (info.get('entries') or []) if isinstance(e, dict)]
    entries = []
    skipped = 0

    for entry in raw_entries:
        # Channel pages list tabs (Videos, Shorts ...) as nested playlists; skip those.
        if entry.get('_type') == 'playlist' or str(entry.get('ie_key') or '').lower() == 'youtubetab':
            continue

        title = str(entry.get('title') or '').strip()
        if title.lower() in UNAVAILABLE_ENTRY_TITLES:
            skipped += 1
            continue

        link = entry.get('webpage_url') or entry.get('url')
        if not link and entry.get('id') and 'youtube' in extractor:
            link = f"https://www.youtube.com/watch?v={entry['id']}"
        if not link or not str(link).startswith(('http://', 'https://')):
            skipped += 1
            continue

        try:
            duration = int(entry.get('duration') or 0)
        except (TypeError, ValueError):
            duration = 0

        entries.append({
            'id': str(entry.get('id') or link),
            'url': str(link),
            'title': title or 'Untitled video',
            'duration': duration,
            'thumbnail': _playlist_entry_thumbnail(entry),
        })

    if not entries:
        return None

    total = info.get('playlist_count') or len(raw_entries)
    try:
        truncated = int(total) > len(raw_entries)
    except (TypeError, ValueError):
        truncated = False

    return {
        'type': 'playlist',
        'original_url': url,
        'title': info.get('title') or 'Playlist',
        'uploader': info.get('uploader') or info.get('channel') or '',
        'thumbnail': entries[0]['thumbnail'],
        'count': len(entries),
        'skipped': skipped,
        'truncated': truncated,
        'entries': entries,
    }


INSPECT_TIMEOUT = 60  # seconds before a link lookup gives up
INSPECT_JOBS = {}


def _terminate_inspect_process(job):
    process = job.get('process')
    if process and process.poll() is None:
        try:
            process.terminate()
        except OSError:
            pass



def _inspect_url(url, job):
    """Look up one link (yt-dlp first, then gallery-dl). Returns a Flask response."""
    def update_url_history(*args, **kwargs):
        # A lookup that was stopped must not appear in the link history.
        if not job['cancel'].is_set():
            globals()['update_url_history'](*args, **kwargs)

    info = None
    ytdlp_error = None

    # First attempt: yt-dlp.
    try:
        opts = get_base_opts()
        opts['skip_download'] = True
        opts['extract_flat'] = 'in_playlist'   # list playlists quickly, single videos unaffected
        opts['playlistend'] = PLAYLIST_LIMIT

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)

    except Exception as exc:
        ytdlp_error = str(exc)
        print(f'[Inspect] yt-dlp could not inspect URL: {strip_ansi(ytdlp_error)}')
        if classify_error(ytdlp_error)['code'] in ('offline', 'timeout', 'connection') and not is_online():
            return jsonify({'success': False, 'code': 'offline', 'error': ERROR_MESSAGES['offline']}), 503

    # Real playlists / channel tabs go to the picker.
    playlist_data = make_playlist_data(url, info)
    if playlist_data:
        update_url_history(url, playlist_data['title'], 0, playlist_data['thumbnail'])
        return jsonify({'success': True, 'data': playlist_data})

    # A successful metadata response may still have no video formats.
    video_formats = []

    if isinstance(info, dict):
        for fmt in info.get('formats') or []:
            if fmt.get('vcodec') in (None, 'none'):
                continue

            try:
                height = int(fmt.get('height') or 0)
            except (TypeError, ValueError):
                height = 0

            if height <= 0 or fmt.get('format_note') == 'storyboard':
                continue

            video_formats.append((fmt, height))

    # Second attempt: gallery-dl, only when video extraction did not give
    # usable video formats.
    if not video_formats:
        try:
            images = extract_images(url, job)

            if images:
                gallery_data = make_image_gallery_data(
                    url,
                    images,
                    (info or {}).get('title') or 'Image Gallery'
                )

                update_url_history(
                    url,
                    gallery_data['title'],
                    0,
                    gallery_data['thumbnail']
                )

                return jsonify({
                    'success': True,
                    'data': gallery_data
                })

        except Exception as exc:
            print(f'[Inspect] gallery-dl could not extract images: {exc}')

        # If yt-dlp itself failed, report a useful combined error.
        if info is None:
            failure = classify_error(ytdlp_error)
            if failure['code'] != 'unknown':
                return jsonify({'success': False, 'code': failure['code'], 'error': failure['message']}), 400
            print(f'[Inspect] yt-dlp error: {strip_ansi(ytdlp_error or "")}')
            message = "Couldn't read this link. It may be unsupported, private, or need sign-in."

            return jsonify({
                'success': False,
                'error': message
            }), 400

        # Preserve successful metadata responses that have no video formats.
        # This can include audio-only pages; don't mislabel them as videos.
        if not video_formats:
            audio_available = any(
                fmt.get('acodec') not in (None, 'none')
                for fmt in info.get('formats') or []
            )

            if not audio_available:
                return jsonify({
                    'success': False,
                    'error': (
                        'No downloadable video or supported images were found. '
                        'This URL may contain unsupported or private content.'
                    )
                }), 400

    # Build the existing resolution selector for video.
    formats = []
    seen_heights = set()

    for fmt, height in sorted(
        video_formats,
        key=lambda item: item[1],
        reverse=True
    ):
        if height in seen_heights:
            continue

        seen_heights.add(height)
        protocol = fmt.get('protocol') or ''

        formats.append({
            'format_id': fmt.get('format_id'),
            'height': height,
            'resolution': f'{height}p',
            'ext': fmt.get('ext'),
            'fps': fmt.get('fps'),
            'vcodec': fmt.get('vcodec'),
            'protocol': protocol,
            'is_hls': 'm3u8' in protocol.lower()
        })

    title = info.get('title') or 'Unknown Title'
    thumbnail = info.get('thumbnail') or ''
    duration = info.get('duration') or 0

    update_url_history(url, title, duration, thumbnail)

    return jsonify({
        'success': True,
        'data': {
            'original_url': url,
            'title': title,
            'duration': duration,
            'thumbnail': thumbnail,
            'formats': formats
        }
    })



__all__ = [_n for _n in dir() if not _n.startswith('__')]
