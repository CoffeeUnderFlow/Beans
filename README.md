<p align="center">
  <img src="assets/logo.png" alt="Beans Extractor logo" width="128" height="128">
</p>

<h1 align="center">Beans Extractor</h1>

<p align="center">
  <strong>Paste a link. Get the file.</strong><br>
  A free, open-source media downloader for Windows: video, audio and images from almost anywhere.
</p>

<p align="center">
  <a href="https://github.com/CoffeeUnderFlow/Beans/releases/latest">Download</a> &bull;
  <a href="#features">Features</a> &bull;
  <a href="#using-it">Using it</a> &bull;
  <a href="#troubleshooting">Troubleshooting</a> &bull;
  <a href="#run-from-source">Run from source</a> &bull;
  <a href="#build-the-installer">Build</a>
</p>

---

> **Legal notice:** Only download content you own, have permission to download, or are otherwise legally allowed to save. Respect each website's terms of service and creators' rights.

---

## Download

Get **BeansExtractor-x.y.z-Setup.exe** from the [latest release](https://github.com/CoffeeUnderFlow/Beans/releases/latest) and run it. It includes everything the app needs, including FFmpeg. Windows may show a SmartScreen warning because the installer is not code-signed: choose **More info → Run anyway**.

Requires Windows 10 or 11 (64-bit).

## Features

- **Preview before you download.** Paste a link and see the title, thumbnail and available formats first. A ✕ next to the loading pill stops a slow check.
- **Video, audio and images.** Pick a resolution, extract MP3 audio with tags and cover art, or choose images from a gallery.
- **Playlists.** Choose which items to download. Files are sorted into `Video`, `Audio` and `Images` folders inside your download folder.
- **Subtitles.** Optionally download and embed subtitles in your preferred language.
- **Queue and progress.** Live progress, cancel, retry failed downloads, and a history that never deletes your files.
- **Parallel downloads.** Run 1 to 4 downloads at once (default 2). More is not always faster; some sites limit it.
- **Stays up to date.** Checks for new app versions and updates its downloader engine (yt-dlp) from inside the app, because sites change often. Engine updates show a window with a short "what's new" and a Restart step.
- **Private by design.** Everything runs on your PC. The app only contacts the sites you paste, plus GitHub and PyPI for update checks.
- **Cookies.** Optional `cookies.txt` (Netscape format) for content that needs you to be signed in. You can remove it again in Settings.
- **Dark and light themes**, a Restart button, and built-in Troubleshooting and Licenses pages.

Supported sites depend on [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [gallery-dl](https://github.com/mikf/gallery-dl) and on the sites themselves. Not every link is guaranteed to work.

## Using it

1. Open Beans Extractor.
2. Paste a media link and press **Extract**.
3. Choose a format: a video resolution, audio only (MP3), or the images you want.
4. Press **Download**. Progress shows in the Downloads panel.
5. Use **Settings** to change the download folder, subtitles, theme, parallel downloads or cookies.

Right-click the link field for a quick **Paste**.

## Troubleshooting

| Problem | What to try |
|---|---|
| A download fails or a site stopped working | Settings → About → update the downloader engine, then restart the app |
| "Sign in" or "age-restricted" errors | Upload a `cookies.txt` from your browser in Settings → Preferences |
| Nothing happens after pasting | Check the link opens in your browser; stop a slow check with the ✕ and retry |
| Slow or failing downloads | Lower "Parallel downloads" in Settings |
| Can't find a file | Open the Downloads panel and use the folder icon on the finished item |
| App looks stuck | Use the Restart button in the sidebar |

Still stuck? [Report a problem](https://github.com/CoffeeUnderFlow/Beans/issues) with the error message and your app version.

## Your data

Settings and history are stored separately from the program, in:

```text
%APPDATA%\Beans Extractor\
```

| File | Purpose |
|---|---|
| `settings.json` | Preferences (download folder, subtitles, parallel downloads) |
| `url_history.json` | Recently extracted links |
| `download_history.json` | Past downloads |
| `cookies.txt` | Optional sign-in cookies (keep private) |

Reinstalling or updating keeps this folder. On uninstall the installer asks whether to delete it (default: keep).

## Run from source

Requirements: Windows 10/11, Python 3.10 or newer, and FFmpeg (`ffmpeg` and `ffprobe`) on your PATH or next to `app.py`.

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python app.py
```

`requirements.txt` includes `yt-dlp[curl-cffi]` (needed for sites such as TikTok that check for a real browser).

## Build the installer

You need [PyInstaller](https://pyinstaller.org/) and [Inno Setup](https://jrsoftware.org/isinfo.php) (7.x).

```powershell
python -m PyInstaller BeansExtractor.spec --noconfirm --clean
```

This creates `dist\BeansExtractor\`. Then compile `installer.iss` in Inno Setup to get `Output\BeansExtractor-<version>-Setup.exe`. Place `ffmpeg.exe` in the project folder first so it is bundled. **Always rebuild with PyInstaller before compiling the installer**; Inno Setup only packs what is in `dist\`.

Release checklist and architecture notes are in [agent.md](agent.md).

## Project layout

```text
Beans-Extractor/
├── app.py                    # Startup: window, Flask thread, port
├── core.py                   # Re-exports the base modules
├── config.py  state.py  engine.py  errors.py  system.py
├── history.py  security.py   # Base layer
├── cleanup.py  ytdlp_opts.py  subtitles.py
├── extractors.py             # gallery-dl, playlists, link inspection
├── downloader.py             # Download worker and cancel
├── routes/                   # Flask routes (engine, inspect, settings, history, system)
├── templates/                # index.html, sidebar.html
├── static/                   # main.js, sidebar.js, style.css, sidebar.css
├── BeansExtractor.spec       # PyInstaller build
├── installer.iss  wizard/    # Inno Setup script and wizard images
├── LICENSE                   # GPL-2.0-only
├── THIRD_PARTY_NOTICES.md
├── licenses/GPL-3.0.txt      # Licence of the bundled FFmpeg build
└── assets/                   # Logo and README images
```

## Licence

Beans Extractor is licensed under **GPL-2.0-only**. See [LICENSE](LICENSE).
It uses and ships other software under their own licences, including FFmpeg (GPL-3.0-or-later), gallery-dl (GPL-2.0), and yt-dlp (Unlicense). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Disclaimer

Provided as is, without warranty. Extractors and websites change often. You are responsible for following the law, each site's terms, and content copyright.

---

<p align="center">
  Made by <a href="https://coffeeunderflow.in/">CoffeeUnderFlow</a>
</p>
