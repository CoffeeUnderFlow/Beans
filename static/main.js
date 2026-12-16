/* Beans Extractor — extractor page logic (inspect, format pick, start download, settings). */

let activeMedia = null;
let errorTimeout = null;
let imageGallery = [];
let currentImageIndex = 0;
let selectedImageIndexes = new Set();
let selectedFormat = { mode: 'video', height: null };

const $ = id => document.getElementById(id);
const ANSI_PATTERN = /\x1B\[[0-?]*[ -\/]*[@-~]/g;

const settingsOpen = () => $('settings-modal')?.style.display === 'flex';

/* ---------- Errors ----------
   While the settings modal is open the page banner is hidden behind its backdrop,
   so errors are shown inside the modal instead. */

const clearError = () => {
    clearTimeout(errorTimeout);
    const banner = $('error-banner');
    if (banner) banner.style.display = 'none';
    const modalError = $('settings-error');
    if (modalError) modalError.hidden = true;
};

const showError = msg => {
    clearError();
    const text = String(msg).replace(ANSI_PATTERN, '');
    if (settingsOpen() && $('settings-error')) {
        $('settings-error').textContent = text;
        $('settings-error').hidden = false;
    } else if (window.beansToast) {
        window.beansToast(text, 'error', 7000);
        return;
    } else if ($('error-banner')) {
        $('error-banner').textContent = text;
        $('error-banner').style.display = 'block';
    } else {
        return;
    }
    errorTimeout = setTimeout(clearError, 5000);
};

const getJsonResponse = async response => {
    let data;
    try {
        data = await response.json();
    } catch {
        throw new Error(`Backend returned invalid JSON (HTTP ${response.status})`);
    }
    if (!response.ok) {
        const error = new Error(data?.error || `Backend request failed (HTTP ${response.status})`);
        error.code = data?.code;
        throw error;
    }
    return data;
};

const formatDuration = value => {
    const total = Number(value || 0);
    if (!total) return '0:00';
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = Math.floor(total % 60);
    return h
        ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
        : `${m}:${String(s).padStart(2, '0')}`;
};

/* In-app confirm dialog: await beansConfirm({ title, message, confirmText, danger }) → true/false */
const beansConfirm = ({ title = 'Are you sure?', message = '', confirmText = 'Confirm', cancelText = 'Cancel', danger = false } = {}) =>
    new Promise(resolve => {
        const prevFocus = document.activeElement;
        const wrap = document.createElement('div');
        wrap.className = 'beans-confirm-backdrop';
        wrap.innerHTML = `
            <div class="beans-confirm" role="alertdialog" aria-modal="true" aria-labelledby="beans-confirm-title">
                <h4 id="beans-confirm-title"></h4>
                <p></p>
                <div class="beans-confirm-actions">
                    <button type="button" class="beans-settings-button" data-act="no"></button>
                    <button type="button" class="beans-confirm-ok" data-act="yes"></button>
                </div>
            </div>`;
        wrap.querySelector('h4').textContent = title;
        wrap.querySelector('p').textContent = message;
        wrap.querySelector('[data-act="no"]').textContent = cancelText;
        const ok = wrap.querySelector('[data-act="yes"]');
        ok.textContent = confirmText;
        if (danger) ok.classList.add('is-danger');

        const close = result => {
            document.removeEventListener('keydown', onKey, true);
            wrap.classList.add('is-leaving');
            setTimeout(() => wrap.remove(), 120);
            prevFocus?.focus?.();
            resolve(result);
        };
        const onKey = e => {
            if (e.key === 'Escape') { e.stopPropagation(); close(false); }
            if (e.key === 'Enter') { e.preventDefault(); close(true); }
        };
        wrap.addEventListener('click', e => {
            if (e.target === wrap) close(false);
            const act = e.target.closest('[data-act]')?.dataset.act;
            if (act) close(act === 'yes');
        });
        document.addEventListener('keydown', onKey, true);
        document.body.appendChild(wrap);
        ok.focus();
    });
window.beansConfirm = beansConfirm;

/* ---------- Connection status ----------
   The browser's online flag can say "online" on a dead wifi, so the backend is asked as well. */

let offlineTimer = null;
const setOfflineBanner = on => { if ($('beans-offline')) $('beans-offline').hidden = !on; };
const clearOffline = () => {
    setOfflineBanner(false);
    clearInterval(offlineTimer);
    offlineTimer = null;
};
const checkOnline = async () => {
    try {
        const data = await (await fetch('/api/ping', { cache: 'no-store' })).json();
        if (data.online) clearOffline();
    } catch { /* keep the banner */ }
};
const markOffline = () => {
    setOfflineBanner(true);
    if (!offlineTimer) offlineTimer = setInterval(checkOnline, 4000);
};
window.addEventListener('offline', markOffline);
window.addEventListener('online', checkOnline);
if (navigator.onLine === false) markOffline();

/* ---------- Step 1: inspect URL (with Stop) ---------- */

let inspectController = null;
let inspectId = null;

const stopInspect = () => {
    if (!inspectController) return;
    fetch('/api/inspect/cancel', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ request_id: inspectId })
    }).catch(() => {});
    inspectController.abort();
};

