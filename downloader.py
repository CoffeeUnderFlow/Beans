# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""Download queue and worker, and the cancel endpoint."""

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

# 8.    ==============================       DOWNLOAD EXECUTION ENDPOINT    ==============================================

def make_download_cache_key(url, mode, height=None, format_id=None):
    """Stable .beans cache key for identical download parameters."""
    from urllib.parse import urlsplit, urlunsplit, parse_qs

    p = urlsplit(url.strip() if '://' in url else f'https://{url.strip()}')
    host, parts = (p.hostname or '').lower(), [x for x in p.path.split('/') if x]
    yt_hosts = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com',
                'youtu.be', 'www.youtu.be', 'youtube-nocookie.com', 'www.youtube-nocookie.com'}
    q, vid = parse_qs(p.query), None

    if host in yt_hosts:
        if host in {'youtu.be', 'www.youtu.be'} and parts:
            vid = parts[0]
        elif p.path.rstrip('/') == '/watch':
            vid = q.get('v', [None])[0]
        elif len(parts) > 1 and parts[0] in {'shorts', 'embed', 'live', 'v'}:
            vid = parts[1]

    try:
        height = int(height) if height not in (None, '') else None
    except (TypeError, ValueError):
        height = str(height)

    identity = {
        'url': f'https://www.youtube.com/watch?v={vid}' if vid else
               urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path, p.query, '')),
        'mode': str(mode or 'video').lower(),
        'height': height,
        'format_id': str(format_id or '')
    }
    payload = json.dumps(identity, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:24]


def download_gallery_image(url, format_id, image_url=None):
    """Download the exact image selected in the UI."""
    from urllib.parse import urlsplit

    # Prefer the exact image URL selected in the inspection window.
    # Instagram URLs may change between gallery extraction requests.
    if image_url:
        selected_url = image_url.strip()

        if not selected_url.startswith(('https://', 'http://')):
            raise RuntimeError('Invalid image URL.')
    else:
        # Backward-compatible fallback for older frontend requests.
        images = extract_images(url)

        if not images:
            raise RuntimeError(
                'No images found. Please extract the link again.'
            )

        try:
            index = int(str(format_id).split('_', 1)[1])
        except (IndexError, TypeError, ValueError):
            raise RuntimeError('Invalid image selection.')

        if index < 0 or index >= len(images):
            raise RuntimeError(
                'The selected image is no longer available. '
                'Please extract the URL again.'
            )

        selected_url = images[index]

    request_obj = urllib.request.Request(
        selected_url,
        headers={
            'User-Agent': 'Mozilla/5.0 Beans Extractor',
            'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
        }
    )

    os.makedirs(CONFIG['download_dir'], exist_ok=True)

    task_id = str(uuid.uuid4())

    # Determine a safe initial extension.
    extension = os.path.splitext(urlsplit(selected_url).path)[1].lower()

    allowed_extensions = {
        '.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif', '.bmp'
    }

    if extension not in allowed_extensions:
        extension = '.jpg'

    try:
        # Open the response and verify that the server returned an image.
        with urllib.request.urlopen(request_obj, timeout=60) as response:
            content_type = response.headers.get_content_type().lower()

            if not content_type.startswith('image/'):
                raise RuntimeError(
                    f'The selected URL did not return an image '
                    f'({content_type}). The image may have expired '
                    f'or require authentication.'
                )

            # Prefer the actual response content type for the extension.
            content_extension = {
                'image/jpeg': '.jpg',
                'image/png': '.png',
                'image/webp': '.webp',
                'image/gif': '.gif',
                'image/avif': '.avif',
                'image/bmp': '.bmp',
                'image/tiff': '.tiff',
            }.get(content_type)

            if content_extension:
                extension = content_extension

            # Keep the existing filename style.
            try:
                index = int(str(format_id).split('_', 1)[1])
                image_number = index + 1
            except (IndexError, TypeError, ValueError):
                image_number = 1

            filename = f'Image_{image_number}_{task_id[:8]}{extension}'
            images_dir = os.path.join(CONFIG['download_dir'], 'Images')
            os.makedirs(images_dir, exist_ok=True)
            filepath = os.path.join(images_dir, filename)

            with open(filepath, 'wb') as output:
                shutil.copyfileobj(response, output)

        if not os.path.isfile(filepath) or os.path.getsize(filepath) == 0:
            raise RuntimeError('The downloaded image file is empty.')

        return task_id, os.path.join('Images', filename)

    except Exception:
        try:
            if 'filepath' in locals() and os.path.exists(filepath):
                os.remove(filepath)
        except OSError:
            pass
        raise



