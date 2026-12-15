# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.
"""Subtitle selection and embedding."""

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

# 6.   ==============================      METADATA INSPECTION ENDPOINT      ==========================================

SUBTITLE_LANGUAGE_NAMES = {
    'en': 'English', 'hi': 'Hindi', 'es': 'Spanish', 'fr': 'French',
    'de': 'German', 'pt': 'Portuguese', 'ar': 'Arabic', 'bn': 'Bengali',
    'zh-Hans': 'Chinese (Simplified)', 'zh-Hant': 'Chinese (Traditional)',
    'ja': 'Japanese', 'ko': 'Korean', 'ru': 'Russian', 'it': 'Italian',
    'ur': 'Urdu', 'pa': 'Punjabi', 'ta': 'Tamil', 'te': 'Telugu',
    'mr': 'Marathi', 'id': 'Indonesian', 'tr': 'Turkish', 'vi': 'Vietnamese',
    'th': 'Thai', 'nl': 'Dutch', 'pl': 'Polish', 'sv': 'Swedish',
    'uk': 'Ukrainian', 'fa': 'Persian', 'el': 'Greek', 'he': 'Hebrew',
}


def resolve_subtitle_language(available, preferred):
    """Return one matching language code without downloading/listing subtitles."""
    if not isinstance(available, dict) or not available:
        return None

    preferred_norm = str(preferred or 'en').strip().lower().replace('_', '-')
    codes = list(available.keys())
    normalized = {str(code).lower().replace('_', '-'): code for code in codes}

    # Exact match first.
    if preferred_norm in normalized:
        return normalized[preferred_norm]

    # Chinese has common alternate codes across uploaders.
    if preferred_norm == 'zh-hans':
        aliases = ('zh-cn', 'zh-sg', 'zh-hans')
        for alias in aliases:
            if alias in normalized:
                return normalized[alias]
    elif preferred_norm == 'zh-hant':
        aliases = ('zh-tw', 'zh-hk', 'zh-mo', 'zh-hant')
        for alias in aliases:
            if alias in normalized:
                return normalized[alias]

    # Match regional / YouTube variants (e.g. en-US, en-orig) for the selected base language.
    base = preferred_norm.split('-', 1)[0]
    matches = [code for code in codes
               if str(code).lower().replace('_', '-').split('-', 1)[0] == base]
    if matches:
        matches.sort(key=lambda code: (str(code).lower() != base, len(str(code)), str(code)))
        return matches[0]
    return None


def find_selected_subtitle_track(info, preferred_language):
    """Prefer creator-provided captions; use auto captions only as fallback."""
    manual = info.get('subtitles') or {}
    manual_code = resolve_subtitle_language(manual, preferred_language)
    if manual_code:
        return {'source': 'manual', 'code': manual_code}

    automatic = info.get('automatic_captions') or info.get('automatic_subtitles') or {}
    automatic_code = resolve_subtitle_language(automatic, preferred_language)
    if automatic_code:
        # Prefer the original-language track ('en-orig'); the translated copy ('en') is often refused.
        original_code = f"{str(automatic_code).split('-', 1)[0]}-orig"
        if original_code in automatic:
            automatic_code = original_code
        return {'source': 'automatic', 'code': automatic_code}
    return None


SUBTITLE_EXTENSIONS = {'.srt', '.vtt', '.ass', '.ssa', '.ttml', '.srv1', '.srv2', '.srv3'}


def find_subtitle_files(directory):
    """Return subtitle files produced in this task's private temporary directory."""
    found = []
    try:
        for filename in os.listdir(directory):
            full_path = os.path.join(directory, filename)
            if os.path.isfile(full_path) and os.path.splitext(filename)[1].lower() in SUBTITLE_EXTENSIONS:
                found.append(full_path)
    except OSError:
        pass
    return sorted(found, key=os.path.getmtime, reverse=True)


def probe_subtitle_stream(video_path):
    """Return True/False when ffprobe can verify a subtitle stream, otherwise None."""
    ffprobe = find_program('ffprobe')
    if not ffprobe:
        return None
    try:
        result = subprocess.run(
            [ffprobe, '-v', 'error', '-select_streams', 's',
             '-show_entries', 'stream=index,codec_name:stream_tags=language',
             '-of', 'json', video_path],
            capture_output=True, text=True, timeout=30, check=False
        )
        if result.returncode != 0:
            print(f'[Subtitle verification] ffprobe returned: {result.stderr.strip()}')
            return None
        payload = json.loads(result.stdout or '{}')
        return bool(payload.get('streams'))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f'[Subtitle verification] Could not verify subtitle stream: {exc}')
        return None


def ffmpeg_language_code(language_code):
    """Convert common BCP-47 codes to ISO-639-2 values commonly used in MP4."""
    base = str(language_code or '').lower().replace('_', '-').split('-', 1)[0]
    return {
        'en': 'eng', 'hi': 'hin', 'es': 'spa', 'fr': 'fra', 'de': 'deu',
        'pt': 'por', 'ar': 'ara', 'bn': 'ben', 'zh': 'zho', 'ja': 'jpn',
        'ko': 'kor', 'ru': 'rus', 'it': 'ita', 'ur': 'urd', 'pa': 'pan',
        'ta': 'tam', 'te': 'tel', 'mr': 'mar', 'id': 'ind', 'tr': 'tur',
        'vi': 'vie', 'th': 'tha', 'nl': 'nld', 'pl': 'pol', 'sv': 'swe',
        'uk': 'ukr', 'fa': 'fas', 'el': 'ell', 'he': 'heb',
    }.get(base, base[:3] if base else 'und')