// ✕ button next to the Extract pill (and Esc) stops the lookup.
$('inspect-stop')?.addEventListener('click', stopInspect);
document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && inspectController) stopInspect();
});

$('inspect-form')?.addEventListener('submit', async e => {
    e.preventDefault();
    if (inspectController) return;
    clearError();

    const input = $('url-input');
    const url = input?.value.trim();
    const btn = $('inspect-btn');

    if (!url) {
        await pasteFromClipboard();   // empty field: the button acts as Paste
        return;
    }

    inspectId = (window.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`);
    inspectController = new AbortController();

    if (btn) {
        btn.disabled = true;
        $('btn-text').style.display = 'none';
        $('btn-loader').style.display = 'flex';
    }
    $('inspect-stop').hidden = false;
    if (input) input.readOnly = true;
    syncInspectButton();

    try {
        const response = await fetch('/api/inspect', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url, request_id: inspectId }),
            signal: inspectController.signal
        });
        const data = await getJsonResponse(response);
        if (!data.success || !data.data) throw new Error(data.error || 'Failed to extract metadata.');

        activeMedia = { ...data.data, original_url: data.data.original_url || url };

        $('phase-2').style.display = 'none';
        $('phase-3').style.display = 'block';
        renderDashboard(activeMedia);
    } catch (err) {
        if (err.name === 'AbortError') return;   // stopped by the user: nothing to report
        console.error('[Inspect] Error:', err);
        showError(err.message || 'Failed to contact engine.');
        input?.select();
    } finally {
        inspectController = null;
        if (btn) {
            btn.disabled = false;
            $('btn-text').style.display = '';
            $('btn-loader').style.display = 'none';
        }
        $('inspect-stop').hidden = true;
        if (input) input.readOnly = false;
        syncInspectButton();
    }
});

/* ---------- Step 2: render ---------- */

const renderDashboard = media => {
    const isPlaylist = media.type === 'playlist';
    const isImg = !isPlaylist && media.formats?.[0]?.format_id?.startsWith('image_');
    $('video-ui').style.display = (!isPlaylist && !isImg) ? 'block' : 'none';
    $('image-ui').style.display = isImg ? 'block' : 'none';
    $('playlist-ui').style.display = isPlaylist ? 'block' : 'none';
    if (isPlaylist) renderPlaylistUI(media);
    else if (isImg) renderImageUI(media.formats || []);
    else renderVideoUI(media);
};

// YouTube Music links are about audio, so MP3 is preselected for them.
const isMusicLink = url => {
    try { return new URL(url).hostname === 'music.youtube.com'; } catch { return false; }
};

const selectPill = (el, mode, height) => {
    document.querySelectorAll('#quality-grid .pill-btn').forEach(b => b.classList.remove('active'));
    el.classList.add('active');
    selectedFormat = { mode, height };
};

const showImage = (img, src) => {
    img.classList.add('is-loading');
    img.removeAttribute('src');
    img.onload = img.onerror = () => img.classList.remove('is-loading');
    if (src) img.src = src;
    else img.classList.remove('is-loading');
};

const renderVideoUI = media => {
    showImage($('meta-thumb'), media.thumbnail);
    $('meta-title').textContent = media.title || 'Unknown Title';
    $('meta-duration').textContent = `Duration: ${formatDuration(media.duration)}`;

    const grid = $('quality-grid');
    grid.innerHTML = '';

    const addPill = (text, cls, action) => {
        const pill = document.createElement('div');
        pill.className = cls;
        pill.textContent = text;
        pill.onclick = () => action(pill);
        grid.appendChild(pill);
    };

    // The backend already de-duplicates heights; just make sure the order is highest first.
    const formats = (media.formats || [])
        .map(f => ({ ...f, height: Number(f.height) || 0 }))
        .filter(f => f.height > 0)
        .sort((a, b) => b.height - a.height);

    if (formats.length) {
        formats.forEach((f, index) => {
            addPill(
                f.resolution || `${f.height}p`,
                `pill-btn ${index === 0 ? 'active' : ''}`,
                pill => selectPill(pill, 'video', f.height)
            );
        });
        selectedFormat = { mode: 'video', height: formats[0].height };
    } else {
        addPill('Best Quality', 'pill-btn active', pill => selectPill(pill, 'video', null));
        selectedFormat = { mode: 'video', height: null };
    }

    addPill('Audio·MP3', 'pill-btn audio', pill => selectPill(pill, 'mp3', null));
    if (isMusicLink(media.original_url)) selectPill(grid.querySelector('.pill-btn.audio'), 'mp3', null);
};

/* ---------- Image gallery ---------- */

const updateCarousel = idx => {
    if (!imageGallery[idx]) return;
    currentImageIndex = idx;
    showImage($('carousel-main-img'), imageGallery[idx].url);
    $('carousel-prev').disabled = idx === 0;
    $('carousel-next').disabled = idx === imageGallery.length - 1;
};

const updateMainDownloadButton = () => {
    const btn = $('dl-selected-btn');
    if (!btn) return;
    const count = selectedImageIndexes.size;
    btn.textContent = count ? `Download ${count} Image${count > 1 ? 's' : ''}` : 'Select an image to download';
    btn.disabled = !count;
};

const renderImageGrid = () => {
    const grid = $('image-grid');
    grid.innerHTML = '';

    imageGallery.forEach((_, i) => {
        const pill = document.createElement('div');
        pill.id = `img-pill-${i}`;
        pill.className = `pill-btn ${selectedImageIndexes.has(i) ? 'active' : ''}`;
        pill.textContent = `Image ${i + 1}`;
        pill.onclick = () => {
            if (selectedImageIndexes.has(i)) selectedImageIndexes.delete(i);
            else selectedImageIndexes.add(i);
            pill.classList.toggle('active');
            updateCarousel(i);
            updateMainDownloadButton();
        };
        grid.appendChild(pill);
    });

    if (imageGallery.length > 1) {
        const allPill = document.createElement('div');
        allPill.className = 'pill-btn';
        allPill.textContent = 'Select All';
        allPill.style.borderStyle = 'dashed';
        allPill.style.borderColor = 'var(--accent)';
        allPill.onclick = () => {
            const selectAll = selectedImageIndexes.size !== imageGallery.length;
            selectedImageIndexes.clear();
            imageGallery.forEach((_, i) => {
                if (selectAll) selectedImageIndexes.add(i);
                $(`img-pill-${i}`).classList.toggle('active', selectAll);
            });
            allPill.classList.toggle('active', selectAll);
            updateMainDownloadButton();
        };
        grid.appendChild(allPill);
    }
    updateMainDownloadButton();
};

const renderImageUI = formats => {
    imageGallery = formats;
    currentImageIndex = 0;
    selectedImageIndexes = new Set(formats.length ? [0] : []);

    const visibility = formats.length > 1 ? 'visible' : 'hidden';
    $('carousel-prev').style.visibility = visibility;
    $('carousel-next').style.visibility = visibility;
    $('carousel-prev').onclick = () => currentImageIndex > 0 && updateCarousel(currentImageIndex - 1);
    $('carousel-next').onclick = () => currentImageIndex < imageGallery.length - 1 && updateCarousel(currentImageIndex + 1);
    updateCarousel(0);
    renderImageGrid();
};

/* ---------- Playlist ---------- */

let playlistEntries = [];
let selectedPlaylist = new Set();
let playlistFormat = { mode: 'video', height: null };
let playlistTitle = '';

const PLAYLIST_QUALITIES = [
    { label: 'Best', mode: 'video', height: null },
    { label: '1080p', mode: 'video', height: 1080 },
    { label: '720p', mode: 'video', height: 720 },
    { label: '480p', mode: 'video', height: 480 },
    { label: '360p', mode: 'video', height: 360 },
    { label: 'Audio (MP3 + Cover)', mode: 'mp3', height: null, audio: true },
];

const updatePlaylistControls = () => {
    const count = selectedPlaylist.size;
    const btn = $('pl-download-btn');
    btn.textContent = count ? `Download ${count} video${count > 1 ? 's' : ''}` : 'Select a video to download';
    btn.disabled = !count;
    $('pl-toggle-all').textContent = count === playlistEntries.length ? 'Clear all' : 'Select all';
};

const setPlaylistRow = (row, index, on) => {
    if (on) selectedPlaylist.add(index);
    else selectedPlaylist.delete(index);
    row.classList.toggle('on', on);
    row.setAttribute('aria-checked', String(on));
};

const renderPlaylistUI = media => {
    playlistEntries = media.entries || [];
    selectedPlaylist = new Set(playlistEntries.map((_, i) => i));   // everything ticked by default
    playlistFormat = { mode: 'video', height: null };

    playlistTitle = media.title || 'Playlist';
    $('pl-title').textContent = playlistTitle;
    const bits = [`${media.count} video${media.count === 1 ? '' : 's'}`];
    if (media.uploader) bits.push(media.uploader);
    if (media.truncated) bits.push('first 300 shown');
    if (media.skipped) bits.push(`${media.skipped} unavailable hidden`);
    $('pl-sub').textContent = bits.join(' · ');

    const list = $('pl-list');
    list.innerHTML = '';
    list.scrollTop = 0;

    playlistEntries.forEach((entry, i) => {
        const row = document.createElement('div');
        row.className = 'pl-row on';
        row.setAttribute('role', 'checkbox');
        row.setAttribute('aria-checked', 'true');
        row.tabIndex = 0;

        const check = document.createElement('span');
        check.className = 'pl-check';

        const thumb = document.createElement('img');
        thumb.className = 'pl-thumb';
        thumb.loading = 'lazy';
        thumb.alt = '';
        if (entry.thumbnail) thumb.src = entry.thumbnail;

        const text = document.createElement('div');
        text.className = 'pl-text';
        const title = document.createElement('div');
        title.className = 'pl-row-title';
        title.textContent = entry.title;
        const meta = document.createElement('div');
        meta.className = 'pl-row-meta';
        meta.textContent = `${i + 1}${entry.duration ? ' · ' + formatDuration(entry.duration) : ''}`;
        text.append(title, meta);

        row.append(check, thumb, text);

        const toggle = () => {
            setPlaylistRow(row, i, !selectedPlaylist.has(i));
            updatePlaylistControls();
        };
        row.onclick = toggle;
        row.onkeydown = e => {
            if (e.key === ' ' || e.key === 'Enter') {
                e.preventDefault();
                toggle();
            }
        };
        list.appendChild(row);
    });

    $('pl-toggle-all').onclick = () => {
        const selectAll = selectedPlaylist.size !== playlistEntries.length;
        list.querySelectorAll('.pl-row').forEach((row, i) => setPlaylistRow(row, i, selectAll));
        updatePlaylistControls();
    };

    const grid = $('pl-quality');
    grid.innerHTML = '';
    const music = isMusicLink(media.original_url);
    PLAYLIST_QUALITIES.forEach((q, index) => {
        const pill = document.createElement('div');
        const preselected = music ? Boolean(q.audio) : index === 0;
        pill.className = `pill-btn${q.audio ? ' audio' : ''}${preselected ? ' active' : ''}`;
        if (preselected) playlistFormat = { mode: q.mode, height: q.height };
        pill.textContent = q.label;
        pill.onclick = () => {
            grid.querySelectorAll('.pill-btn').forEach(b => b.classList.remove('active'));
            pill.classList.add('active');
            playlistFormat = { mode: q.mode, height: q.height };
        };
        grid.appendChild(pill);
    });

    updatePlaylistControls();
};

// Each ticked video becomes a normal download; the server runs two at a time and queues the rest.
const triggerPlaylistDownload = async () => {
    clearError();
    const items = Array.from(selectedPlaylist).sort((a, b) => a - b).map(i => playlistEntries[i]);
    if (!items.length) {
        showError('No videos selected.');
        return;
    }

    const format = { ...playlistFormat };
    const folder = playlistTitle;
    resetToPhase2();
    openDownloadsDrawer();

    let failed = 0;
    let duplicates = 0;
    for (const item of items) {
        try {
            const response = await fetch('/api/download', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ url: item.url, title: item.title, mode: format.mode, height: format.height, playlist: folder })
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok || !data.success) {
                if (response.status === 409) duplicates++;
                else failed++;
            }
        } catch {
            failed++;
        }
    }

    if (failed) window.beansToast?.(`${failed} video${failed > 1 ? 's' : ''} couldn't be added.`, 'error', 7000);
    else if (duplicates) window.beansToast?.(`${duplicates} already in your downloads.`);
};


/* ---------- Start downloads ----------
   The server accepts the task and returns immediately. Progress, cancel and
   errors for a running task live in the Downloads drawer (sidebar.js). */

const openDownloadsDrawer = () => $('beans-downloads-button')?.click();

const triggerDownload = async () => {
    if (!activeMedia) {
        showError('Paste a link first.');
        return;
    }
    clearError();

    const btn = $('download-btn');
    if (btn) btn.disabled = true;

    try {
        const response = await fetch('/api/download', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url: activeMedia.original_url, ...selectedFormat })
        });
        const data = await getJsonResponse(response);
        if (!data.success || !data.task_id) throw new Error(data.error || 'Failed to start download.');

        resetToPhase2();
        openDownloadsDrawer();
    } catch (err) {
        showError(err.message || 'Failed to start download.');
    } finally {
        if (btn) btn.disabled = false;
    }
};