WINDOWS_RESERVED_NAMES = {
    'con', 'prn', 'aux', 'nul',
    *(f'com{n}' for n in range(1, 10)),
    *(f'lpt{n}' for n in range(1, 10)),
}


def playlist_folder_name(value):
    """Safe single folder name from a playlist title ('' means: no playlist folder)."""
    import re
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', str(value or '')).strip()
    name = re.sub(r'\s+', ' ', name)[:80].strip(' .')
    if not name or name.lower() in WINDOWS_RESERVED_NAMES:
        return ''
    return name


def inherited_playlist(cache_key):
    """Playlist folder of an earlier failed/stopped attempt of this same download (for retry)."""
    try:
        for record in _read_json_list(DOWNLOAD_HISTORY_FILE):
            if (record.get('cache_key') == cache_key
                    and str(record.get('status')) in ('failed', 'error', 'cancelled', 'interrupted')):
                return playlist_folder_name(record.get('playlist'))
    except Exception:
        pass
    return ''


def is_next_in_queue(task_id):
    """True when this task is the oldest one still waiting in the queue."""
    with TASKS_LOCK:
        for other_id, other in TASKS.items():
            if other.get('status') == 'queued' and not other.get('cancelled'):
                return other_id == task_id
    return True


@app.route('/api/download', methods=['POST'])
def api_download():
    """Start a download task (two run at once; extra tasks are queued)."""
    data = request.get_json(silent=True) or {}
    url = str(data.get('url') or '').strip()
    mode = data.get('mode', 'video')
    height = data.get('height')
    format_id = data.get('format_id')

    if not url:
        return jsonify({'success': False, 'error': 'No URL provided'}), 400

    
    # Image downloads use gallery-dl, not the yt-dlp video worker.
    is_image = (
        str(mode).lower() == 'image'
        or str(format_id or '').startswith('image_')
        or str(height) == '0'
    )

    if is_image:
        task_id = str(uuid.uuid4())

        task = {
            'task_id': task_id,
            'url': url,
            'title': 'Image download',
            'mode': 'image',
            'height': 0,
            'format_id': format_id,
            'image_url': data.get('image_url'),
            'cache_key': 'image|' + url + '|' + str(data.get('image_url') or format_id),
            'status': 'starting',
            'percent': '0%',
            'overall_percent': '0%',
            'progress_floor': 0.0,
            'subtitles_embedded': False,
            'error': None,
            'filename': None,
            'timestamp': time.time(),
            'cancelled': False,
            'subtitle_notice': None,
        }

        with TASKS_LOCK:
            TASKS[task_id] = task
            upsert_download_history(task)

        try:
            filename_task_id, filename = download_gallery_image(
                url,
                format_id,
                data.get('image_url')
            )

            with TASKS_LOCK:
                TASKS[task_id].update({
                    'title': os.path.basename(filename),
                    'status': 'completed',
                    'percent': '100%',
                    'overall_percent': '100%',
                    'progress_floor': 100.0,
                    'filename': filename,
                    'error': None,
                })
                upsert_download_history(TASKS[task_id])

            return jsonify({
                'success': True,
                'task_id': task_id,
                'status': 'completed'
            })

        except Exception as exc:
            print(f'[{task_id}] Image download failed: {exc}')

            with TASKS_LOCK:
                TASKS[task_id].update({
                    'status': 'failed',
                    'error': str(exc),
                    'percent': '0%',
                    'overall_percent': '0%',
                })
                upsert_download_history(TASKS[task_id])

            return jsonify({
                'success': False,
                'task_id': task_id,
                'error': f'Failed to download image: {exc}'
            }), 400
   

    # Reuse the exact same .beans folder for the same URL + selected output parameters.
    # Task IDs are deliberately NOT part of this key, so a cancelled download can resume.
    cache_key = make_download_cache_key(url, mode, height, format_id)
    task_id = str(uuid.uuid4())

    # One lock covers the duplicate check and the insertion, so a double click cannot start twice.
    with TASKS_LOCK:
        for other in TASKS.values():
            if (other.get('cache_key') == cache_key
                    and other.get('status') not in TERMINAL_TASK_STATUSES):
                return jsonify({
                    'success': False,
                    'error': 'This media is already being downloaded with the same settings.'
                }), 409
        # Reserve one of the two download slots immediately, or accept this task into the queue.
        slot_acquired = DOWNLOAD_SLOTS.acquire(blocking=False)
        TASKS[task_id] = {
            'task_id': task_id, 'cache_key': cache_key, 'url': url, 'title': str(data.get('title') or url)[:200], 'mode': str(mode or 'video'),
            'playlist': playlist_folder_name(data.get('playlist')) or inherited_playlist(cache_key),
            'height': height, 'format_id': format_id,
            'status': 'starting' if slot_acquired else 'queued',
            'percent': '0%', 'overall_percent': '0%', 'progress_floor': 0.0, 'subtitles_embedded': False, 'error': None,
            'filename': None, 'timestamp': time.time(), 'cancelled': False,
            'subtitle_notice': None,
        }
        upsert_download_history(TASKS[task_id])
        CANCEL_EVENTS[task_id] = threading.Event()
        state.CURRENT_TASK_ID = task_id

    def worker():
        slot_held = slot_acquired
        nonlocal_paths = {'task_temp_dir': None, 'base_name': None, 'final_path': None, 'media_download_complete': False, 'end_status': None, 'end_error': None, 'end_filename': None, 'end_subtitle_notice': None}
        subtitle_logger = SubtitleAwareLogger()
        try:
            if not slot_held:
                while True:
                    if task_cancel_requested(task_id):
                        raise DownloadCancelled('Download cancelled while waiting in the queue.')
                    if is_next_in_queue(task_id):
                        if DOWNLOAD_SLOTS.acquire(timeout=0.25):
                            break
                    else:
                        time.sleep(0.25)
                slot_held = True

            raise_if_cancelled(task_id)
            with TASKS_LOCK:
                TASKS[task_id]['status'] = 'starting'
                upsert_download_history(TASKS[task_id])

            opts = get_base_opts()

            def hook(d):
                raise_if_cancelled(task_id)
                if d.get('status') == 'downloading':
                    total = d.get('total_bytes') or d.get('total_bytes_estimate') or 1
                    downloaded = d.get('downloaded_bytes', 0)
                    raw_pct = max(0.0, min(100.0, (downloaded / total) * 100))
                    # Weighted estimate: transfer gets 88%; remaining work is reserved for finalization.
                    candidate = min(88.0, raw_pct * 0.88)
                    with TASKS_LOCK:
                        task = TASKS[task_id]
                        candidate = max(float(task.get('progress_floor', 0.0)), candidate)
                        task['progress_floor'] = candidate
                        task.update({'percent': f'{candidate:.1f}%', 'overall_percent': f'{candidate:.1f}%', 'status': 'downloading'})
                elif d.get('status') == 'finished':
                    raise_if_cancelled(task_id)
                    with TASKS_LOCK:
                        task = TASKS[task_id]
                        candidate = max(float(task.get('progress_floor', 0.0)), 88.0)
                        task['progress_floor'] = candidate
                        task.update({'status': 'merging', 'percent': f'{candidate:.1f}%', 'overall_percent': f'{candidate:.1f}%'})
                    

            # Preserve existing direct/non-HLS-first video selection and the MP3 workflow.
            if mode == 'mp3':
                opts.update({
                    'format': 'bestaudio/best',
                    'writethumbnail': True,
                    'postprocessors': [
                        {'key': 'FFmpegExtractAudio', 'preferredcodec': 'mp3', 'preferredquality': '192'},
                        {'key': 'FFmpegMetadata', 'add_metadata': True},
                        {'key': 'EmbedThumbnail', 'already_have_thumbnail': False},
                    ],
                })
            else:
                if height:
                    opts['format'] = (
                        f'bestvideo[height<={height}][protocol!*=m3u8]'
                        f'+bestaudio[protocol!*=m3u8]'
                        f'/best[height<={height}][protocol!*=m3u8]'
                        f'/bestvideo[height<={height}]+bestaudio'
                        f'/best[height<={height}]'
                        f'/best'
                    )
                else:
                    opts['format'] = (
                        'bestvideo[protocol!*=m3u8]+bestaudio[protocol!*=m3u8]'
                        '/best[protocol!*=m3u8]/bestvideo+bestaudio/best'
                    )
                opts['merge_output_format'] = 'mp4'

            out_dir = os.path.join(CONFIG['download_dir'], 'Audio' if mode == 'mp3' else 'Video')
            task_playlist = TASKS[task_id].get('playlist') or ''
            if task_playlist:
                out_dir = os.path.join(out_dir, task_playlist)
            os.makedirs(out_dir, exist_ok=True)

            temp_cache_dir = os.path.join(CONFIG['download_dir'], '.beans')
            task_temp_dir = os.path.join(temp_cache_dir, cache_key)
            nonlocal_paths['task_temp_dir'] = task_temp_dir

            os.makedirs(task_temp_dir, exist_ok=True)

            try:
                cached_files = [
                    os.path.join(root, f)
                    for root, _, files in os.walk(task_temp_dir)
                    for f in files
                ]
                has_cached_files = bool(cached_files)
                has_resumable_parts = any(
                    f.endswith('.part') or '.part-Frag' in f
                    for f in cached_files
                )
            except OSError:
                has_cached_files = has_resumable_parts = False

            if has_resumable_parts:
                print(f'[{task_id}] Partial download found; attempting resume.')
            elif has_cached_files:
                print(f'[{task_id}] Cache files found, but no partial download detected.')
            else:
                print(f'[{task_id}] No resumable cache found; starting fresh.')

            if os.name == 'nt':
                try:
                    import ctypes
                    ctypes.windll.kernel32.SetFileAttributesW(temp_cache_dir, 2)
                except Exception:
                    pass

            opts.update({
                'outtmpl': '%(title)s.%(ext)s',
                'paths': {'home': out_dir, 'temp': task_temp_dir},
                'progress_hooks': [hook],
            })

            # This is the normal metadata extraction the app already needs for title/format.
            # No subtitle lookup or subtitle options are added when Include Subtitles is OFF.
            raise_if_cancelled(task_id)
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
            raise_if_cancelled(task_id)

            title = info.get('title') or 'video'
            with TASKS_LOCK:
                TASKS[task_id].update({'title': title})
                upsert_download_history(TASKS[task_id])
            safe_title = yt_dlp.utils.sanitize_filename(title, restricted=False).strip(' .') or 'video'
            preferred_extension = 'mp3' if mode == 'mp3' else ('mp4' if mode == 'video' else (info.get('ext') or 'mp4'))
            base_name = safe_title
            final_name = f'{base_name}.{preferred_extension}'
            counter = 1
            while any(os.path.exists(os.path.join(out_dir, f'{base_name}.{ext}'))
                      for ext in ('mp4', 'mkv', 'webm', 'mov', 'm4v', 'flv', 'mp3')):
                base_name = f'{safe_title} ({counter})'
                final_name = f'{base_name}.{preferred_extension}'
                counter += 1

            nonlocal_paths['base_name'] = base_name
            opts['outtmpl'] = f'{base_name}.%(ext)s'
            include_subtitles = bool(CONFIG.get('include_subtitles', False)) and mode == 'video'
            subtitle_track = None
            subtitle_notice = None
            language_name = None
            preferred_language = CONFIG.get('subtitle_language', 'en')
            if include_subtitles:
                language_name = SUBTITLE_LANGUAGE_NAMES.get(preferred_language, preferred_language)
                # Resolve only the user's selected language, and only when the toggle is ON.
                subtitle_track = find_selected_subtitle_track(info, preferred_language)
                print(f"[{task_id}] Subtitles enabled: language={preferred_language}")
                if subtitle_track:
                    print(f"[{task_id}] Selected {subtitle_track['source']} subtitle track: {subtitle_track['code']}")
                else:
                    subtitle_notice = f'No {language_name} subtitles were available; the video was downloaded without subtitles.'
                    print(f"[{task_id}] No subtitle track found for {preferred_language}; continuing without subtitles.")
            else:
                print(f"[{task_id}] Subtitles disabled; skipping subtitle workflow.")

            raise_if_cancelled(task_id)
            TASKS[task_id].update({'status': 'downloading', 'percent': '0%', 'overall_percent': '0%', 'progress_floor': 0.0})

            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.process_ie_result(info, download=True)

            except Exception as e:
                err = str(e)
                if not (has_resumable_parts and '416' in err):
                    raise

                raise_if_cancelled(task_id)
                print(f'[{task_id}] Resume failed with HTTP 416; retrying once without stale partial files.')

                # Preserve the original partials in .beans, and use a separate folder for
                # the fresh attempt so yt-dlp cannot resume the same incompatible file.
                retry_dir = task_temp_dir + '_fresh'
                os.makedirs(retry_dir, exist_ok=True)

                retry_opts = dict(opts)
                retry_opts.update({
                    'paths': {'home': out_dir, 'temp': retry_dir},
                    'continuedl': False,
                })

                with yt_dlp.YoutubeDL(retry_opts) as ydl:
                    ydl.process_ie_result(info, download=True)

            raise_if_cancelled(task_id)

            # Find the actual final media file (the final extension can differ if no merge is needed).
            allowed_media_exts = {'.mp4', '.mkv', '.webm', '.mov', '.m4v', '.flv'}
            if mode == 'mp3':
                allowed_media_exts = {'.mp3'}
            expected_path = os.path.join(out_dir, final_name)
            media_candidates = []
            for filename in os.listdir(out_dir):
                full_path = os.path.join(out_dir, filename)
                stem, extension = os.path.splitext(filename)
                if (os.path.isfile(full_path)
                        and stem.startswith(base_name)
                        and extension.lower() in allowed_media_exts
                        and not filename.endswith(('.part', '.ytdl', '.temp'))):
                    media_candidates.append(full_path)
            if os.path.isfile(expected_path):
                final_path = expected_path
            elif media_candidates:
                final_path = max(media_candidates, key=os.path.getmtime)
            else:
                raise RuntimeError('yt-dlp finished but the final media file could not be found.')
            nonlocal_paths['final_path'] = final_path
            nonlocal_paths['media_download_complete'] = True
            raise_if_cancelled(task_id)

            if include_subtitles and subtitle_track:
                subtitle_work_dir = os.path.join(task_temp_dir, 'subtitles')
                os.makedirs(subtitle_work_dir, exist_ok=True)
                TASKS[task_id].update({'status': 'subtitles'})
                print(f"[{task_id}] Downloading exactly one {language_name} subtitle track...")
                try:
                    subtitle_opts = get_base_opts()
                    def subtitle_hook(_progress):
                        raise_if_cancelled(task_id)

                    subtitle_opts.update({
                        'skip_download': True,
                        'writesubtitles': subtitle_track['source'] == 'manual',
                        'writeautomaticsub': subtitle_track['source'] == 'automatic',
                        'subtitleslangs': [subtitle_track['code']],
                        'subtitlesformat': 'srt/best',
                        'outtmpl': '%(title)s.%(ext)s',
                        'paths': {'home': subtitle_work_dir, 'temp': subtitle_work_dir},
                        'logger': subtitle_logger,
                        'overwrites': True,
                        'progress_hooks': [subtitle_hook],
                    })
                    # Use yt-dlp's ordinary subtitle download path in a private task folder.
                    # No other languages are requested; the actual video is already safe on disk.
                    raise_if_cancelled(task_id)
                    with yt_dlp.YoutubeDL(subtitle_opts) as subtitle_ydl:
                        subtitle_ydl.download([url])
                    raise_if_cancelled(task_id)

                    subtitle_files = find_subtitle_files(subtitle_work_dir)
                    if not subtitle_files:
                        if subtitle_logger.subtitle_rate_limited:
                            raise RuntimeError('YouTube rate-limited the subtitle request (HTTP 429).')
                        raise RuntimeError(f'yt-dlp did not produce a subtitle file for {language_name}.')

                    subtitle_file = subtitle_files[0]
                    print(f"[{task_id}] Subtitle file downloaded: {os.path.basename(subtitle_file)}")
                    TASKS[task_id].update({'status': 'embedding', 'percent': '94%', 'overall_percent': '94%', 'progress_floor': max(float(TASKS[task_id].get('progress_floor', 0.0)), 94.0)})
                    print(f"[{task_id}] Embedding {language_name} subtitles into the video...")
                    embed_subtitle_file(final_path, subtitle_file, subtitle_track['code'], language_name, task_id)
                    raise_if_cancelled(task_id)
                    subtitle_notice = f'{language_name} subtitles embedded successfully.'
                    print(f"[{task_id}] {subtitle_notice}")
                except DownloadCancelled:
                    raise
                except Exception as subtitle_exc:
                    error_text = str(subtitle_exc)
                    if subtitle_logger.subtitle_rate_limited or '429' in error_text or 'too many requests' in error_text.lower():
                        subtitle_notice = (
                            f'The video was downloaded, but {language_name} subtitles were not embedded. Try again later.'
                        )
                    else:
                        subtitle_notice = f'The video was downloaded, but {language_name} subtitles could not be embedded: {error_text}'
                    print(f"[{task_id}] {subtitle_notice}")
                finally:
                    # On cancellation, keep any partial subtitle data too. Otherwise this
                    # one task's subtitle cache can be removed after its attempt finishes.
                    if not task_cancel_requested(task_id):
                        shutil.rmtree(subtitle_work_dir, ignore_errors=True)

            with TASKS_LOCK:
                raise_if_cancelled(task_id)
                nonlocal_paths['end_status'] = 'completed'
                nonlocal_paths['end_error'] = None
                nonlocal_paths['end_filename'] = os.path.relpath(final_path, CONFIG['download_dir'])
                nonlocal_paths['end_subtitle_notice'] = subtitle_notice

        except Exception as exc:
            cancelled = isinstance(exc, DownloadCancelled) or task_cancel_requested(task_id)
            base_name = nonlocal_paths.get('base_name')
            final_path = nonlocal_paths.get('final_path')
            media_download_complete = nonlocal_paths.get('media_download_complete', False)
            nonlocal_paths['end_status'] = 'cancelled' if cancelled else 'failed'
            nonlocal_paths['end_error'] = 'Download cancelled by user.' if cancelled else str(exc)
            nonlocal_paths['end_filename'] = (
                os.path.relpath(final_path, CONFIG['download_dir']) if (cancelled and media_download_complete and final_path) else None
            )
            # Do not delete output files or anything under .beans on cancellation/failure.
            # yt-dlp's .part and completed component files are intentionally resumable.
            if cancelled:
                print(f'[{task_id}] Cancellation received; resumable files are being retained in .beans.')
            else:
                print(f'[{task_id}] Download failed: {exc}')
        finally:
            task_temp_dir = nonlocal_paths.get('task_temp_dir')
            end_status = nonlocal_paths.get('end_status')
            # A successful complete download no longer needs cached fragments/parts.
            # A cancelled or failed task keeps its cache for up to 30 days.
            if task_temp_dir and end_status == 'completed':
                shutil.rmtree(task_temp_dir, ignore_errors=True)
                shutil.rmtree(task_temp_dir + '_fresh', ignore_errors=True)
            with TASKS_LOCK:
                ACTIVE_PROCESSES.pop(task_id, None)
                CANCEL_EVENTS.pop(task_id, None)
                if state.CURRENT_TASK_ID == task_id:
                    state.CURRENT_TASK_ID = next(
                        (other_id for other_id, other in TASKS.items()
                         if other_id != task_id and other.get('status') not in TERMINAL_TASK_STATUSES),
                        None,
                    )
                # Publish terminal status only after cache handling and releasing the active slot.
                if end_status:
                    TASKS[task_id].update({
                        'status': end_status,
                        'error': nonlocal_paths.get('end_error'),
                        'filename': nonlocal_paths.get('end_filename'),
                    })
                    if end_status == 'completed':
                        TASKS[task_id]['percent'] = '100%'
                        TASKS[task_id]['overall_percent'] = '100%'
                        TASKS[task_id]['progress_floor'] = 100.0
                        TASKS[task_id]['subtitles_embedded'] = bool(nonlocal_paths.get('end_subtitle_notice') and 'embedded successfully' in nonlocal_paths.get('end_subtitle_notice', '').lower())
                        TASKS[task_id]['subtitle_notice'] = nonlocal_paths.get('end_subtitle_notice')
                    if end_status == 'cancelled':
                        print(f'[{task_id}] Cancellation complete; active slot released; partial files retained in .beans/{cache_key}.')
                    upsert_download_history(TASKS[task_id])

            if slot_held:
                DOWNLOAD_SLOTS.release()
                slot_held = False


    threading.Thread(target=worker, daemon=True).start()
    return jsonify({'success': True, 'task_id': task_id, 'status': 'starting' if slot_acquired else 'queued'})



