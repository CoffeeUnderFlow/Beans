# Beans Extractor — Copyright (C) 2026 CoffeeUnderFlow. Licensed under the GNU GPL v2. See LICENSE.

import sys

# Helper mode: the installed .exe also runs gallery-dl (see extract_images).
# This must stay at the very top, before any other startup code, so the helper
# process never touches the app's history or starts a window.
if len(sys.argv) > 1 and sys.argv[1] == '--gallery-dl':
    import io
    for _name, _fd in (('stdout', 1), ('stderr', 2)):
        try:
            setattr(sys, _name, io.TextIOWrapper(io.FileIO(_fd, 'w', closefd=False),
                                                  encoding='utf-8', errors='replace', line_buffering=True))
        except OSError:
            setattr(sys, _name, io.StringIO())
    sys.argv = ['gallery-dl'] + sys.argv[2:]
    import gallery_dl
    sys.exit(gallery_dl.main())

# ---- Downloader engine (yt-dlp) override ------------------------------------

import os
import time
import threading
import webview

import core                      # loads the engine first, then settings, state, history
from core import app, pick_free_port, ALLOWED_HOSTS, BASE_DIR
import cleanup                   # purges old partial files and starts the daily cleaner
import routes                    # noqa: F401  (registers every API route)

if __name__ == '__main__':
    import threading

    if os.environ.get('BEANS_RESTARTED'):
        # Restarted by the app itself: wait for the previous copy to release port 5000.
        import socket as _socket
        for _ in range(100):
            with _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM) as probe:
                if probe.connect_ex(('127.0.0.1', 5000)) != 0:
                    break
            time.sleep(0.1)

    PORT = pick_free_port()
    ALLOWED_HOSTS.clear()
    ALLOWED_HOSTS.update({f'127.0.0.1:{PORT}', f'localhost:{PORT}'})

    flask_thread = threading.Thread(
        target=lambda: app.run(
            host='127.0.0.1',
            port=PORT,
            debug=False,
            use_reloader=False
        ),
        daemon=True
    )
    flask_thread.start()

    import socket
    for _ in range(50):
        try:
            with socket.create_connection(('127.0.0.1', PORT), timeout=0.2):
                break
        except OSError:
            time.sleep(0.1)

    window = webview.create_window(
        'Beans Extractor',
        f'http://127.0.0.1:{PORT}',
        width=1024,
        height=768,
        resizable=True
    )

    webview.start(icon=os.path.join(BASE_DIR, 'icon.ico'))