const triggerImageDownload = async () => {
    if (!activeMedia) {
        showError('No media has been analyzed yet.');
        return;
    }
    clearError();

    const indexes = Array.from(selectedImageIndexes).sort((a, b) => a - b);
    if (!indexes.length) {
        showError('No images selected.');
        return;
    }

    // Capture everything before the UI is reset.
    const pageUrl = activeMedia.original_url;
    const images = indexes.map(i => ({
        index: i,
        format_id: imageGallery[i].format_id,
        image_url: imageGallery[i].url
    }));

    // The server saves each image straight into the download folder (no browser
    // download step), and records success or failure in the Downloads drawer.
    images.forEach(async image => {
        try {
            const response = await fetch('/api/download', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    url: pageUrl,
                    mode: 'image',
                    format_id: image.format_id,
                    image_url: image.image_url
                })
            });
            await getJsonResponse(response);
        } catch (err) {
            console.error(`Image ${image.index + 1} download failed:`, err);
        }
    });

    resetToPhase2();
    openDownloadsDrawer();
};

const resetToPhase2 = () => {
    activeMedia = null;
    imageGallery = [];
    selectedImageIndexes = new Set();
    clearError();

    $('phase-2').style.display = 'block';
    $('phase-3').style.display = 'none';
    if ($('download-btn')) $('download-btn').disabled = false;

    const input = $('url-input');
    if (input) {
        input.value = '';
        input.focus();
    }
    syncInspectButton();
};