@app.route('/api/cancel', methods=['POST'])
def cancel_download():
    """Request cancellation of one specific task; do not pretend it has stopped yet."""
    data = request.get_json(silent=True) or {}
    requested_id = str(data.get('task_id') or state.CURRENT_TASK_ID or '')
    process = None

    with TASKS_LOCK:
        task = TASKS.get(requested_id)
        if not task:
            return jsonify({'success': False, 'error': 'No active download task was found.'}), 404
        if task.get('status') in TERMINAL_TASK_STATUSES:
            return jsonify({'success': True, 'task_id': requested_id,
                            'status': task.get('status'), 'already_finished': True})

        task['cancelled'] = True
        task['status'] = 'cancelling'
        task['error'] = None
        event = CANCEL_EVENTS.get(requested_id)
        if event:
            event.set()
        process = ACTIVE_PROCESSES.get(requested_id)
        print(f'[{requested_id}] Cancellation requested by user.')

    # FFmpeg can be terminated directly. yt-dlp's library worker checks the
    # same cancellation flag in progress hooks and exits at its next callback.
    if process and process.poll() is None:
        try:
            process.terminate()
        except OSError:
            pass

    return jsonify({'success': True, 'task_id': requested_id, 'status': 'cancelling'})


__all__ = [_n for _n in dir() if not _n.startswith('__')]