def embed_subtitle_file(video_path, subtitle_path, language_code, language_name, task_id):
    """Mux exactly one selected subtitle into the downloaded video and verify it."""
    ffmpeg = find_program('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('FFmpeg was not found, so subtitles could not be embedded.')

    video_ext = os.path.splitext(video_path)[1].lower()
    if video_ext in ('.mp4', '.m4v', '.mov'):
        subtitle_codec = 'mov_text'
    elif video_ext == '.mkv':
        subtitle_codec = 'srt'
    elif video_ext == '.webm':
        subtitle_codec = 'webvtt'
    else:
        raise RuntimeError(f'Subtitle embedding is not supported for the output container {video_ext or "(unknown)"}.')

    root, ext = os.path.splitext(video_path)
    temp_path = f'{root}.subtitle-temp-{task_id}{ext}'
    language_tag = ffmpeg_language_code(language_code)
    command = [
        ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
        '-i', video_path, '-i', subtitle_path,
        '-map', '0:v:0', '-map', '0:a?', '-map', '1:0',
        '-map_metadata', '0', '-map_chapters', '0',
        '-c:v', 'copy', '-c:a', 'copy', '-c:s', subtitle_codec,
        '-metadata:s:s:0', f'language={language_tag}',
        '-metadata:s:s:0', f'title={language_name}',
        '-disposition:s:0', 'default',
    ]
    if video_ext in ('.mp4', '.m4v', '.mov'):
        command.extend(['-movflags', '+faststart'])
    command.append(temp_path)

    log_path = temp_path + '.ffmpeg.log'
    process = None
    try:
        raise_if_cancelled(task_id)
        # Send stderr to a file instead of PIPE to avoid a full-pipe deadlock.
        with open(log_path, 'w', encoding='utf-8', errors='replace') as log_file:
            process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=log_file)
            with TASKS_LOCK:
                ACTIVE_PROCESSES[task_id] = process
            started = time.monotonic()
            while process.poll() is None:
                if task_cancel_requested(task_id):
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=3)
                    raise DownloadCancelled('Download cancelled by user.')
                if time.monotonic() - started > 900:
                    process.kill()
                    process.wait(timeout=3)
                    raise RuntimeError('FFmpeg subtitle embedding timed out after 15 minutes.')
                time.sleep(0.15)
            return_code = process.returncode
        with TASKS_LOCK:
            if ACTIVE_PROCESSES.get(task_id) is process:
                ACTIVE_PROCESSES.pop(task_id, None)
        details = ''
        try:
            details = Path(log_path).read_text(encoding='utf-8', errors='replace').strip()
        except OSError:
            pass
        if return_code != 0 or not os.path.isfile(temp_path) or os.path.getsize(temp_path) == 0:
            raise RuntimeError('FFmpeg could not embed the selected subtitles.' + (f' Details: {details[-1200:]}' if details else ''))

        raise_if_cancelled(task_id)
        # Verify the temporary result before replacing the original video.
        verified = probe_subtitle_stream(temp_path)
        if verified is False:
            raise RuntimeError('FFmpeg finished, but ffprobe could not find an embedded subtitle stream.')
        raise_if_cancelled(task_id)
        os.replace(temp_path, video_path)
        if verified is None:
            print(f'[{task_id}] FFmpeg completed subtitle muxing; ffprobe was unavailable for verification.')
        else:
            print(f'[{task_id}] Verified embedded subtitle stream: {language_tag} ({language_name}).')
    finally:
        with TASKS_LOCK:
            if process and ACTIVE_PROCESSES.get(task_id) is process:
                ACTIVE_PROCESSES.pop(task_id, None)
        for cleanup_path in (temp_path, log_path):
            try:
                if os.path.exists(cleanup_path):
                    os.remove(cleanup_path)
            except OSError:
                pass


class SubtitleAwareLogger:
    """Capture subtitle rate-limit errors while keeping useful subtitle logs visible."""
    def __init__(self):
        self.subtitle_rate_limited = False

    def debug(self, message):
        text = str(message)
        lowered = text.lower()
        if any(token in lowered for token in ('subtitle', 'embed', 'ffmpeg')):
            print(f'[yt-dlp debug] {text}')

    def warning(self, message):
        text = str(message)
        print(f'[yt-dlp warning] {text}')
        self._check_rate_limit(text)

    def error(self, message):
        text = str(message)
        print(f'[yt-dlp error] {text}')
        self._check_rate_limit(text)

    def _check_rate_limit(self, text):
        lowered = str(text).lower()
        if ('subtitle' in lowered or 'caption' in lowered) and ('429' in lowered or 'too many requests' in lowered):
            self.subtitle_rate_limited = True




__all__ = [_n for _n in dir() if not _n.startswith('__')]