/* ---------- Paste / Extract / Clear button ----------
   Empty field: the main button says "Paste" and fills the field from the clipboard.
   With a link in the field it says "Extract". A small ✕ clears the link (hidden while a lookup runs). */

// "Clear" shows only while the whole link is selected, and never during a lookup
// (then only the ✕ Stop button sits beside the main button).
const syncInspectButton = () => {
    const input = $('url-input');
    const busy = Boolean(inspectController);
    const hasText = Boolean(input?.value.trim());
    if (!busy) $('btn-text').textContent = hasText ? 'Extract' : 'Paste';

    const clear = $('inspect-clear');
    const allSelected = Boolean(input?.value) && input.selectionStart === 0 && input.selectionEnd === input.value.length;
    const focused = document.activeElement === input || document.activeElement === clear;
    clear.hidden = busy || !(allSelected && focused);
};

const pasteFromClipboard = async () => {
    const input = $('url-input');
    try {
        const data = await getJsonResponse(await fetch('/api/clipboard', { cache: 'no-store' }));
        input.value = (data.text || '').trim();
    } catch {
        try {
            input.value = (await navigator.clipboard.readText()).trim();
        } catch {
            showError('Could not read the clipboard. Try Ctrl+V instead.');
        }
    }
    input.focus();
    syncInspectButton();
};

