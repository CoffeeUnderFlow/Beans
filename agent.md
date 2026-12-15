# agent.md — how Beans Extractor works

A working guide for the author and for Claude. Read this first before changing anything.

## What it is
Windows desktop media downloader. A **Flask** server on `127.0.0.1:5000` (port auto-picked if busy) shown inside a **pywebview** window. Downloads use **yt-dlp** (most sites), **gallery-dl** (images), **FFmpeg** (merge/convert), **curl_cffi** (TikTok). Author: CoffeeUnderFlow. License: GPL-2.0-only. Repo: `CoffeeUnderFlow/Beans-Extractor`.

## Owner preferences (important)
- Short answers. Patches as scripts or complete files, never half snippets.
- The user edits label text in `main.js`, `sidebar.js`, `sidebar.html`, `style.css`: do not overwrite those files blindly; ask or patch.
- Uninstall must keep user data unless the user chooses otherwise. `cookies.txt` is private.
- No pulsing/cheap-looking UI, no native `confirm()`: use `beansConfirm()`.

## Backend modules (import order = layers)
| Layer | Files | Role |
|---|---|---|
| Base | `engine.py` | yt-dlp wheel override (engine updates) |
| | `config.py` | `APP_VERSION`, `GITHUB_REPO`, paths, `CONFIG`, `clamp_parallel` |
| | `state.py` | Flask `app`, `TASKS`, locks, `DownloadLimiter`, `CURRENT_TASK_ID` |
| | `errors.py`, `system.py`, `history.py`, `security.py` | friendly errors, OS helpers, history JSON, host/Origin check |
| | `core.py` | re-exports the base layer |
| Features | `cleanup.py`, `ytdlp_opts.py`, `subtitles.py`, `extractors.py`, `downloader.py` | cache cleanup, yt-dlp options, subtitles, link inspection/playlists/gallery-dl, download worker |
| Routes | `routes/*.py` | attach to the one `app` from `state.py` |
| Start | `app.py` | `--gallery-dl` guard first, then imports, then window |

Every module ends with `__all__ = [...]` and modules use `from x import *`. Gotcha: `CURRENT_TASK_ID` is reassigned, so use `state.CURRENT_TASK_ID`. PyInstaller finds modules through the imports in `app.py`.

## API routes
`/` · `/api/ping` · `/api/inspect` (+`/cancel`, 60 s timeout, 499 cancel / 504 timeout) · `/api/active-count` · `/api/download` · `/api/cancel` · `/api/progress/<id>` · `/api/reveal/<id>` · `/api/serve/<id>` · `/api/history/urls|downloads` · `/api/settings` · `/api/theme` · `/api/select-folder` · `/api/clipboard` · `/api/cookies` (+`/status`) · `/api/engine` (+`/check`, `/update`) · `/api/update-check` · `/api/restart` · `/api/license-files` (+`/open`)

## Download flow
1. `/api/inspect` runs `_inspect_url` in a background thread (cancelable) → title, thumbnail, formats or playlist entries.
2. `/api/download` creates a task and a worker. Queue is FIFO. `DownloadLimiter` allows `max_parallel` (1–4, default 2) at once and is resizable live.
3. Output goes to `Video\`, `Audio\`, `Images\` under the download folder (playlists: `Video\<playlist>`).
4. Progress is polled via `/api/progress`. Cancel uses `CANCEL_EVENTS`.

## Front end
- `index.html` includes `sidebar.html`. Scripts: `main.js` (home, extract, formats, settings save, parallel stepper) and `sidebar.js` (navigation, drawer, Settings, About, update dialog, toasts, confirm dialog).
- Tokens and layout live in `sidebar.css`; keep the "RESPONSIVE — must stay LAST" block last.
- Update dialog styles are injected from JS (`#beans-upd-style`). Engine update cannot be dismissed (minimize → bottom chip); app update has "Not now" (stored per version in localStorage `beans-app-bar-dismissed`).
- Settings tabs: Preferences, About (+ legal pages: Privacy, Terms, Licenses, Troubleshooting reuse the legal template mechanism).
- Update notes: app notes come from the GitHub release body (≤6 plain lines), so write release notes as short bullets.

## Data
`%APPDATA%\Beans Extractor\`: `settings.json`, `url_history.json`, `download_history.json`, `cookies.txt`. Install folder holds the exe, `_internal`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `licenses\`.

## Build and release
1. Set the version in **two** places: `APP_VERSION` in `config.py` and `#define MyAppVersion` in `installer.iss`.
2. `python -m PyInstaller BeansExtractor.spec --noconfirm --clean` (rebuild every time; Inno only packs `dist\`).
3. Run `dist\BeansExtractor\BeansExtractor.exe` and smoke test.
4. Compile `installer.iss` (Inno Setup 7.x; dark mode via `WizardStyle=modern dynamic`, dark images via the `...DynamicDark` directives).
5. Uninstall the old app, install the new one, re-test.
6. Commit, tag `vX.Y.Z`, create the GitHub release, attach `BeansExtractor-X.Y.Z-Setup.exe`, paste the notes from `RELEASE_NOTES_X.Y.Z.md`.
7. On an older install: Settings → About → Check for updates must show the new version and notes.

## Smoke test list
Extract a normal link · ✕ stops a slow check · playlist into `Video\<name>` · images into `Images` · parallel setting survives restart · theme only via the switch · About, Troubleshooting, Licenses (file rows open) · cookies upload/remove · Restart · engine update dialog (same size in every stage) · uninstall keeps data.

## Known gaps / ideas
Stop on a slow gallery-dl process not fully verified · installer not code-signed (SmartScreen warning) · MAX_PATH check on long names · sign-in-required error could be clearer · YouTube Music audio-first idea · THIRD_PARTY_NOTICES table · long worker closure in `downloader.py` could become a function.

## Testing notes (for Claude)
Cloud sandbox cannot run the Windows build. Use Playwright with stubbed routes for UI, Flask test client with a yt-dlp stub for the backend, and an AST undefined-name check after any split. Never claim the real app was seen; the user tests the installed exe.