['input', 'select', 'keyup', 'mouseup', 'focus'].forEach(type => $('url-input')?.addEventListener(type, syncInspectButton));
document.addEventListener('selectionchange', syncInspectButton);
$('url-input')?.addEventListener('blur', () => setTimeout(syncInspectButton, 0));
$('inspect-clear')?.addEventListener('mousedown', e => e.preventDefault());   // keep the selection while clicking
$('inspect-clear')?.addEventListener('click', () => {
    const input = $('url-input');
    input.value = '';
    clearError();
    input.focus();
    syncInspectButton();
});

/* ---------- Settings ---------- */

const updateSubtitleLanguageVisibility = () => {
    const group = $('settings-subtitle-language-group');
    if (group) group.style.display = $('settings-include-subtitles')?.checked ? 'flex' : 'none';
};

const openSettingsModal = async () => {
    let loadError = null;

    try {
        const response = await fetch('/api/settings', { cache: 'no-store' });
        const data = await getJsonResponse(response);
        const config = data.config || {};

        $('setting-download-dir').value = config.download_dir || '';
        $('settings-include-subtitles').checked = config.include_subtitles === true;
        $('settings-subtitle-language').value = config.subtitle_language || 'en';
        setParallel(config.max_parallel || 2);
    } catch (err) {
        console.error('Failed to load settings', err);
        loadError = err.message || 'Failed to load settings.';
    }

    updateSubtitleLanguageVisibility();
    refreshCookieState();
    $('settings-modal').style.display = 'flex';
    if (loadError) showError(loadError);
};

const closeSettingsModal = () => {
    clearError();
    if ($('settings-modal')) $('settings-modal').style.display = 'none';
    if ($('cookie-upload-status')) $('cookie-upload-status').textContent = '';
};

const saveSettings = async () => {
    const download_dir = $('setting-download-dir')?.value.trim() || '';
    if (!download_dir) {
        showError('Please select a download folder.');
        return;
    }

    const saveButton = $('settings-save-btn');
    if (saveButton) saveButton.disabled = true;

    try {
        const response = await fetch('/api/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                download_dir,
                include_subtitles: $('settings-include-subtitles').checked === true,
                subtitle_language: $('settings-subtitle-language').value || 'en',
                max_parallel: parallelValue
            })
        });
        const data = await getJsonResponse(response);
        if (!data.success) throw new Error(data.error || 'Failed to save settings.');
        closeSettingsModal();
    } catch (err) {
        console.error('Failed to save settings', err);
        showError(err.message || 'Failed to save settings.');
    } finally {
        if (saveButton) saveButton.disabled = false;
    }
};
let parallelValue = 2;
const PARALLEL_LABELS = { 1: 'Gentle', 2: 'Balanced', 3: 'Fast', 4: 'Maximum' };
let parallelReadTimer = null;

// Rolls the 1-4 digit strip, lights the ticks and swaps the readout.
const setParallel = n => {
    const value = Math.max(1, Math.min(4, Math.round(Number(n)) || 2));
    const root = $('setting-max-parallel');
    const changed = value !== parallelValue;
    parallelValue = value;
    if (!root) return;

    root.querySelector('.beans-odo-strip').style.transform = `translateY(calc(var(--odo-h) * ${-(value - 1)}))`;
    root.querySelectorAll('.beans-stepper-ticks i').forEach((tick, i) => tick.classList.toggle('on', i < value));
    root.querySelector('[data-step="-1"]').disabled = value <= 1;
    root.querySelector('[data-step="1"]').disabled = value >= 4;
    root.setAttribute('aria-valuenow', String(value));
    root.setAttribute('aria-valuetext', `${value} at a time, ${PARALLEL_LABELS[value]}`);

    const read = root.querySelector('.beans-stepper-read');
    clearTimeout(parallelReadTimer);
    if (changed) {
        read.classList.add('is-swapping');
        parallelReadTimer = setTimeout(() => { read.textContent = PARALLEL_LABELS[value]; read.classList.remove('is-swapping'); }, 140);
    } else {
        read.textContent = PARALLEL_LABELS[value];
    }
};

const initParallelStepper = () => {
    const root = $('setting-max-parallel');
    if (!root || root.dataset.ready) return;
    root.dataset.ready = '1';

    root.addEventListener('click', e => {
        const btn = e.target.closest('.beans-stepper-btn');
        if (btn) setParallel(parallelValue + Number(btn.dataset.step));
    });
    root.addEventListener('keydown', e => {
        const moves = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1 };
        if (e.key in moves) { e.preventDefault(); setParallel(parallelValue + moves[e.key]); }
        else if (e.key === 'Home') { e.preventDefault(); setParallel(1); }
        else if (e.key === 'End') { e.preventDefault(); setParallel(4); }
    });
    let lastWheel = 0;
    root.addEventListener('wheel', e => {
        e.preventDefault();
        const now = Date.now();
        if (now - lastWheel < 140 || !e.deltaY) return;
        lastWheel = now;
        setParallel(parallelValue + (e.deltaY < 0 ? 1 : -1));
    }, { passive: false });
    setParallel(parallelValue);
};

/* cookies */

const setCookieState = (has) => {
    const up = $('beans-upload-cookies'), rm = $('beans-remove-cookies'), name = $('cookie-file-name');
    if (up) {
        up.textContent = has ? 'Uploaded' : 'Upload';
        up.classList.toggle('is-done', has);
        up.disabled = has;
    }
    if (rm) rm.hidden = !has;
    if (has && name) { name.textContent = 'Cookies file saved'; name.classList.add('has-file'); }
    if (!has && name) { name.textContent = 'No file chosen'; name.classList.remove('has-file'); }
    if (!has && $('setting-cookies-file')) $('setting-cookies-file').value = '';
};

const refreshCookieState = async () => {
    try {
        const data = await (await fetch('/api/cookies/status', { cache: 'no-store' })).json();
        setCookieState(Boolean(data.has_cookies));
    } catch { /* keep current state */ }
};

const uploadCookiesFile = async () => {
    const fileInput = $('setting-cookies-file');
    const status = $('cookie-upload-status');
    const setStatus = (text, color) => { status.textContent = text; status.style.color = color; };

    if (!fileInput.files.length) {
        setStatus('Please select a cookies.txt file first.', 'var(--error-text)');
        return;
    }
    const formData = new FormData();
    formData.append('file', fileInput.files[0]);

    try {
        const response = await fetch('/api/cookies', { method: 'POST', body: formData });
        const data = await getJsonResponse(response);
        if (!data.success) throw new Error(data.error || 'Upload failed.');
        status.textContent = '';
        setCookieState(true);
    } catch (err) {
        console.error('Cookie upload error', err);
        setStatus(`Upload failed: ${err.message}`, 'var(--error-text)');
    }
};

const removeCookiesFile = async () => {
    const status = $('cookie-upload-status');
    if (!await beansConfirm({ title: 'Remove cookies file?', message: 'Sites that need sign-in will stop working until you upload it again.', confirmText: 'Remove', danger: true })) return;
    try {
        const data = await getJsonResponse(await fetch('/api/cookies', { method: 'DELETE' }));
        if (!data.success) throw new Error(data.error || 'Could not remove the file.');
        status.textContent = '';
        setCookieState(false);
    } catch (err) {
        status.textContent = `Remove failed: ${err.message}`;
        status.style.color = 'var(--error-text)';
    }
};

// The backend appends/validates the "Beans Extractor" folder name, so use its answer as-is.
const selectFolder = async () => {
    try {
        const response = await fetch('/api/select-folder', { method: 'POST' });
        const data = await getJsonResponse(response);
        if (data.cancelled) return;
        if (data.success && data.path) $('setting-download-dir').value = data.path;
    } catch (err) {
        console.error('Failed to open folder dialog', err);
        showError(err.message || 'Could not open folder selector.');
    }
};

window.addEventListener('DOMContentLoaded', () => {
    initParallelStepper();
    $('settings-include-subtitles')?.addEventListener('change', updateSubtitleLanguageVisibility);
    updateSubtitleLanguageVisibility();
});

// Functions used by inline onclick handlers in the HTML.
window.triggerDownload = triggerDownload;
window.triggerImageDownload = triggerImageDownload;
window.resetToPhase2 = resetToPhase2;
window.openSettingsModal = openSettingsModal;
window.closeSettingsModal = closeSettingsModal;
window.saveSettings = saveSettings;
window.selectFolder = selectFolder;
window.uploadCookiesFile = uploadCookiesFile;
window.removeCookiesFile = removeCookiesFile;

/* Full-screen overlay shown while the app restarts. If the window survives (plain browser),
   it reloads itself as soon as the server is back. */
const showRestarting = () => {
    if ($('beans-restarting')) return;
    const el = document.createElement('div');
    el.id = 'beans-restarting';
    el.className = 'beans-restarting';
    el.setAttribute('aria-label', 'Restarting');
    el.innerHTML = '<div class="loader-dots"><span></span><span></span><span></span><span></span></div></p>';
    document.body.appendChild(el);
    requestAnimationFrame(() => el.classList.add('show'));

    let wentDown = false;
    setTimeout(() => {
        const timer = setInterval(async () => {
            try {
                await fetch('/api/ping', { cache: 'no-store' });
                if (wentDown) { clearInterval(timer); location.reload(); }
            } catch { wentDown = true; }
        }, 700);
    }, 1200);
};
window.showRestarting = showRestarting;

// Restart button
const restartApp = async () => {
    let busy = 0;
    try { busy = (await (await fetch('/api/active-count', { cache: 'no-store' })).json()).count || 0; } catch { /* ignore */ }
    const yes = await beansConfirm({
        title: 'Restart Beans Extractor?',
        message: busy
            ? `${busy} download${busy > 1 ? 's are' : ' is'} still running and will be stopped.`
            : 'The app will close and open again.',
        confirmText: 'Restart',
        danger: busy > 0
    });
    if (!yes) return;
    showRestarting();
    try { await fetch('/api/restart', { method: 'POST' }); } catch { /* the app is closing */ }
};
window.restartApp = restartApp;
