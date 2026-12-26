(function () {
    'use strict';

    const RATES = [1, 1.25, 1.5, 1.75, 2, 0.85];
    const BAR_COUNT = 96;
    const RATE_STORAGE_KEY = 'psg_audio_rate';
    const SILENT_WAV = 'data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA';
    const mountedVoiceNodes = new WeakSet();
    const mountedDirectNodes = new WeakSet();
    const mountedVideoNodes = new WeakSet();
    function getLabels() {
        const yo = (document.documentElement.lang || '').toLowerCase() === 'yo';
        return {
            listen: yo ? 'Gbọ́' : 'Listen',
            pause: yo ? 'Dádúró' : 'Pause',
            loading: yo ? 'Ń gbé e wọlé…' : 'Loading…',
        };
    }
    const audioCache = new Map();
    const inflight = new Map();
    const introCache = new Map();
    const introInflight = new Map();
    const knownUncached = new Set();
    const blobCache = new Map();
    const blobInflight = new Map();
    let activeController = null;

    function hydrateBlobUrl(url) {
        if (!url || url.startsWith('data:') || url.startsWith('blob:')) return Promise.resolve(url);
        if (blobCache.has(url)) return Promise.resolve(blobCache.get(url));
        if (blobInflight.has(url)) return blobInflight.get(url);

        const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
        const timer = controller ? setTimeout(() => controller.abort(), 18000) : null;
        const p = fetch(url, { mode: 'cors', signal: controller?.signal })
            .then(res => {
                if (!res.ok) throw new Error('Audio download failed');
                return res.blob();
            })
            .then(blob => {
                if (!blob || blob.size < 1000) throw new Error('Empty audio blob');
                const objUrl = URL.createObjectURL(blob);
                if (blobCache.size >= 12) {
                    const oldestKey = blobCache.keys().next().value;
                    const oldestVal = blobCache.get(oldestKey);
                    blobCache.delete(oldestKey);
                    try { URL.revokeObjectURL(oldestVal); } catch {}
                }
                blobCache.set(url, objUrl);
                return objUrl;
            })
            .catch(() => url)
            .finally(() => {
                if (timer) clearTimeout(timer);
                blobInflight.delete(url);
            });
        blobInflight.set(url, p);
        return p;
    }

    function dataUriToBlobUrl(dataUri) {
        if (!dataUri || !dataUri.startsWith('data:') || typeof URL === 'undefined' || !URL.createObjectURL) {
            return dataUri;
        }
        try {
            const comma = dataUri.indexOf(',');
            if (comma < 0) return dataUri;
            const header = dataUri.slice(5, comma);
            const isBase64 = /;base64/i.test(header);
            if (!isBase64) return dataUri;
            const mime = header.split(';')[0] || 'audio/mpeg';
            const bin = atob(dataUri.slice(comma + 1));
            const len = bin.length;
            const bytes = new Uint8Array(len);
            for (let i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
            return URL.createObjectURL(new Blob([bytes], { type: mime }));
        } catch {
            return dataUri;
        }
    }

    function fmtTime(seconds) {
        const s = Math.max(0, Math.floor(Number(seconds) || 0));
        const hrs = Math.floor(s / 3600);
        const mins = Math.floor((s % 3600) / 60);
        const secs = s % 60;
        const pad = n => (n < 10 ? '0' + n : String(n));
        return hrs > 0 ? `${hrs}:${pad(mins)}:${pad(secs)}` : `${mins}:${pad(secs)}`;
    }

    function getSavedRateIndex() {
        try {
            const idx = Number(localStorage.getItem(RATE_STORAGE_KEY));
            return Number.isInteger(idx) && idx >= 0 && idx < RATES.length ? idx : 0;
        } catch {
            return 0;
        }
    }

    function saveRateIndex(idx) {
        try { localStorage.setItem(RATE_STORAGE_KEY, String(idx)); } catch {}
    }

    const countedOrigIds = new Set();

    function pingOriginalPlay(episodeId) {
        const id = String(episodeId || '').trim();
        if (!id || countedOrigIds.has(id)) return;
        countedOrigIds.add(id);
        fetch(`/api/podcasts/${encodeURIComponent(id)}/play`, { method: 'POST' }).catch(() => {});
    }

    function buildStudioWaveform(seedText) {
        let h = 2166136261;
        const s = String(seedText || 'psg-studio');
        for (let i = 0; i < s.length; i++) {
            h ^= s.charCodeAt(i);
            h = Math.imul(h, 16777619);
        }
        const out = [];
        for (let i = 0; i < BAR_COUNT; i++) {
            h ^= (i + 1) * 2654435761;
            h = Math.imul(h ^ (h >>> 13), 1597334677);
            const r = ((h >>> 0) % 1000) / 1000;
            const env = Math.sin((i / BAR_COUNT) * Math.PI);
            const phrase = 0.62 + 0.38 * Math.sin(i * 0.34 + (h & 7));
            const val = Math.round(14 + (24 + r * 54) * (0.45 + 0.55 * env) * phrase);
            out.push(Math.max(10, Math.min(96, val)));
        }
        return out;
    }

    function bindStickyBarOnce(stickyBar) {
        if (stickyBar.dataset.bound) return;
        stickyBar.dataset.bound = '1';
        stickyBar.querySelector('.psg-mini-play').addEventListener('click', () => {
            if (activeController) activeController.togglePlay();
        });
        stickyBar.querySelectorAll('[data-mini-seek]').forEach(btn => {
            btn.addEventListener('click', () => {
                if (activeController) activeController.skipBy(Number(btn.dataset.miniSeek) || 0);
            });
        });
        stickyBar.querySelector('.psg-mini-close').addEventListener('click', () => {
            if (activeController) activeController.stopAll();
        });
    }

    function createStickyBar() {
        let bar = document.getElementById('psg-sticky-audio');
        if (bar) return bar;
        bar = document.createElement('div');
        bar.id = 'psg-sticky-audio';
        bar.className = 'psg-mini-player';
        bar.hidden = true;
        bar.setAttribute('role', 'region');
        bar.setAttribute('aria-label', 'Now playing podcast');
        bar.innerHTML = `
            <div class="psg-mini-progress"><span class="psg-mini-progress-fill"></span></div>
            <div class="psg-mini-inner">
                <button type="button" class="psg-mini-play" aria-label="Pause podcast">
                    <svg class="mini-ico-play" width="15" height="15" viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.2L20 12 7 19.8Z"/></svg>
                    <svg class="mini-ico-pause" width="15" height="15" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4.5" height="16" rx="1"/><rect x="13.5" y="4" width="4.5" height="16" rx="1"/></svg>
                </button>
                <div class="psg-mini-meta">
                    <span class="psg-mini-title"></span>
                    <span class="psg-mini-sub"><span class="voice-eq" aria-hidden="true"><i></i><i></i><i></i></span><span class="psg-mini-time">0:00 / 0:00</span></span>
                </div>
                <div class="psg-mini-actions">
                    <button type="button" class="psg-mini-skip" data-mini-seek="-15" aria-label="Back 15 seconds">-15s</button>
                    <button type="button" class="psg-mini-skip" data-mini-seek="15" aria-label="Forward 15 seconds">+15s</button>
                    <button type="button" class="psg-mini-close" aria-label="Close mini player">&times;</button>
                </div>
            </div>
        `;
        document.body.appendChild(bar);
        return bar;
    }

    function fetchWithTimeout(url, timeoutMs = 28000, extraHeaders = null) {
        const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
        const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
        const headers = Object.assign({ Accept: 'application/json' }, extraHeaders || {});
        return fetch(url, { headers, signal: controller?.signal })
            .finally(() => { if (timer) clearTimeout(timer); });
    }

    const chunkProgressHooks = new Map();

    function fetchJsonAudio(key, url, prefetch = false, onProgress = null, startChunk = null) {
        const saved = audioCache.get(key);
        if (saved && Date.now() < saved.until) return Promise.resolve(saved.data);
        audioCache.delete(key);
        if (typeof onProgress === 'function') {
            if (!chunkProgressHooks.has(key)) chunkProgressHooks.set(key, new Set());
            chunkProgressHooks.get(key).add(onProgress);
        }
        if (inflight.has(key)) return inflight.get(key);

        const isYoReq = /[?&]lang=yo(?:&|$)/i.test(url);
        const isChunked = /[?&]chunked=1(?:&|$)/i.test(url);
        const headers = prefetch ? { 'X-Audio-Prefetch': '1' } : null;

        const notifyProgress = (info) => {
            const hooks = chunkProgressHooks.get(key);
            if (!hooks) return;
            hooks.forEach(fn => { try { fn(info); } catch {} });
        };

        const p = (async () => {
            const sep = url.includes('?') ? '&' : '?';
            let nextUrl = (isChunked && Number.isInteger(startChunk))
                ? `${url}${sep}chunk=${encodeURIComponent(startChunk)}`
                : url;
            const maxSteps = isChunked ? 24 : 1;
            for (let step = 0; step < maxSteps; step++) {
                let data = null;
                let lastErr = null;
                const attempts = isChunked ? 2 : 1;
                for (let attempt = 0; attempt < attempts; attempt++) {
                    try {
                        const res = await fetchWithTimeout(nextUrl, isYoReq ? 70000 : 65000, headers);
                        data = await res.json();
                        if (!res.ok || !data || !data.ok) {
                            throw new Error((data && data.error) || 'Podcast unavailable');
                        }
                        lastErr = null;
                        break;
                    } catch (err) {
                        lastErr = err;
                        if (attempt + 1 < attempts) {
                            await new Promise(r => setTimeout(r, 900));
                        }
                    }
                }
                if (lastErr) throw lastErr;
                if (data.stage === 'chunk' && Number.isInteger(data.next_chunk)) {
                    notifyProgress(data);
                    nextUrl = `${url}${sep}chunk=${encodeURIComponent(data.next_chunk)}`;
                    continue;
                }
                if (!data.audio_url) {
                    throw new Error(data.error || 'Podcast unavailable');
                }
                knownUncached.delete(key);
                if (audioCache.size >= 32) audioCache.delete(audioCache.keys().next().value);
                audioCache.set(key, { data, until: Date.now() + 90000 });
                return data;
            }
            throw new Error('Podcast assembly timed out');
        })().finally(() => {
            inflight.delete(key);
            chunkProgressHooks.delete(key);
        });

        inflight.set(key, p);
        return p;
    }

    function fetchStageIntro(url, fullKey, prefetch = false) {
        const savedFull = audioCache.get(fullKey);
        if (savedFull && Date.now() < savedFull.until) return Promise.resolve(savedFull.data);
        const savedIntro = introCache.get(fullKey);
        if (savedIntro && Date.now() < savedIntro.until) return Promise.resolve(savedIntro.data);
        introCache.delete(fullKey);
        if (introInflight.has(fullKey)) return introInflight.get(fullKey);

        const isYoIntro = /[?&]lang=yo(?:&|$)/i.test(url);
        const p = fetchWithTimeout(url, isYoIntro ? 55000 : 15000, prefetch ? { 'X-Audio-Prefetch': '1' } : null)
            .then(async res => {
                const data = await res.json();
                if (!res.ok || !data.ok || !data.audio_url) {
                    throw new Error(data.error || 'Podcast unavailable');
                }
                if (data.stage === 'full' || data.cached) {
                    knownUncached.delete(fullKey);
                    audioCache.set(fullKey, {data, until: Date.now() + 90000});
                    if (data.audio_url && !data.audio_url.startsWith('data:')) {
                        hydrateBlobUrl(data.audio_url).catch(() => {});
                    }
                } else {
                    if (introCache.size >= 16) introCache.delete(introCache.keys().next().value);
                    introCache.set(fullKey, {data, until: Date.now() + 180000});
                }
                return data;
            })
            .finally(() => introInflight.delete(fullKey));

        introInflight.set(fullKey, p);
        return p;
    }

    function normLang(lang) {
        return String(lang || '').toLowerCase() === 'yo' ? 'yo' : 'en';
    }

    function fetchPodcastTrack(slug, mode, prefetch = false, lang = 'en', onProgress = null, startChunk = null) {
        const cleanMode = mode === 'brief' ? 'brief' : 'full';
        const l = normLang(lang);
        const chunkSuffix = l === 'yo' ? '&chunked=1' : '';
        const url = `/api/audio/article/${encodeURIComponent(slug)}?mode=${encodeURIComponent(cleanMode)}&lang=${l}${chunkSuffix}`;
        return fetchJsonAudio(`story|${slug}|${cleanMode}|${l}`, url, prefetch, onProgress, startChunk);
    }

    function fetchPodcastIntro(slug, mode, prefetch = false, lang = 'en', fresh = false) {
        const cleanMode = mode === 'brief' ? 'brief' : 'full';
        const l = normLang(lang);
        const freshSuffix = fresh ? '&fresh=1' : '';
        const url = `/api/audio/article/${encodeURIComponent(slug)}?mode=${encodeURIComponent(cleanMode)}&lang=${l}&stage=intro${freshSuffix}`;
        return fetchStageIntro(url, `story|${slug}|${cleanMode}|${l}`, prefetch);
    }

    function fetchRoundupShow(desk, prefetch = false, lang = 'en', onProgress = null, startChunk = null) {
        const d = (desk || '').trim();
        const l = normLang(lang);
        const chunkSuffix = l === 'yo' ? '&chunked=1' : '';
        const url = d ? `/api/audio/roundup?desk=${encodeURIComponent(d)}&lang=${l}${chunkSuffix}` : `/api/audio/roundup?lang=${l}${chunkSuffix}`;
        return fetchJsonAudio(`roundup|${d || 'all'}|${l}`, url, prefetch, onProgress, startChunk);
    }

    function fetchRoundupIntro(desk, prefetch = false, lang = 'en', fresh = false) {
        const d = (desk || '').trim();
        const l = normLang(lang);
        const freshSuffix = fresh ? '&fresh=1' : '';
        const url = d ? `/api/audio/roundup?desk=${encodeURIComponent(d)}&lang=${l}&stage=intro${freshSuffix}` : `/api/audio/roundup?lang=${l}&stage=intro${freshSuffix}`;
        return fetchStageIntro(url, `roundup|${d || 'all'}|${l}`, prefetch);
    }

    function mountVoice(root) {
        if (!root || mountedVoiceNodes.has(root)) return;
        mountedVoiceNodes.add(root);
        const supportsRoundup = root.dataset.roundup === '1';
        const deskSlug = (root.dataset.desk || '').trim();
        let audioLang = normLang(root.dataset.lang);
        const showTitle = root.dataset.showTitle || 'Imole Daily Newsroom Podcast';
        const isBriefing = Boolean(root.dataset.briefing);
        let tracks = [];

        if (isBriefing) {
            try { tracks = JSON.parse(root.dataset.briefing) || []; } catch { tracks = []; }
        } else if (root.dataset.slug) {
            tracks = [{
                slug: root.dataset.slug,
                title: root.dataset.title || document.querySelector('.bbc-article-headline')?.textContent?.trim() || 'Imole Podcast',
                category: root.dataset.category || 'News',
                image: root.dataset.image || '',

            }];
        }

        if (!supportsRoundup && !tracks.length) {
            root.hidden = true;
            return;
        }

        const q = sel => root.querySelector(sel);
        const playBtn = q('.voice-play');
        const speedBtn = q('.voice-speed');
        const barsWrap = q('.voice-bars');
        const playhead = q('.voice-playhead');
        const scrubTip = q('.voice-scrub-tip');
        const seekInput = q('.voice-waveform input[type="range"]');
        const elapsedEl = q('.voice-elapsed');
        const sepEl = q('.voice-sep');
        const totalEl = q('.voice-total');
        const statusEl = q('.voice-status');
        const titleLink = q('.voice-title');
        const kickerTitle = q('.voice-kicker strong');
        const programmeTitle = kickerTitle.textContent;
        const trackButtons = isBriefing ? [...document.querySelectorAll('[data-track]')] : [];
        const origButtons = isBriefing ? [...document.querySelectorAll('[data-orig-audio-btn]')] : [];

        const decks = [new Audio(), new Audio()];
        decks.forEach(d => { d.preload = 'auto'; });
        let activeDeckIdx = 0;
        const activeAudio = () => decks[activeDeckIdx];
        const standbyAudio = () => decks[1 - activeDeckIdx];
        const deckUnlocked = [false, false];
        let stagedStandbyUrl = '';
        let stagedStandbyIdx = -1;
        let ephemeralBlobUrls = [];

        function unlockDeck(idx) {
            if (deckUnlocked[idx]) return;
            const d = decks[idx];
            deckUnlocked[idx] = true;
            try {
                if (!d.getAttribute('src')) {
                    d.muted = true;
                    d.src = SILENT_WAV;
                    const p = d.play();
                    if (p && typeof p.then === 'function') {
                        p.then(() => {
                            if (d.src === SILENT_WAV) {
                                d.pause();
                                d.muted = false;
                            }
                        }).catch(() => {
                            d.muted = false;
                            deckUnlocked[idx] = false;
                        });
                    } else {
                        d.muted = false;
                    }
                }
            } catch {
                d.muted = false;
                deckUnlocked[idx] = false;
            }
        }

        function unlockAudioForGesture() {
            unlockDeck(activeDeckIdx);
            unlockDeck(1 - activeDeckIdx);
        }

        function toEphemeralMediaUrl(rawUrl) {
            if (!rawUrl || !rawUrl.startsWith('data:')) return rawUrl;
            const blobUrl = dataUriToBlobUrl(rawUrl);
            if (blobUrl && blobUrl.startsWith('blob:')) {
                ephemeralBlobUrls.push(blobUrl);
                return blobUrl;
            }
            return rawUrl;
        }

        function clearStandbyDeck() {
            stagedStandbyUrl = '';
            stagedStandbyIdx = -1;
            const sb = standbyAudio();
            try { sb.pause(); } catch {}
            const cur = sb.getAttribute('src') || '';
            if (cur && cur !== SILENT_WAV) {
                sb.removeAttribute('src');
                try { sb.load(); } catch {}
            }
        }

        let playingRoundup = supportsRoundup;
        let activeOriginal = null;
        let measuredDuration = 0;
        let currentHosts = '';
        let currentJingle = null;
        let introMode = false;
        let introDuration = 0;
        let introTurnsCount = 1;
        let progressiveChunks = new Map();
        let currentChunkIdx = 0;
        let chunkTimeOffset = 0;
        let waitingForChunkIdx = null;
        let pendingFull = null;
        let pendingSeekTarget = null;
        let handoffRunning = false;
        let activeRemoteUrl = '';
        let activeBlobUrl = '';
        let activeSeekTarget = null;
        let seekWatchdog = null;
        let currentIdx = 0;
        let rateIdx = getSavedRateIndex();
        let state = 'idle'; // idle | loading | playing | paused
        let rafId = null;
        let loadGen = 0;   // track/session generation (only bumped on track change, stop, or fresh load)
        let playOpGen = 0; // play/pause/seek operation generation (never drops pendingFull)
        let isSeeking = false;
        let preloadedIdx = -1;

        function prestageNextChunk() {
            if (!introMode || handoffRunning) return;
            const nextIdx = currentChunkIdx + 1;
            const entry = progressiveChunks.get(nextIdx);
            if (!entry || !entry.url) return;
            if (stagedStandbyIdx === nextIdx && stagedStandbyUrl === entry.url) return;
            const sb = standbyAudio();
            try {
                sb.pause();
                sb.muted = false;
                sb.src = entry.url;
                sb.playbackRate = RATES[rateIdx];
                sb.load();
                stagedStandbyUrl = entry.url;
                stagedStandbyIdx = nextIdx;
            } catch {
                stagedStandbyUrl = '';
                stagedStandbyIdx = -1;
            }
        }

        barsWrap.innerHTML = '';
        const barElements = Array.from({length: BAR_COUNT}, () => {
            const bar = document.createElement('i');
            barsWrap.appendChild(bar);
            return bar;
        });
        function setRecording(payload = {}) {
            measuredDuration = Number(payload.duration_seconds) || 0;
            const jStart = Number(payload.jingle_start_seconds) || 0;
            const jEnd = Number(payload.jingle_end_seconds) || 0;
            if (payload.has_jingle && jEnd > jStart && jStart > 0) {
                currentJingle = {
                    start: jStart,
                    end: jEnd,
                    sponsor: String(payload.jingle_sponsor || '').trim(),
                };
            } else if (payload.stage !== 'intro') {
                currentJingle = null;
            }
            const hasWave = Array.isArray(payload.waveform) && payload.waveform.length > 0;
            barElements.forEach((bar, i) => {
                let level = hasWave ? (payload.waveform[i] || 0) : 0;
                if (!hasWave && payload.stage === 'intro') {
                    // Clean broadcast cadence preview until the measured 96-bar RMS profile arrives
                    level = 18 + Math.round(Math.abs(Math.sin(i * 0.42) * 44) + ((i * 19) % 24));
                }
                bar.style.height = Math.max(5, Math.min(100, level)) + '%';
            });
        }
        setRecording();

        const stickyBar = createStickyBar();
        let playerVisible = true;
        if ('IntersectionObserver' in window) {
            const io = new IntersectionObserver(entries => {
                playerVisible = entries[0]?.isIntersecting ?? true;
                syncStickyVisibility();
            }, { threshold: 0.15 });
            io.observe(root);
        }

        function currentTrack() {
            return tracks[currentIdx] || tracks[0] || null;
        }

        function activeTitle() {
            if (activeOriginal) return activeOriginal.title;
            if (playingRoundup) return showTitle;
            const tr = currentTrack();
            return tr ? tr.title : showTitle;
        }

        function activeDuration() {
            if (introMode && measuredDuration > 0) return measuredDuration;
            const el = activeAudio();
            return Number.isFinite(el.duration) && el.duration > 0 ? el.duration : measuredDuration;
        }

        function activeCurrentTime() {
            if (handoffRunning && pendingSeekTarget !== null) return pendingSeekTarget;
            if (activeSeekTarget !== null) return activeSeekTarget;
            const el = activeAudio();
            const localT = Number.isFinite(el.currentTime) ? el.currentTime : 0;
            return introMode ? (chunkTimeOffset + localT) : localT;
        }

        function syncStickyVisibility() {
            if (activeController !== controller) return;
            const show = !playerVisible && (state === 'playing' || state === 'paused' || state === 'loading');
            stickyBar.hidden = !show;
            stickyBar.classList.toggle('is-playing', state === 'playing');
            if (show) {
                stickyBar.querySelector('.psg-mini-title').textContent = activeTitle();
                stickyBar.querySelector('.psg-mini-play').setAttribute('aria-label', state === 'playing' ? 'Pause podcast' : 'Resume podcast');
                updateProgressUI();
            }
        }

        function updateProgressUI(forcePct) {
            const dur = activeDuration();
            const cur = forcePct !== undefined ? (forcePct * dur) : activeCurrentTime();
            const pct = dur > 0 ? Math.max(0, Math.min(1, cur / dur)) : 0;

            const showElapsed = state !== 'idle' || cur > 0;
            elapsedEl.hidden = !showElapsed;
            sepEl.hidden = !showElapsed;
            elapsedEl.textContent = fmtTime(cur);
            totalEl.textContent = dur ? fmtTime(dur) : '–:––';
            seekInput.disabled = !activeAudio().readyState;

            if (!isSeeking) {
                seekInput.value = String(Math.round(pct * 1000));
            }
            seekInput.setAttribute('aria-valuetext', `${fmtTime(cur)} of ${fmtTime(dur)}`);

            const activeIndex = Math.floor(pct * BAR_COUNT);
            for (let i = 0; i < BAR_COUNT; i++) {
                const el = barElements[i];
                el.classList.toggle('played', i < activeIndex);

            }
            if (playhead) {
                playhead.style.left = (pct * 100).toFixed(2) + '%';
                playhead.style.opacity = showElapsed ? '1' : '0';
            }

            if (isBriefing && activeOriginal && activeOriginal.card) {
                const fill = activeOriginal.card.querySelector('.orig-pod-progress-fill');
                if (fill) fill.style.width = (pct * 100).toFixed(1) + '%';
            } else if (isBriefing && !playingRoundup) {
                const fill = trackButtons[currentIdx]?.closest('li').querySelector('.audio-ep-progress-fill');
                if (fill) fill.style.width = (pct * 100).toFixed(1) + '%';
            }

            if (activeController === controller && !stickyBar.hidden) {
                const fill = stickyBar.querySelector('.psg-mini-progress-fill');
                const timeEl = stickyBar.querySelector('.psg-mini-time');
                if (fill) fill.style.width = (pct * 100).toFixed(2) + '%';
                if (timeEl) timeEl.textContent = `${fmtTime(cur)} / ${dur ? fmtTime(dur) : '–:––'}`;
            }

            if (state === 'playing' && !introMode && currentJingle && cur >= currentJingle.start && cur <= currentJingle.end) {
                const label = currentJingle.sponsor ? `Sponsor · ${currentJingle.sponsor}` : 'Sponsor break';
                if (statusEl.textContent !== label) statusEl.textContent = label;
            } else if (statusEl.textContent && statusEl.textContent.startsWith('Sponsor')) {
                statusEl.textContent = '';
            }

        }

        const autoplay = document.getElementById('auto-next');
        const more = document.getElementById('more-episodes');
        const queueState = document.getElementById('queue-state');
        const seen = new Set();
        const known = new Set(tracks.map(item => item.slug));
        const fresh = [];
        let pageRetryAfter = 0;
        let cursor = tracks.at(-1)?.id;
        let hasMore = tracks.length >= 18;
        let loadingPage = null;
        let refreshAt = Date.now() + 90000;
        let waiting = false;

        function appendEpisode(item) {
            const index = tracks.length;
            tracks.push(item);
            known.add(item.slug);
            const card = trackButtons[0].closest('li').cloneNode(true);
            card.classList.remove('is-playing', 'is-active');
            card.dataset.epIndex = index;
            const button = card.querySelector('[data-track]');
            button.dataset.track = index;
            button.setAttribute('aria-pressed', 'false');
            button.setAttribute('aria-describedby', 'headline-' + (index + 1));
            card.querySelector('h3').id = 'headline-' + (index + 1);
            const link = card.querySelector('h3 a');
            link.href = '/article/' + encodeURIComponent(item.slug);
            link.textContent = item.title;
            card.querySelector('p').textContent = item.summary;
            card.querySelector('.audio-ep-cat').textContent = item.category;
            card.querySelector('.audio-ep-time').textContent = item.published_ago;
            card.querySelector('.audio-ep-dur-pill').hidden = true;
            card.querySelector('.audio-ep-progress-fill').style.width = '0%';
            card.querySelector('.ep-btn-label').textContent = getLabels().listen;
            const cover = card.querySelector('.audio-ep-thumb');
            cover.querySelector('img, .audio-ep-thumb-fallback')?.remove();
            if (item.image) {
                const image = new Image();
                image.loading = 'lazy';
                image.alt = item.title || 'Podcast episode cover';
                image.src = item.image;
                cover.prepend(image);
            } else {
                const fallback = document.createElement('div');
                fallback.className = 'audio-ep-thumb-fallback';
                fallback.textContent = 'IMOLE';
                cover.prepend(fallback);
            }
            trackButtons.push(button);
            document.querySelector('.audio-ep-list').append(card);
            return index;
        }

        async function loadEpisodes(latest = false) {
            if (loadingPage) return loadingPage;
            if ((!hasMore && !latest) || Date.now() < pageRetryAfter) return;
            const params = new URLSearchParams({category: deskSlug, limit: 12});
            if (!latest && cursor) params.set('before', cursor);
            more.disabled = true;
            loadingPage = fetch('/api/audio/briefing?' + params).then(async response => {
                if (!response.ok) throw new Error();
                const page = await response.json();
                queueState.textContent = '';
                if (!latest) {
                    cursor = page.tracks.at(-1)?.id;
                    hasMore = page.has_more;
                    more.hidden = !hasMore;
                }
                for (const item of page.tracks) {
                    if (known.has(item.slug)) continue;
                    const idx = appendEpisode(item);
                    if (latest) fresh.push(idx);
                }
            }).catch(() => {
                pageRetryAfter = Date.now() + 10000;
                queueState.textContent = 'Could not update the queue. Try again.';
            }).finally(() => {
                loadingPage = null;
                more.disabled = false;
            });
            return loadingPage;
        }

        function nextIndex() {
            const priority = fresh.find(i => !seen.has(tracks[i].slug));
            if (priority !== undefined) return priority;
            const upcoming = tracks.findIndex((item, i) => (playingRoundup || i > currentIdx) && !seen.has(item.slug));
            return upcoming >= 0 ? upcoming : tracks.findIndex(item => !seen.has(item.slug));
        }

        async function advance() {
            const generation = loadGen;
            if (nextIndex() < 0 && hasMore) await loadEpisodes();
            if (generation !== loadGen || !autoplay.checked) return;
            const next = nextIndex();
            if (next >= 0) return selectTrack(next, true);
            waiting = true;
            state = 'idle';
            syncUI();
            queueState.textContent = 'You’re caught up. Listening for new stories…';
        }

        if (isBriefing && more) {
            more.hidden = !hasMore;
            more.onclick = () => loadEpisodes();
            if ('IntersectionObserver' in window) {
                new IntersectionObserver(entries => {
                    if (entries[0].isIntersecting) loadEpisodes();
                }, {rootMargin: '350px'}).observe(more);
            }
            autoplay.onchange = () => {
                waiting = false;
                queueState.textContent = '';
            };
            setInterval(async () => {
                if (!autoplay.checked || (!waiting && state !== 'playing') || Date.now() < refreshAt) return;
                refreshAt = Date.now() + 90000;
                await loadEpisodes(true);
                if (waiting && nextIndex() >= 0) advance();
            }, 30000);
            decks.forEach((el) => {
                el.addEventListener('timeupdate', () => {
                    if (el !== activeAudio()) return;
                    if (!autoplay.checked || state !== 'playing' || introMode || !Number.isFinite(el.duration) || el.currentTime < el.duration * .55) return;
                    const next = nextIndex();
                    if (next === -1) {
                        if (hasMore) loadEpisodes();
                    } else if (preloadedIdx !== next) {
                        preloadedIdx = next;
                        fetchPodcastTrack(tracks[next].slug, 'full', true, audioLang).catch(() => {});
                    }
                });
            });
        }

        function startRaf() {
            stopRaf();
            let lastFrame = 0;
            const tick = now => {
                if (!isSeeking && now - lastFrame > 48) {
                    updateProgressUI();
                    lastFrame = now;
                }
                if (state === 'playing') rafId = requestAnimationFrame(tick);
            };
            rafId = requestAnimationFrame(tick);
        }

        function stopRaf() {
            if (rafId !== null) {
                cancelAnimationFrame(rafId);
                rafId = null;
            }
        }

        function updateMediaSession() {
            if (!('mediaSession' in navigator)) return;
            const tr = currentTrack();
            try {
                const artImg = activeOriginal ? activeOriginal.cover : (!playingRoundup ? tr?.image : '');
                navigator.mediaSession.metadata = new MediaMetadata({
                    title: activeTitle(),
                    artist: activeOriginal
                        ? `Imole Media House · ${activeOriginal.hosts || activeOriginal.show || 'Studio Originals'}`
                        : `Imole Media House · ${currentHosts || 'Podcast Studio'}`,
                    album: activeOriginal ? (activeOriginal.show || 'Imole Originals') : (playingRoundup ? 'Daily Newsroom Show' : (tr?.category || 'News Podcasts')),
                    artwork: artImg ? [{ src: artImg, sizes: '512x512' }] : [],
                });
                navigator.mediaSession.playbackState = state === 'playing' ? 'playing' : state === 'paused' ? 'paused' : 'none';
                navigator.mediaSession.setActionHandler('play', () => { if (state !== 'playing' && state !== 'loading') togglePlay(); });
                navigator.mediaSession.setActionHandler('pause', () => pausePlayback());
                navigator.mediaSession.setActionHandler('seekbackward', () => skipBy(-15));
                navigator.mediaSession.setActionHandler('seekforward', () => skipBy(15));
                if (isBriefing && tracks.length > 1) {
                    navigator.mediaSession.setActionHandler('previoustrack', () => stepEpisode(-1));
                    navigator.mediaSession.setActionHandler('nexttrack', () => stepEpisode(1));
                }
            } catch {}
        }

        function syncUI() {
            const tr = currentTrack();
            root.classList.toggle('is-playing', state === 'playing');
            root.classList.toggle('is-loading', state === 'loading');
            root.classList.toggle('is-paused', state === 'paused');

            playBtn.setAttribute(
                'aria-label',
                state === 'loading' ? 'Preparing podcast' : state === 'playing' ? 'Pause podcast' : state === 'paused' ? 'Resume podcast' : 'Play podcast'
            );
            speedBtn.textContent = RATES[rateIdx] + '×';
            speedBtn.setAttribute('aria-label', `Playback speed ${RATES[rateIdx]}×`);

            if (kickerTitle && supportsRoundup) {
                kickerTitle.textContent = activeOriginal
                    ? (activeOriginal.show || 'Studio Original')
                    : (playingRoundup ? programmeTitle : 'Now playing');
            }
            if (titleLink) {
                if (activeOriginal) {
                    titleLink.hidden = false;
                    titleLink.textContent = activeOriginal.title;
                    titleLink.href = activeOriginal.detailUrl || '/audio';
                } else if (playingRoundup || !tr) {
                    titleLink.hidden = true;
                } else {
                    titleLink.hidden = false;
                    titleLink.textContent = tr.title;
                    titleLink.href = '/article/' + encodeURIComponent(tr.slug);
                }
            }

            const hint = q('.listen-hint');
            if (hint) hint.hidden = state !== 'playing';
            const daily = document.getElementById('audio-play-all-btn');
            if (daily) daily.hidden = playingRoundup && !activeOriginal;

            const labels = getLabels();
            trackButtons.forEach(btn => {
                const idx = Number(btn.dataset.track);
                const isActiveAi = !activeOriginal && !playingRoundup && idx === currentIdx;
                const isThisPlaying = isActiveAi && state === 'playing';
                const isThisLoading = isActiveAi && state === 'loading';
                btn.setAttribute('aria-pressed', String(isThisPlaying));
                const card = btn.closest('li');
                card.classList.toggle('is-active', isActiveAi);
                card.classList.toggle('is-playing', isThisPlaying);
                if (!isActiveAi) card.querySelector('.audio-ep-progress-fill').style.width = '0%';
                const lbl = btn.querySelector('.ep-btn-label');
                if (lbl) lbl.textContent = isThisLoading ? labels.loading : isThisPlaying ? labels.pause : labels.listen;
            });

            origButtons.forEach(btn => {
                const id = btn.dataset.origId || '';
                const isThis = Boolean(activeOriginal && activeOriginal.id === id);
                const isThisPlaying = isThis && state === 'playing';
                const isThisLoading = isThis && state === 'loading';
                btn.setAttribute('aria-pressed', String(isThisPlaying));
                const card = btn.closest('.orig-pod-card');
                if (card) {
                    card.classList.toggle('is-active', isThis);
                    card.classList.toggle('is-playing', isThisPlaying);
                    if (!isThis) {
                        const fill = card.querySelector('.orig-pod-progress-fill');
                        if (fill) fill.style.width = '0%';
                    }
                }
                const lbl = btn.querySelector('.orig-btn-label');
                if (lbl) lbl.textContent = isThisLoading ? labels.loading : isThisPlaying ? labels.pause : labels.listen;
            });

            updateProgressUI();
            syncStickyVisibility();
            updateMediaSession();
        }

        function claimExclusive() {
            if (activeController && activeController !== controller) {
                activeController.pausePlayback();
            }
            activeController = controller;
        }

        function clearSeekWatchdog() {
            if (seekWatchdog) {
                clearTimeout(seekWatchdog);
                seekWatchdog = null;
            }
        }

        function resetIntroState() {
            clearStandbyDeck();
            introMode = false;
            introDuration = 0;
            introTurnsCount = 1;
            progressiveChunks = new Map();
            currentChunkIdx = 0;
            chunkTimeOffset = 0;
            waitingForChunkIdx = null;
            pendingFull = null;
            pendingSeekTarget = null;
            activeSeekTarget = null;
            handoffRunning = false;
            currentJingle = null;
            clearSeekWatchdog();
            if (ephemeralBlobUrls.length) {
                const toRevoke = ephemeralBlobUrls;
                ephemeralBlobUrls = [];
                setTimeout(() => {
                    for (const u of toRevoke) {
                        try { URL.revokeObjectURL(u); } catch {}
                    }
                }, 2500);
            }
        }

        function waitForEvent(el, events, timeoutMs) {
            return new Promise((resolve, reject) => {
                let done = false;
                const cleanup = () => {
                    clearTimeout(timer);
                    events.forEach(ev => el.removeEventListener(ev, onHit));
                    el.removeEventListener('error', onErr);
                };
                const onHit = () => {
                    if (done) return;
                    done = true;
                    cleanup();
                    resolve();
                };
                const onErr = () => {
                    if (done) return;
                    done = true;
                    cleanup();
                    reject(new Error('Audio failed to load'));
                };
                const timer = setTimeout(() => {
                    if (done) return;
                    done = true;
                    cleanup();
                    resolve(); // resolve on timeout so caller can verify currentTime/readyState cleanly
                }, timeoutMs);
                events.forEach(ev => el.addEventListener(ev, onHit, { once: true }));
                el.addEventListener('error', onErr, { once: true });
            });
        }

        async function startAudioAt(url, targetTime, shouldPlay, myTrackGen, myPlayGen) {
            clearSeekWatchdog();
            activeSeekTarget = targetTime > 0.05 ? targetTime : null;
            const el = activeAudio();
            const isLocalScheme = url.startsWith('data:') || url.startsWith('blob:');
            const targetSrc = isLocalScheme ? url : new URL(url, window.location.origin).href;
            const needsLoad = el.src !== targetSrc;
            el.muted = false;
            if (needsLoad) {
                el.src = url;
            }
            el.playbackRate = RATES[rateIdx];

            // Fast mobile-friendly start from 0:00: invoke el.play() directly without waiting on a separate load/loadedmetadata roundtrip
            if (targetTime <= 0.05 && shouldPlay) {
                try {
                    await el.play();
                } catch (err) {
                    if (myTrackGen !== loadGen || myPlayGen !== playOpGen) return;
                    if (url.startsWith('blob:') && activeRemoteUrl && activeRemoteUrl !== url) {
                        blobCache.delete(activeRemoteUrl);
                        activeBlobUrl = '';
                        el.src = activeRemoteUrl;
                        el.playbackRate = RATES[rateIdx];
                        await el.play();
                    } else {
                        throw err;
                    }
                }
                if (myTrackGen !== loadGen || myPlayGen !== playOpGen) {
                    el.pause();
                    return;
                }
                deckUnlocked[activeDeckIdx] = true;
                activeSeekTarget = null;
                root.classList.remove('is-buffering');
                state = 'playing';
                statusEl.textContent = '';
                syncUI();
                startRaf();
                return;
            }

            if (needsLoad || el.readyState < 1) {
                el.load();
                await waitForEvent(el, ['loadedmetadata', 'canplay'], 14000);
                if (myTrackGen !== loadGen || myPlayGen !== playOpGen) return;
                if (el.readyState < 1 && el.error) {
                    if (url.startsWith('blob:') && activeRemoteUrl && activeRemoteUrl !== url) {
                        blobCache.delete(activeRemoteUrl);
                        activeBlobUrl = '';
                        return startAudioAt(activeRemoteUrl, targetTime, shouldPlay, myTrackGen, myPlayGen);
                    }
                    activeSeekTarget = null;
                    throw new Error('Audio stream could not be loaded');
                }
            }

            let clampedTarget = 0;
            if (targetTime > 0.05) {
                const dur = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : measuredDuration;
                clampedTarget = dur > 0 ? Math.min(Math.max(0, targetTime), Math.max(0, dur - 0.2)) : Math.max(0, targetTime);
                activeSeekTarget = clampedTarget;
                if (clampedTarget > 0.05) {
                    const seekPromise = waitForEvent(el, ['seeked'], 1600);
                    try { el.currentTime = clampedTarget; } catch {}
                    await seekPromise;
                    if (myTrackGen !== loadGen || myPlayGen !== playOpGen) return;
                }
            }

            if (shouldPlay) {
                await el.play();
                if (myTrackGen !== loadGen || myPlayGen !== playOpGen) {
                    el.pause();
                    return;
                }
                deckUnlocked[activeDeckIdx] = true;
                // Mobile Chrome anti-reset guard: if play() snapped currentTime back to 0 on a non-zero target, re-apply once
                if (clampedTarget > 1.0 && el.currentTime < clampedTarget - 1.5) {
                    try { el.currentTime = clampedTarget; } catch {}
                }
                activeSeekTarget = null;
                root.classList.remove('is-buffering');
                state = 'playing';
                statusEl.textContent = '';
                syncUI();
                startRaf();
            } else {
                activeSeekTarget = null;
                root.classList.remove('is-buffering');
                updateProgressUI();
            }
        }

        function buildFullFetcher(isRoundupMode, desk, slug, langNow = audioLang, onProgress = null, startChunk = null) {
            return () => (isRoundupMode
                ? fetchRoundupShow(desk, false, langNow, onProgress, startChunk)
                : fetchPodcastTrack(slug, 'full', false, langNow, onProgress, startChunk));
        }

        function currentClipDuration() {
            const el = activeAudio();
            if (Number.isFinite(el.duration) && el.duration > 0) return el.duration;
            if (currentChunkIdx === 0) return introDuration || 0;
            return progressiveChunks.get(currentChunkIdx)?.duration || 0;
        }

        function computeFullHandoffOffset(fullPayload, nextTurnIdx, fallbackTime) {
            if (!fullPayload) return Math.max(0, fallbackTime || 0);
            // If a mid-roll sponsor jingle sits right after the turn that just finished, jump straight to its chime!
            if (
                fullPayload.has_jingle &&
                Number.isInteger(fullPayload.jingle_after_idx) &&
                nextTurnIdx - 1 === fullPayload.jingle_after_idx &&
                Number(fullPayload.jingle_start_seconds) > 0
            ) {
                return Number(fullPayload.jingle_start_seconds);
            }
            if (Array.isArray(fullPayload.turn_starts) && nextTurnIdx < fullPayload.turn_starts.length) {
                const exact = Number(fullPayload.turn_starts[nextTurnIdx]);
                if (Number.isFinite(exact) && exact >= 0) return exact;
            }
            if (nextTurnIdx === introTurnsCount && Number(fullPayload.intro_duration_seconds) > 0) {
                return Number(fullPayload.intro_duration_seconds);
            }
            return Math.max(0, fallbackTime || 0);
        }

        async function playProgressiveChunk(nextIdx, myTrackGen) {
            if (!introMode || myTrackGen !== loadGen) return;
            const entry = progressiveChunks.get(nextIdx);
            if (!entry || !entry.url) return;
            waitingForChunkIdx = null;
            const myPlayGen = ++playOpGen;
            currentChunkIdx = nextIdx;
            try {
                // Gapless double-buffered deck swap: if standby deck already decoded & buffered this Blob chunk, play it in <15ms!
                const sb = standbyAudio();
                const standbyReady = (
                    stagedStandbyIdx === nextIdx &&
                    stagedStandbyUrl === entry.url &&
                    sb.src === entry.url
                );
                if (standbyReady) {
                    const prevDeck = activeAudio();
                    activeDeckIdx = 1 - activeDeckIdx;
                    const nextDeck = activeAudio();
                    stagedStandbyUrl = '';
                    stagedStandbyIdx = -1;
                    try { prevDeck.pause(); } catch {}
                    nextDeck.muted = false;
                    nextDeck.playbackRate = RATES[rateIdx];
                    try {
                        await nextDeck.play();
                    } catch {
                        if (myTrackGen !== loadGen || myPlayGen !== playOpGen) return;
                        // Fallback to primary unlocked deck if browser policy blocked standby play()
                        activeDeckIdx = 1 - activeDeckIdx;
                        await startAudioAt(entry.url, 0, true, myTrackGen, myPlayGen);
                        prestageNextChunk();
                        return;
                    }
                    if (myTrackGen !== loadGen || myPlayGen !== playOpGen) {
                        nextDeck.pause();
                        return;
                    }
                    deckUnlocked[activeDeckIdx] = true;
                    activeSeekTarget = null;
                    root.classList.remove('is-buffering');
                    state = 'playing';
                    statusEl.textContent = '';
                    syncUI();
                    startRaf();
                    prestageNextChunk();
                    return;
                }
                await startAudioAt(entry.url, 0, true, myTrackGen, myPlayGen);
                prestageNextChunk();
            } catch {
                if (myTrackGen !== loadGen) return;
                transitionIntroToFull(chunkTimeOffset, true);
            }
        }

        function advanceProgressiveOrFull(shouldPlay) {
            const holder = pendingFull;
            if (!introMode || !holder) return;
            const myTrackGen = holder.gen;
            const clipDur = currentClipDuration();
            const nextOffset = chunkTimeOffset + clipDur;
            const nextIdx = currentChunkIdx + 1;
            const nextTurnIdx = currentChunkIdx === 0 ? introTurnsCount : nextIdx;

            // 1. Complete stereo MP3 is already ready -> hand off cleanly at the exact turn boundary!
            if (holder.payload) {
                const targetAt = computeFullHandoffOffset(holder.payload, nextTurnIdx, nextOffset);
                transitionIntroToFull(targetAt, shouldPlay);
                return;
            }

            // 2. Next progressive turn MP3 is already buffered in RAM -> swap pre-staged deck with <15ms gap!
            if (progressiveChunks.has(nextIdx)) {
                chunkTimeOffset = nextOffset;
                if (shouldPlay) {
                    playProgressiveChunk(nextIdx, myTrackGen);
                } else {
                    currentChunkIdx = nextIdx;
                    prestageNextChunk();
                    updateProgressUI();
                }
                return;
            }

            // 3. Local ONNX Yorùbá chunked stream still synthesizing next turn -> wake the millisecond it arrives!
            if (audioLang === 'yo' && introTurnsCount === 1) {
                chunkTimeOffset = nextOffset;
                waitingForChunkIdx = nextIdx;
                stopRaf();
                activeAudio().pause();
                state = 'loading';
                statusEl.textContent = 'Ń tẹ̀síwájú ìjíròrò Yorùbá…';
                syncUI();
                return;
            }

            transitionIntroToFull(null, shouldPlay);
        }

        async function swapToFull(fullPayload, targetSec, shouldPlay, myTrackGen, myPlayGen) {
            if (myTrackGen !== loadGen || !fullPayload?.audio_url) return;
            const remoteUrl = fullPayload.audio_url;
            activeRemoteUrl = remoteUrl;
            activeBlobUrl = blobCache.get(remoteUrl) || '';

            // For non-zero handoffs or forward seeks, prefer in-memory Blob URL for 0ms frame-exact seeking
            let playUrl = activeBlobUrl || remoteUrl;
            if (!activeBlobUrl && targetSec > 0.5 && !remoteUrl.startsWith('data:')) {
                const hydrated = await hydrateBlobUrl(remoteUrl);
                if (myTrackGen !== loadGen || myPlayGen !== playOpGen) return;
                if (hydrated && hydrated.startsWith('blob:')) {
                    activeBlobUrl = hydrated;
                    playUrl = hydrated;
                }
            } else if (!activeBlobUrl && !remoteUrl.startsWith('data:')) {
                // Playing cached episode from 0:00: start streaming immediately AND hydrate Blob in background for 0ms seeking!
                hydrateBlobUrl(remoteUrl).then(hydrated => {
                    if (myTrackGen !== loadGen || activeRemoteUrl !== remoteUrl) return;
                    if (hydrated && hydrated.startsWith('blob:')) {
                        activeBlobUrl = hydrated;
                    }
                }).catch(() => {});
            }

            clearStandbyDeck();
            resetIntroState();
            setRecording(fullPayload);
            if (fullPayload.hosts) currentHosts = fullPayload.hosts;
            if (playingRoundup) {
                for (const slug of fullPayload.covered_slugs || []) seen.add(slug);
            } else {
                const tr = currentTrack();
                if (tr) seen.add(tr.slug);
            }
            await startAudioAt(playUrl, targetSec, shouldPlay, myTrackGen, myPlayGen);
        }

        async function transitionIntroToFull(explicitTargetSec, shouldPlay) {
            const holder = pendingFull;
            if (!introMode || !holder) return;
            const myTrackGen = holder.gen;
            if (explicitTargetSec !== null && explicitTargetSec !== undefined) {
                pendingSeekTarget = explicitTargetSec;
            }
            if (handoffRunning) {
                // Already waiting for full episode; updated pendingSeekTarget will be honored the moment it arrives!
                if (pendingSeekTarget !== null) {
                    statusEl.textContent = `Jumping to ${fmtTime(pendingSeekTarget)}…`;
                }
                return;
            }
            handoffRunning = true;
            waitingForChunkIdx = null;
            const myPlayGen = ++playOpGen;
            const fallbackOffset = chunkTimeOffset + currentClipDuration();
            const nextTurnForHandoff = currentChunkIdx === 0 ? introTurnsCount : (currentChunkIdx + 1);

            try {
                let fullPayload = holder.payload;
                if (!fullPayload) {
                    stopRaf();
                    activeAudio().pause();
                    state = 'loading';
                    statusEl.textContent = pendingSeekTarget !== null
                        ? `Jumping to ${fmtTime(pendingSeekTarget)}…`
                        : (audioLang === 'yo' ? 'Ń tẹ̀síwájú ìjíròrò Yorùbá…' : 'Continuing discussion…');
                    syncUI();
                    try {
                        fullPayload = await holder.promise;
                    } catch {
                        if (myTrackGen !== loadGen) return;
                        // Single clean automatic retry if background generation hit a transient blip
                        fullPayload = await holder.retry();
                    }
                }
                if (myTrackGen !== loadGen || myPlayGen !== playOpGen) {
                    handoffRunning = false;
                    return;
                }
                const targetAt = pendingSeekTarget !== null
                    ? pendingSeekTarget
                    : computeFullHandoffOffset(fullPayload, nextTurnForHandoff, fallbackOffset);
                await swapToFull(fullPayload, targetAt, shouldPlay, myTrackGen, myPlayGen);
            } catch {
                handoffRunning = false;
                if (myTrackGen !== loadGen) return;
                resetIntroState();
                state = 'idle';
                statusEl.textContent = audioLang === 'yo' ? 'Tẹ̀ ẹ́ láti tẹ̀síwájú ìgbóhùnsáfẹ́fẹ́.' : 'Tap play to continue the full episode.';
                syncUI();
            }
        }

        async function playCurrent(resumeTime = 0) {
            waiting = false;
            if (queueState) queueState.textContent = '';
            claimExclusive();
            const myTrackGen = ++loadGen;
            const myPlayGen = ++playOpGen;
            resetIntroState();
            activeRemoteUrl = '';
            activeBlobUrl = '';

            if (activeOriginal && activeOriginal.url) {
                activeRemoteUrl = activeOriginal.url;
                state = 'loading';
                statusEl.textContent = '';
                syncUI();
                try {
                    pingOriginalPlay(activeOriginal.id);
                    await startAudioAt(activeOriginal.url, resumeTime, true, myTrackGen, myPlayGen);
                } catch {
                    if (myTrackGen !== loadGen) return;
                    state = 'idle';
                    statusEl.textContent = 'Episode audio could not load. Tap play to try again.';
                    syncUI();
                }
                return;
            }

            const tr = currentTrack();
            const isRoundupNow = playingRoundup;
            const deskNow = deskSlug;
            const slugNow = tr?.slug || '';
            const langNow = audioLang;
            const cacheKey = isRoundupNow
                ? `roundup|${deskNow || 'all'}|${langNow}`
                : `story|${slugNow}|full|${langNow}`;
            const cachedEntry = audioCache.get(cacheKey);
            const hasFullCached = Boolean(cachedEntry && Date.now() < cachedEntry.until);
            const introEntry = introCache.get(cacheKey);
            const hasIntroCached = Boolean(introEntry && Date.now() < introEntry.until);

            // Unlock both double-buffered media decks synchronously inside the user tap gesture
            if (!hasFullCached) {
                unlockAudioForGesture();
            }

            state = 'loading';
            statusEl.textContent = (hasFullCached || hasIntroCached) ? '' : (langNow === 'yo' ? 'Ń bẹ̀rẹ̀ ìgbóhùnsáfẹ́fẹ́ Yorùbá…' : (isRoundupNow ? 'Tuning into studio show…' : 'Starting podcast…'));
            syncUI();

            const onChunkProgress = (info) => {
                if (myTrackGen !== loadGen || !info) return;
                if (Number.isInteger(info.chunk) && info.chunk_audio_url) {
                    const chunkBlobUrl = toEphemeralMediaUrl(info.chunk_audio_url);
                    progressiveChunks.set(info.chunk, {
                        url: chunkBlobUrl,
                        duration: Number(info.chunk_duration_seconds) || 0,
                    });
                    if (introMode && waitingForChunkIdx === info.chunk && !handoffRunning) {
                        playProgressiveChunk(info.chunk, myTrackGen);
                        return;
                    }
                    // Pre-decode & pre-stage next turn onto standby deck while current turn plays!
                    prestageNextChunk();
                }
                if (!info.total_chunks) return;
                if (state === 'loading' || handoffRunning) {
                    const done = Math.min(Number(info.next_chunk) || 1, Number(info.total_chunks));
                    statusEl.textContent = langNow === 'yo'
                        ? `Ń ṣètò ìjíròrò Yorùbá (${done}/${info.total_chunks})…`
                        : `Preparing discussion (${done}/${info.total_chunks})…`;
                }
            };

            try {
                // Fast path 1: Full episode is already cached in memory / CDN -> plays in ~0.05s from RAM Blob
                if (hasFullCached || resumeTime > 0) {
                    const payload = hasFullCached
                        ? cachedEntry.data
                        : (isRoundupNow
                            ? await fetchRoundupShow(deskNow, false, langNow, onChunkProgress)
                            : await fetchPodcastTrack(slugNow, 'full', false, langNow, onChunkProgress));
                    if (myTrackGen !== loadGen || myPlayGen !== playOpGen) return;
                    await swapToFull(payload, resumeTime, true, myTrackGen, myPlayGen);
                    return;
                }

                // Fast path 2: Intro + background full generation (skip parallel full launch for Yorùbá ONNX to avoid 1-vCPU contention)
                const isFreshIntro = knownUncached.has(cacheKey) && !hasIntroCached;
                const launchFull = buildFullFetcher(
                    isRoundupNow,
                    deskNow,
                    slugNow,
                    langNow,
                    onChunkProgress,
                    langNow === 'yo' ? 1 : null,
                );
                const fullPromiseEarly = (langNow !== 'yo' && (knownUncached.has(cacheKey) || inflight.has(cacheKey) || hasIntroCached)) ? launchFull() : null;
                const introPayload = isRoundupNow
                    ? await fetchRoundupIntro(deskNow, false, langNow, isFreshIntro)
                    : await fetchPodcastIntro(slugNow, 'full', false, langNow, isFreshIntro);
                if (myTrackGen !== loadGen || myPlayGen !== playOpGen) return;

                // If Cloudflare R2 / Media CDN already had the finished full MP3, play it directly right away!
                if (introPayload.stage === 'full' || introPayload.cached) {
                    await swapToFull(introPayload, 0, true, myTrackGen, myPlayGen);
                    return;
                }

                // Stage 1: Play inline opening immediately (decoded to binary Blob URL) while progressive turns & full episode stream in background
                introMode = true;
                currentChunkIdx = 0;
                chunkTimeOffset = 0;
                waitingForChunkIdx = null;
                introDuration = Number(introPayload.intro_duration_seconds) || 0;
                introTurnsCount = Math.max(1, Number(introPayload.intro_turns_count) || (langNow === 'yo' ? 1 : 2));
                if (introPayload.hosts) currentHosts = introPayload.hosts;
                setRecording(introPayload);

                const fullPromise = fullPromiseEarly || launchFull();
                const holder = {
                    promise: fullPromise,
                    retry: () => {
                        audioCache.delete(cacheKey);
                        return launchFull();
                    },
                    payload: null,
                    gen: myTrackGen,
                };
                pendingFull = holder;

                fullPromise.then(fullPayload => {
                    if (myTrackGen !== loadGen || pendingFull !== holder) return;
                    holder.payload = fullPayload;
                    // Upgrade waveform & exact duration live while intro/chunks continue playing
                    setRecording(fullPayload);
                    if (fullPayload.hosts) currentHosts = fullPayload.hosts;
                    // Pre-download full CDN MP3 into RAM (Blob URL) BEFORE chunk ends -> 0ms handoff & 0ms seeking!
                    if (fullPayload.audio_url && !fullPayload.audio_url.startsWith('data:')) {
                        hydrateBlobUrl(fullPayload.audio_url).catch(() => {});
                    }
                    updateProgressUI();
                    if (waitingForChunkIdx !== null && introMode && !handoffRunning) {
                        const resumeIdx = waitingForChunkIdx;
                        const targetAt = computeFullHandoffOffset(fullPayload, resumeIdx, chunkTimeOffset);
                        transitionIntroToFull(targetAt, true);
                    }
                }).catch(() => {
                    if (myTrackGen !== loadGen || pendingFull !== holder) return;
                    if (waitingForChunkIdx !== null && introMode && !handoffRunning) {
                        transitionIntroToFull(chunkTimeOffset, true);
                    }
                });

                const introBlobUrl = toEphemeralMediaUrl(introPayload.audio_url);
                await startAudioAt(introBlobUrl, 0, true, myTrackGen, myPlayGen);
                prestageNextChunk();
            } catch (err) {
                if (myTrackGen !== loadGen) return;
                const curSrc = activeAudio().getAttribute('src') || '';
                if (err && err.name === 'NotAllowedError' && curSrc && curSrc !== SILENT_WAV) {
                    state = 'paused';
                    statusEl.textContent = 'Tap play once more to start audio.';
                    syncUI();
                    return;
                }
                resetIntroState();
                state = 'idle';
                statusEl.textContent = 'Podcast audio could not load right now. Tap play to try again.';
                syncUI();
            }
        }

        function pausePlayback() {
            // Bump playOpGen ONLY (never loadGen) so background full-episode generation & Blob hydration stay alive!
            playOpGen++;
            clearSeekWatchdog();
            stopRaf();
            decks.forEach(d => { try { d.pause(); } catch {} });
            if (state === 'playing' || state === 'loading') {
                state = 'paused';
                statusEl.textContent = '';
                syncUI();
            }
        }

        function resumePlayback() {
            claimExclusive();
            const myPlayGen = ++playOpGen;
            const el = activeAudio();
            if (introMode && pendingFull) {
                if (waitingForChunkIdx !== null) {
                    const targetIdx = waitingForChunkIdx;
                    if (pendingFull.payload) {
                        transitionIntroToFull(computeFullHandoffOffset(pendingFull.payload, targetIdx, chunkTimeOffset), true);
                    } else if (progressiveChunks.has(targetIdx)) {
                        playProgressiveChunk(targetIdx, loadGen);
                    } else {
                        state = 'loading';
                        statusEl.textContent = 'Ń tẹ̀síwájú ìjíròrò Yorùbá…';
                        syncUI();
                    }
                    return;
                }
                if (pendingSeekTarget !== null) {
                    transitionIntroToFull(pendingSeekTarget, true);
                    return;
                }
                const clipDur = currentClipDuration();
                if (el.ended || (clipDur > 0 && el.currentTime >= clipDur - 0.35)) {
                    advanceProgressiveOrFull(true);
                    return;
                }
            }
            if (el.src && el.src !== SILENT_WAV && el.readyState >= 1) {
                el.muted = false;
                el.playbackRate = RATES[rateIdx];
                el.play().then(() => {
                    if (myPlayGen !== playOpGen) return;
                    activeSeekTarget = null;
                    root.classList.remove('is-buffering');
                    state = 'playing';
                    statusEl.textContent = '';
                    syncUI();
                    startRaf();
                }).catch(() => playCurrent(activeCurrentTime() || 0));
                return;
            }
            if (introMode && pendingFull) {
                transitionIntroToFull(pendingSeekTarget, true);
                return;
            }
            playCurrent(0);
        }

        function stopAll() {
            waiting = false;
            setSleep(0);
            loadGen++;
            playOpGen++;
            activeOriginal = null;
            resetIntroState();
            activeRemoteUrl = '';
            activeBlobUrl = '';
            stopRaf();
            decks.forEach(d => { try { d.pause(); } catch {} });
            try { activeAudio().currentTime = 0; } catch {}
            state = 'idle';
            statusEl.textContent = '';
            if (activeController === controller) {
                stickyBar.hidden = true;
            }
            syncUI();
        }

        function togglePlay() {
            if (state === 'playing' || state === 'loading') {
                pausePlayback();
            } else if (state === 'paused') {
                resumePlayback();
            } else {
                playCurrent(0);
            }
        }

        function playDailyShow() {
            if (playingRoundup && !activeOriginal && state !== 'idle') {
                togglePlay();
                return;
            }
            if (!playingRoundup || activeOriginal) {
                loadGen++;
                playOpGen++;
                activeOriginal = null;
                currentHosts = '';
                resetIntroState();
                activeRemoteUrl = '';
                activeBlobUrl = '';
                setRecording();
                playingRoundup = true;
                const el = activeAudio();
                el.pause();
                el.removeAttribute('src');
                el.load();
                state = 'idle';
            }
            playCurrent(0);
            root.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }

        function playOriginal(btn) {
            const url = (btn.dataset.origUrl || '').trim();
            const id = (btn.dataset.origId || '').trim();
            if (!url) return;
            if (activeOriginal && activeOriginal.id === id) {
                togglePlay();
                return;
            }
            waiting = false;
            loadGen++;
            playOpGen++;
            resetIntroState();
            activeRemoteUrl = url;
            activeBlobUrl = '';
            playingRoundup = false;
            activeOriginal = {
                id,
                url,
                title: btn.dataset.origTitle || 'Studio Audio',
                show: btn.dataset.origShow || 'Imole Originals',
                hosts: btn.dataset.origHosts || '',
                duration: Number(btn.dataset.origDuration) || 0,
                cover: btn.dataset.origCover || '',
                detailUrl: btn.dataset.origDetailUrl || '/audio',
                card: btn.closest('.orig-pod-card'),
            };
            setRecording({
                duration_seconds: activeOriginal.duration,
                waveform: buildStudioWaveform(`${id}:${activeOriginal.title}`),
            });
            const el = activeAudio();
            el.pause();
            el.removeAttribute('src');
            el.load();
            state = 'idle';
            syncUI();
            playCurrent(0);
        }

        function seekToSeconds(rawTarget) {
            const totalDur = activeDuration();
            const maxAllowed = totalDur > 0 ? Math.max(0, totalDur - 0.15) : Math.max(0, rawTarget);
            const target = Math.max(0, Math.min(maxAllowed, rawTarget));
            const wasPlaying = state === 'playing' || state === 'loading';
            const el = activeAudio();

            // Case 1: Still playing Turn 0 or a progressive Yorùbá turn clip
            if (introMode) {
                const clipLen = currentClipDuration();
                if (
                    clipLen > 0 &&
                    target >= chunkTimeOffset &&
                    target < chunkTimeOffset + clipLen - 0.35 &&
                    !handoffRunning &&
                    waitingForChunkIdx === null
                ) {
                    try { el.currentTime = Math.max(0, target - chunkTimeOffset); } catch {}
                    updateProgressUI();
                    return;
                }
                transitionIntroToFull(target, wasPlaying);
                return;
            }

            if (!el.src) return;
            const myTrackGen = loadGen;
            const myPlayGen = ++playOpGen;

            // Case 2: Full episode already hydrated to RAM Blob URL -> instant 0ms seek with zero network stall!
            if (activeBlobUrl && el.src !== activeBlobUrl) {
                startAudioAt(activeBlobUrl, target, wasPlaying, myTrackGen, myPlayGen).catch(() => {});
                return;
            }

            clearSeekWatchdog();
            activeSeekTarget = target;
            try { el.currentTime = target; } catch {}
            updateProgressUI();

            // Watchdog: if streaming over network stalls on seek (>1.2s), seamlessly upgrade to RAM Blob URL at exact target!
            if (activeRemoteUrl && (!el.src || !el.src.startsWith('blob:'))) {
                seekWatchdog = setTimeout(async () => {
                    const curEl = activeAudio();
                    if (myTrackGen !== loadGen || myPlayGen !== playOpGen) return;
                    if (!curEl.seeking && curEl.readyState >= 3 && !root.classList.contains('is-buffering')) {
                        activeSeekTarget = null;
                        return;
                    }
                    const hydrated = await hydrateBlobUrl(activeRemoteUrl);
                    if (myTrackGen !== loadGen || myPlayGen !== playOpGen) return;
                    if (hydrated && hydrated.startsWith('blob:')) {
                        activeBlobUrl = hydrated;
                        startAudioAt(hydrated, target, state === 'playing' || wasPlaying, myTrackGen, myPlayGen).catch(() => {});
                    }
                }, 1200);
            }
        }

        function skipBy(deltaSeconds) {
            if (!activeAudio().src && !introMode) return;
            const baseTime = (handoffRunning && pendingSeekTarget !== null)
                ? pendingSeekTarget
                : activeCurrentTime();
            seekToSeconds(baseTime + deltaSeconds);
        }

        function selectTrack(index, autoplay) {
            waiting = false;
            if (!tracks.length) return;
            const next = Math.max(0, Math.min(tracks.length - 1, index));
            if (!activeOriginal && !playingRoundup && next === currentIdx && state === 'playing' && autoplay) {
                pausePlayback();
                return;
            }
            loadGen++;
            playOpGen++;
            activeOriginal = null;
            currentHosts = '';
            resetIntroState();
            activeRemoteUrl = '';
            activeBlobUrl = '';
            setRecording();
            playingRoundup = false;
            currentIdx = next;
            preloadedIdx = -1;
            const el = activeAudio();
            el.pause();
            el.removeAttribute('src');
            el.load();
            state = 'idle';
            syncUI();
            if (autoplay) playCurrent(0);
        }

        decks.forEach((el) => {
            el.addEventListener('loadedmetadata', () => {
                if (el !== activeAudio()) return;
                if (Number.isFinite(el.duration) && el.duration > 0) {
                    if (!introMode) {
                        measuredDuration = el.duration;
                        if (activeOriginal && activeOriginal.card) {
                            const pill = activeOriginal.card.querySelector('.orig-pod-dur');
                            if (pill) {
                                pill.textContent = fmtTime(el.duration);
                                pill.hidden = false;
                            }
                        } else if (!playingRoundup && trackButtons[currentIdx]) {
                            const pill = trackButtons[currentIdx].closest('li').querySelector('.audio-ep-dur-pill');
                            pill.textContent = fmtTime(el.duration);
                            pill.hidden = false;
                        }
                    } else if (currentChunkIdx === 0 && !introDuration) {
                        introDuration = el.duration;
                    }
                    updateProgressUI();
                }
            });

            el.addEventListener('waiting', () => {
                if (el !== activeAudio()) return;
                if (state === 'playing' && (!el.src || !el.src.startsWith('blob:'))) {
                    if (activeBlobUrl && el.src !== activeBlobUrl && !introMode) {
                        const resumeAt = Number.isFinite(el.currentTime) ? el.currentTime : 0;
                        const myTrackGen = loadGen;
                        const myPlayGen = ++playOpGen;
                        startAudioAt(activeBlobUrl, resumeAt, true, myTrackGen, myPlayGen).catch(() => {});
                        return;
                    }
                    root.classList.add('is-buffering');
                }
            });

            el.addEventListener('playing', () => {
                if (el !== activeAudio()) return;
                clearSeekWatchdog();
                activeSeekTarget = null;
                root.classList.remove('is-buffering');
            });

            el.addEventListener('seeked', () => {
                if (el !== activeAudio()) return;
                clearSeekWatchdog();
                activeSeekTarget = null;
                root.classList.remove('is-buffering');
                updateProgressUI();
            });

            el.addEventListener('ended', async () => {
                if (el !== activeAudio()) return;
                if (introMode && pendingFull) {
                    advanceProgressiveOrFull(true);
                    return;
                }
                stopRaf();
                if (activeOriginal) {
                    state = 'idle';
                    try { el.currentTime = 0; } catch {}
                    syncUI();
                    return;
                }
                if (autoplay?.checked) {
                    advance();
                } else {
                    state = 'idle';
                    try { el.currentTime = 0; } catch {}
                    syncUI();
                }
            });

            el.addEventListener('error', () => {
                if (el !== activeAudio()) return;
                const curSrc = el.getAttribute('src') || '';
                if (!curSrc || curSrc === SILENT_WAV) return;
                if (curSrc.startsWith('blob:') && activeRemoteUrl) {
                    blobCache.delete(activeRemoteUrl);
                    activeBlobUrl = '';
                    const resumeAt = Number.isFinite(el.currentTime) ? el.currentTime : 0;
                    const myTrackGen = loadGen;
                    const myPlayGen = ++playOpGen;
                    startAudioAt(activeRemoteUrl, resumeAt, state === 'playing' || state === 'loading', myTrackGen, myPlayGen).catch(() => {});
                    return;
                }
                if (state === 'playing' || state === 'loading') {
                    resetIntroState();
                    stopRaf();
                    state = 'idle';
                    statusEl.textContent = 'Stream interrupted. Tap play to reconnect.';
                    syncUI();
                }
            });
        });

        playBtn.addEventListener('click', togglePlay);

        speedBtn.addEventListener('click', () => {
            rateIdx = (rateIdx + 1) % RATES.length;
            saveRateIndex(rateIdx);
            decks.forEach(d => { d.playbackRate = RATES[rateIdx]; });
            syncUI();
        });

        root.querySelectorAll('[data-seek]').forEach(btn => {
            btn.addEventListener('click', () => skipBy(Number(btn.dataset.seek) || 0));
        });

        async function stepEpisode(direction) {
            if (!tracks.length) return;
            const generation = loadGen;
            const play = state === 'playing' || state === 'loading';
            if (direction < 0 && (playingRoundup || activeOriginal || currentIdx === 0)) {
                if (activeAudio().src) seekToSeconds(0);
                return;
            }
            const index = (playingRoundup || activeOriginal) ? 0 : currentIdx + direction;
            if (index >= tracks.length && hasMore) await loadEpisodes();
            if (generation !== loadGen) return;
            if (index < tracks.length) selectTrack(index, play);
            else if (queueState) queueState.textContent = 'You’re at the end of the queue.';
        }

        root.querySelectorAll('[data-step]').forEach(btn => {
            btn.addEventListener('click', () => stepEpisode(Number(btn.dataset.step)));
        });

        seekInput.addEventListener('pointerdown', () => { isSeeking = true; });
        seekInput.addEventListener('input', () => {
            isSeeking = true;
            const pct = Number(seekInput.value) / 1000;
            updateProgressUI(pct);
            if (scrubTip) {
                scrubTip.hidden = false;
                scrubTip.textContent = fmtTime(pct * activeDuration());
                scrubTip.style.left = (pct * 100).toFixed(1) + '%';
            }
        });
        const finishSeek = () => {
            if (!isSeeking) return;
            isSeeking = false;
            if (scrubTip) scrubTip.hidden = true;
            const pct = Number(seekInput.value) / 1000;
            seekToSeconds(pct * activeDuration());
        };
        seekInput.addEventListener('change', finishSeek);
        seekInput.addEventListener('pointerup', finishSeek);
        seekInput.addEventListener('pointercancel', finishSeek);

        if (isBriefing) {
            const epList = document.querySelector('.audio-ep-list');
            if (epList) {
                epList.addEventListener('click', event => {
                    const button = event.target.closest('[data-track]');
                    if (!button) return;
                    const index = Number(button.dataset.track);
                    if (!activeOriginal && !playingRoundup && index === currentIdx) togglePlay();
                    else selectTrack(index, true);
                });
            }
            const origGrid = document.getElementById('orig-pods-grid');
            if (origGrid) {
                origGrid.addEventListener('click', event => {
                    const button = event.target.closest('[data-orig-audio-btn]');
                    if (!button) return;
                    playOriginal(button);
                });
            }
            const playAllBtn = document.getElementById('audio-play-all-btn');
            if (playAllBtn) {
                playAllBtn.addEventListener('click', () => {
                    if (supportsRoundup) playDailyShow();
                    else if (state === 'playing') pausePlayback();
                    else selectTrack(0, true);
                });
            }
        }

        bindStickyBarOnce(stickyBar);

        const timer = q('.voice-timer');
        const options = q('.sleep-options');
        let timeout;
        function setSleep(minutes) {
            clearTimeout(timeout);
            timer.querySelector('span').textContent = minutes ? minutes + ' min' : 'Sleep';
            timer.classList.toggle('is-set', minutes > 0);
            timer.setAttribute('aria-label', minutes ? 'Sleep timer set for ' + minutes + ' minutes' : 'Set sleep timer');
            options.querySelectorAll('[aria-pressed]').forEach(btn => {
                btn.setAttribute('aria-pressed', Number(btn.value) === minutes ? 'true' : 'false');
            });
            if (minutes) timeout = setTimeout(() => {
                waiting = false;
                pausePlayback();
                setSleep(0);
            }, minutes * 60000);
        }
        timer.onclick = () => {
            options.returnValue = 'cancel';
            options.showModal();
        };
        options.onclose = () => {
            if (options.returnValue !== 'cancel') setSleep(Number(options.returnValue));
        };

        // A normal document navigation destroys its media. Keep the listening tab alive.
        document.addEventListener('click', event => {
            const link = event.target.closest('a[href]');
            if (event.defaultPrevented || !link || link.target || link.hasAttribute('download') ||
                !['playing', 'loading'].includes(state) || event.button || event.metaKey || event.ctrlKey ||
                event.shiftKey || event.altKey || !/^https?:$/.test(link.protocol) ||
                (link.pathname === location.pathname && link.search === location.search && link.hash)) return;
            link.target = '_blank';
            link.relList.add('noopener');
            setTimeout(() => link.removeAttribute('target'), 0);
        });

        const controller = { togglePlay, pausePlayback, stopAll, skipBy };
        syncUI();

        // Quota-safe cache probe & click-intent pre-warmer:
        // 1. Passive scroll ONLY runs lightweight ?cached=1 (zero unclicked synthesis, protects Vercel & Supabase quotas).
        // 2. Explicit user intent (hover/touch/focus on Play or clicking EN|YO toggle) warms stage=intro once for instant start.
        let prefetched = false;
        const intentWarmed = new Set();
        const activeCacheKeyFor = (langNow) => (
            playingRoundup
                ? `roundup|${deskSlug || 'all'}|${langNow}`
                : (currentTrack()?.slug ? `story|${currentTrack().slug}|full|${langNow}` : '')
        );
        const prewarmUncached = (langNow = audioLang) => {
            if (navigator.connection?.saveData) return;
            if (state !== 'idle' || activeOriginal) return;
            const key = activeCacheKeyFor(langNow);
            if (!key || intentWarmed.has(key)) return;
            const savedFull = audioCache.get(key);
            if (savedFull && Date.now() < savedFull.until) return;
            const savedIntro = introCache.get(key);
            if (savedIntro && Date.now() < savedIntro.until) return;
            if (introInflight.has(key)) return;

            intentWarmed.add(key);
            const isFresh = knownUncached.has(key);
            const tr = currentTrack();
            const introReq = playingRoundup
                ? fetchRoundupIntro(deskSlug, false, langNow, isFresh)
                : (tr?.slug ? fetchPodcastIntro(tr.slug, 'full', false, langNow, isFresh) : null);
            if (introReq) {
                introReq.then(payload => {
                    if (state !== 'idle' || activeCacheKeyFor(audioLang) !== key) return;
                    if (payload?.hosts) currentHosts = payload.hosts;
                    if (payload?.stage === 'full' && payload?.audio_url) {
                        setRecording(payload);
                        updateProgressUI();
                    }
                }).catch(() => {
                    intentWarmed.delete(key);
                });
            }
        };

        // Click-intent warming: mouse hover (~300–1200ms head start), mobile touchstart (~150–300ms), keyboard focus
        playBtn.addEventListener('pointerenter', (e) => {
            if (e.pointerType === 'mouse') prewarmUncached(audioLang);
        });
        playBtn.addEventListener('touchstart', () => {
            prewarmUncached(audioLang);
        }, { passive: true });
        playBtn.addEventListener('focus', () => {
            prewarmUncached(audioLang);
        });

        const probeCached = (langNow, warmIfUncached = false) => {
            if (state !== 'idle' || playingRoundup !== supportsRoundup || currentIdx !== 0) return;
            if (!supportsRoundup && !tracks[0]?.slug) return;
            const key = supportsRoundup
                ? `roundup|${deskSlug || 'all'}|${langNow}`
                : `story|${tracks[0].slug}|full|${langNow}`;
            const saved = audioCache.get(key);
            if (saved && Date.now() < saved.until && saved.data?.audio_url) {
                setRecording(saved.data);
                if (saved.data.hosts) currentHosts = saved.data.hosts;
                updateProgressUI();
                return;
            }
            const path = supportsRoundup
                ? `roundup?cached=1&desk=${encodeURIComponent(deskSlug)}&lang=${langNow}`
                : `article/${encodeURIComponent(tracks[0].slug)}?cached=1&lang=${langNow}`;
            fetch('/api/audio/' + path, { headers: { Accept: 'application/json', 'X-Audio-Prefetch': '1' } })
                .then(response => response.json()).then(data => {
                if (!data.ok || !data.audio_url) {
                    knownUncached.add(key);
                    if (warmIfUncached && audioLang === langNow) prewarmUncached(langNow);
                    return;
                }
                if (state !== 'idle' || playingRoundup !== supportsRoundup || currentIdx !== 0 || audioLang !== langNow) return;
                knownUncached.delete(key);
                audioCache.set(key, { data, until: Date.now() + 90000 });
                setRecording(data);
                if (data.hosts) currentHosts = data.hosts;
                updateProgressUI();
                if (!data.audio_url.startsWith('data:')) {
                    hydrateBlobUrl(data.audio_url).catch(() => {});
                }
            }).catch(() => {});
        };

        // Compact EN | YO toggle on Daily Roundup / Audio Hub players (switches English <-> Fluent Yorùbá with zero reload)
        const langBtns = [...root.querySelectorAll('.voice-lang-btn[data-audio-lang]')];
        if (langBtns.length) {
            langBtns.forEach((btn) => {
                btn.addEventListener('click', () => {
                    const nextLang = normLang(btn.dataset.audioLang);
                    if (nextLang === audioLang) return;
                    const wasPlaying = (state === 'playing' || state === 'loading');
                    stopAll();
                    audioLang = nextLang;
                    root.dataset.lang = nextLang;
                    prefetched = false;
                    langBtns.forEach((b) => {
                        const isAct = normLang(b.dataset.audioLang) === nextLang;
                        b.classList.toggle('is-active', isAct);
                        b.setAttribute('aria-pressed', String(isAct));
                    });
                    if (kickerTitle && supportsRoundup && !deskSlug) {
                        kickerTitle.textContent = nextLang === 'yo' ? 'Ìgbóhùnsáfẹ́fẹ́ Òjòòjúmọ́' : programmeTitle;
                    }
                    setRecording();
                    updateProgressUI();
                    if (wasPlaying) {
                        playCurrent(0);
                    } else if (!navigator.connection?.saveData) {
                        // User explicitly selected this language: check cache and warm Turn 0 if uncached!
                        probeCached(nextLang, true);
                    }
                });
            });
        }

        if (!navigator.connection?.saveData) {
            if ('IntersectionObserver' in window) {
                const warm = new IntersectionObserver(entries => {
                    if (!entries[0].isIntersecting) return;
                    warm.disconnect();
                    if (prefetched || state !== 'idle') return;
                    prefetched = true;
                    probeCached(audioLang, false);
                }, {rootMargin: '160px'});
                warm.observe(root);
            }
        }
    }

    function mountDirectAudio(root) {
        const mediaUrl = (root.dataset.directAudio || '').trim();
        if (!mediaUrl) return;
        const episodeId = (root.dataset.episodeId || '').trim();
        const title = root.dataset.title || 'Studio Audio Podcast';
        const showName = root.dataset.show || 'Imole Originals';
        const hosts = root.dataset.hosts || '';
        const cover = root.dataset.cover || '';
        const initialDuration = Number(root.dataset.duration) || 0;

        const q = sel => root.querySelector(sel);
        const playBtn = q('.voice-play');
        const speedBtn = q('.voice-speed');
        const barsWrap = q('.voice-bars');
        const playhead = q('.voice-playhead');
        const scrubTip = q('.voice-scrub-tip');
        const seekInput = q('.voice-waveform input[type="range"]');
        const elapsedEl = q('.voice-elapsed');
        const sepEl = q('.voice-sep');
        const totalEl = q('.voice-total');
        const statusEl = q('.voice-status');
        const timerBtn = q('.voice-timer');
        const timerDialog = q('.sleep-options');

        const audio = new Audio();
        audio.preload = 'metadata';

        let measuredDuration = initialDuration;
        let rateIdx = getSavedRateIndex();
        let state = 'idle'; // idle | loading | playing | paused
        let rafId = null;
        let isSeeking = false;
        let sleepTimer = null;

        barsWrap.innerHTML = '';
        const levels = buildStudioWaveform(`${episodeId}:${title}`);
        const barElements = levels.map(level => {
            const bar = document.createElement('i');
            bar.style.height = Math.max(8, Math.min(96, level)) + '%';
            barsWrap.appendChild(bar);
            return bar;
        });

        const stickyBar = createStickyBar();
        bindStickyBarOnce(stickyBar);
        let playerVisible = true;
        if ('IntersectionObserver' in window) {
            new IntersectionObserver(entries => {
                playerVisible = entries[0]?.isIntersecting ?? true;
                syncStickyVisibility();
            }, { threshold: 0.15 }).observe(root);
        }

        function activeDuration() {
            return Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : measuredDuration;
        }

        function syncStickyVisibility() {
            if (activeController !== controller) return;
            const show = !playerVisible && (state === 'playing' || state === 'paused' || state === 'loading');
            stickyBar.hidden = !show;
            stickyBar.classList.toggle('is-playing', state === 'playing');
            if (show) {
                stickyBar.querySelector('.psg-mini-title').textContent = title;
                stickyBar.querySelector('.psg-mini-play').setAttribute('aria-label', state === 'playing' ? 'Pause podcast' : 'Resume podcast');
                updateProgressUI();
            }
        }

        function updateProgressUI(forcePct) {
            const dur = activeDuration();
            const cur = forcePct !== undefined ? (forcePct * dur) : (Number.isFinite(audio.currentTime) ? audio.currentTime : 0);
            const pct = dur > 0 ? Math.max(0, Math.min(1, cur / dur)) : 0;
            const showElapsed = state !== 'idle' || cur > 0;

            elapsedEl.hidden = !showElapsed;
            sepEl.hidden = !showElapsed;
            elapsedEl.textContent = fmtTime(cur);
            totalEl.textContent = dur ? fmtTime(dur) : '–:––';
            seekInput.disabled = !audio.src && !dur;

            if (!isSeeking) seekInput.value = String(Math.round(pct * 1000));
            seekInput.setAttribute('aria-valuetext', `${fmtTime(cur)} of ${fmtTime(dur)}`);

            const activeIndex = Math.floor(pct * BAR_COUNT);
            for (let i = 0; i < BAR_COUNT; i++) {
                barElements[i].classList.toggle('played', i < activeIndex);
            }
            if (playhead) {
                playhead.style.left = (pct * 100).toFixed(2) + '%';
                playhead.style.opacity = showElapsed ? '1' : '0';
            }
            if (activeController === controller && !stickyBar.hidden) {
                const fill = stickyBar.querySelector('.psg-mini-progress-fill');
                const timeEl = stickyBar.querySelector('.psg-mini-time');
                if (fill) fill.style.width = (pct * 100).toFixed(2) + '%';
                if (timeEl) timeEl.textContent = `${fmtTime(cur)} / ${dur ? fmtTime(dur) : '–:––'}`;
            }
        }

        function startRaf() {
            stopRaf();
            let last = 0;
            const tick = now => {
                if (!isSeeking && now - last > 48) {
                    updateProgressUI();
                    last = now;
                }
                if (state === 'playing') rafId = requestAnimationFrame(tick);
            };
            rafId = requestAnimationFrame(tick);
        }

        function stopRaf() {
            if (rafId !== null) {
                cancelAnimationFrame(rafId);
                rafId = null;
            }
        }

        function updateMediaSession() {
            if (!('mediaSession' in navigator)) return;
            try {
                navigator.mediaSession.metadata = new MediaMetadata({
                    title,
                    artist: `Imole Media House · ${hosts || showName}`,
                    album: showName,
                    artwork: cover ? [{ src: cover, sizes: '512x512' }] : [],
                });
                navigator.mediaSession.playbackState = state === 'playing' ? 'playing' : state === 'paused' ? 'paused' : 'none';
                navigator.mediaSession.setActionHandler('play', () => { if (state !== 'playing') playAudio(); });
                navigator.mediaSession.setActionHandler('pause', () => pausePlayback());
                navigator.mediaSession.setActionHandler('seekbackward', () => skipBy(-15));
                navigator.mediaSession.setActionHandler('seekforward', () => skipBy(15));
            } catch {}
        }

        function syncUI() {
            root.classList.toggle('is-playing', state === 'playing');
            root.classList.toggle('is-loading', state === 'loading');
            root.classList.toggle('is-paused', state === 'paused');
            playBtn.setAttribute(
                'aria-label',
                state === 'loading' ? 'Loading podcast' : state === 'playing' ? 'Pause podcast' : state === 'paused' ? 'Resume podcast' : `Play ${title}`
            );
            speedBtn.textContent = RATES[rateIdx] + '×';
            speedBtn.setAttribute('aria-label', `Playback speed ${RATES[rateIdx]}×`);
            updateProgressUI();
            syncStickyVisibility();
            updateMediaSession();
        }

        function claimExclusive() {
            if (activeController && activeController !== controller) {
                activeController.pausePlayback();
            }
            activeController = controller;
        }

        async function playAudio() {
            claimExclusive();
            if (!audio.src) {
                audio.src = mediaUrl;
                audio.load();
            }
            audio.playbackRate = RATES[rateIdx];
            state = 'loading';
            statusEl.textContent = '';
            syncUI();
            try {
                await audio.play();
                pingOriginalPlay(episodeId);
                state = 'playing';
                syncUI();
                startRaf();
            } catch {
                state = 'idle';
                statusEl.textContent = 'Could not start playback. Tap play to try again.';
                syncUI();
            }
        }

        function pausePlayback() {
            stopRaf();
            audio.pause();
            if (state === 'playing' || state === 'loading') {
                state = 'paused';
                syncUI();
            }
        }

        function stopAll() {
            setSleep(0);
            stopRaf();
            audio.pause();
            try { audio.currentTime = 0; } catch {}
            state = 'idle';
            statusEl.textContent = '';
            if (activeController === controller) stickyBar.hidden = true;
            syncUI();
        }

        function togglePlay() {
            if (state === 'playing' || state === 'loading') pausePlayback();
            else playAudio();
        }

        function seekToSeconds(raw) {
            const dur = activeDuration();
            const target = dur > 0 ? Math.max(0, Math.min(dur - 0.1, raw)) : Math.max(0, raw);
            if (!audio.src) {
                audio.src = mediaUrl;
                audio.load();
            }
            try { audio.currentTime = target; } catch {}
            updateProgressUI();
        }

        function skipBy(delta) {
            seekToSeconds((Number.isFinite(audio.currentTime) ? audio.currentTime : 0) + delta);
        }

        function setSleep(minutes) {
            clearTimeout(sleepTimer);
            if (!timerBtn || !timerDialog) return;
            timerBtn.querySelector('span').textContent = minutes ? minutes + ' min' : 'Sleep';
            timerBtn.classList.toggle('is-set', minutes > 0);
            timerDialog.querySelectorAll('[aria-pressed]').forEach(btn => {
                btn.setAttribute('aria-pressed', Number(btn.value) === minutes ? 'true' : 'false');
            });
            if (minutes) {
                sleepTimer = setTimeout(() => {
                    pausePlayback();
                    setSleep(0);
                }, minutes * 60000);
            }
        }

        audio.addEventListener('loadedmetadata', () => {
            if (Number.isFinite(audio.duration) && audio.duration > 0) {
                measuredDuration = audio.duration;
                updateProgressUI();
            }
        });
        audio.addEventListener('waiting', () => { if (state === 'playing') root.classList.add('is-buffering'); });
        audio.addEventListener('playing', () => root.classList.remove('is-buffering'));
        audio.addEventListener('ended', () => {
            stopRaf();
            state = 'idle';
            try { audio.currentTime = 0; } catch {}
            syncUI();
        });
        audio.addEventListener('error', () => {
            if (!audio.getAttribute('src')) return;
            stopRaf();
            state = 'idle';
            statusEl.textContent = 'Stream interrupted. Tap play to reconnect.';
            syncUI();
        });

        playBtn.addEventListener('click', togglePlay);
        speedBtn.addEventListener('click', () => {
            rateIdx = (rateIdx + 1) % RATES.length;
            saveRateIndex(rateIdx);
            audio.playbackRate = RATES[rateIdx];
            syncUI();
        });
        root.querySelectorAll('[data-seek]').forEach(btn => {
            btn.addEventListener('click', () => skipBy(Number(btn.dataset.seek) || 0));
        });
        seekInput.addEventListener('pointerdown', () => { isSeeking = true; });
        seekInput.addEventListener('input', () => {
            isSeeking = true;
            const pct = Number(seekInput.value) / 1000;
            updateProgressUI(pct);
            if (scrubTip) {
                scrubTip.hidden = false;
                scrubTip.textContent = fmtTime(pct * activeDuration());
                scrubTip.style.left = (pct * 100).toFixed(1) + '%';
            }
        });
        const finishSeek = () => {
            if (!isSeeking) return;
            isSeeking = false;
            if (scrubTip) scrubTip.hidden = true;
            seekToSeconds((Number(seekInput.value) / 1000) * activeDuration());
        };
        seekInput.addEventListener('change', finishSeek);
        seekInput.addEventListener('pointerup', finishSeek);
        seekInput.addEventListener('pointercancel', finishSeek);

        if (timerBtn && timerDialog) {
            timerBtn.onclick = () => {
                timerDialog.returnValue = 'cancel';
                timerDialog.showModal();
            };
            timerDialog.onclose = () => {
                if (timerDialog.returnValue !== 'cancel') setSleep(Number(timerDialog.returnValue));
            };
        }

        const controller = { togglePlay, pausePlayback, stopAll, skipBy };
        syncUI();
    }

    function mountStudioVideo(root) {
        const episodeId = (root.dataset.episodeId || '').trim();
        const embedUrl = (root.dataset.embedUrl || '').trim();
        const title = root.dataset.title || 'Video Podcast';
        const stage = root.querySelector('.studio-vid-stage');
        const facade = root.querySelector('[data-vid-facade]');
        const embedPlayBtn = root.querySelector('[data-vid-embed-play]');

        // Case 1: YouTube / Vimeo click-to-play broadcast poster facade
        if (embedUrl) {
            if (embedPlayBtn && facade && stage) {
                const launchEmbed = () => {
                    if (activeController) activeController.pausePlayback();
                    pingOriginalPlay(episodeId);
                    const sep = embedUrl.includes('?') ? '&' : '?';
                    const iframe = document.createElement('iframe');
                    iframe.src = `${embedUrl}${sep}autoplay=1`;
                    iframe.title = title;
                    iframe.allowFullscreen = true;
                    iframe.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen';
                    facade.remove();
                    stage.appendChild(iframe);
                };
                facade.addEventListener('click', launchEmbed, { once: true });
            } else {
                // Direct iframe without poster -> record play once on interaction or mount
                pingOriginalPlay(episodeId);
            }
            return;
        }

        // Case 2: Direct uploaded HTML5 video with custom studio cinema controls
        const video = root.querySelector('.studio-vid-el');
        if (!video) return;

        const q = sel => root.querySelector(sel);
        const curEl = q('[data-vid-cur]');
        const durEl = q('[data-vid-dur]');
        const fillEl = q('.studio-vid-fill');
        const bufEl = q('.studio-vid-buf');
        const knobEl = q('.studio-vid-knob');
        const tipEl = q('.studio-vid-tip');
        const rangeEl = q('.studio-vid-scrub input[type="range"]');
        const speedBtn = q('[data-vid-speed]');
        const muteBtn = q('[data-vid-mute]');
        const pipBtn = q('[data-vid-pip]');
        const fsBtn = q('[data-vid-fs]');
        const controlsEl = q('[data-vid-controls]');

        let rateIdx = 0;
        let isSeeking = false;
        let idleTimer = null;

        if (pipBtn && document.pictureInPictureEnabled && !video.disablePictureInPicture) {
            pipBtn.hidden = false;
        }

        function wakeControls() {
            root.classList.remove('is-idle-controls');
            clearTimeout(idleTimer);
            if (!video.paused && !video.ended) {
                idleTimer = setTimeout(() => {
                    if (!video.paused && !isSeeking) root.classList.add('is-idle-controls');
                }, 2600);
            }
        }

        function updateProgress(forcePct) {
            const dur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
            const cur = forcePct !== undefined ? (forcePct * dur) : (Number.isFinite(video.currentTime) ? video.currentTime : 0);
            const pct = dur > 0 ? Math.max(0, Math.min(1, cur / dur)) : 0;

            if (curEl) curEl.textContent = fmtTime(cur);
            if (durEl && dur > 0) durEl.textContent = fmtTime(dur);
            if (fillEl) fillEl.style.width = (pct * 100).toFixed(2) + '%';
            if (knobEl) knobEl.style.left = (pct * 100).toFixed(2) + '%';
            if (rangeEl && !isSeeking) rangeEl.value = String(Math.round(pct * 1000));

            if (bufEl && dur > 0 && video.buffered.length > 0) {
                try {
                    const end = video.buffered.end(video.buffered.length - 1);
                    bufEl.style.width = Math.min(100, (end / dur) * 100).toFixed(1) + '%';
                } catch {}
            }
        }

        function syncVideoState() {
            const playing = !video.paused && !video.ended;
            root.classList.toggle('is-playing', playing);
            root.classList.toggle('has-started', playing || video.currentTime > 0);
            root.classList.toggle('is-muted', video.muted || video.volume === 0);
            const isFs = document.fullscreenElement === root || document.webkitFullscreenElement === root;
            root.classList.toggle('is-fullscreen', isFs);
            root.querySelectorAll('[data-vid-toggle]').forEach(btn => {
                btn.setAttribute('aria-label', playing ? 'Pause video' : 'Play video');
            });
            if (muteBtn) muteBtn.setAttribute('aria-label', video.muted ? 'Unmute video' : 'Mute video');
            if (speedBtn) speedBtn.textContent = RATES[rateIdx] + '×';
            if (!playing) {
                clearTimeout(idleTimer);
                root.classList.remove('is-idle-controls');
            } else {
                wakeControls();
            }
        }

        const vidController = {
            togglePlay: () => toggleVideo(),
            pausePlayback: () => { if (!video.paused) video.pause(); },
            stopAll: () => { video.pause(); try { video.currentTime = 0; } catch {} syncVideoState(); },
            skipBy: delta => seekBy(delta),
        };

        function toggleVideo() {
            if (video.paused || video.ended) {
                if (activeController && activeController !== vidController) {
                    activeController.pausePlayback();
                }
                activeController = vidController;
                video.playbackRate = RATES[rateIdx];
                root.classList.add('is-buffering');
                video.play().then(() => {
                    root.classList.remove('is-buffering');
                    pingOriginalPlay(episodeId);
                    syncVideoState();
                }).catch(() => {
                    root.classList.remove('is-buffering');
                    syncVideoState();
                });
            } else {
                video.pause();
                syncVideoState();
            }
        }

        function seekBy(delta) {
            const dur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
            const target = Math.max(0, dur ? Math.min(dur - 0.1, video.currentTime + delta) : video.currentTime + delta);
            try { video.currentTime = target; } catch {}
            updateProgress();
            wakeControls();
        }

        root.querySelectorAll('[data-vid-toggle]').forEach(btn => {
            btn.addEventListener('click', e => {
                e.stopPropagation();
                toggleVideo();
            });
        });
        video.addEventListener('click', () => {
            toggleVideo();
        });
        root.querySelectorAll('[data-vid-seek]').forEach(btn => {
            btn.addEventListener('click', e => {
                e.stopPropagation();
                seekBy(Number(btn.dataset.vidSeek) || 0);
            });
        });
        if (muteBtn) {
            muteBtn.addEventListener('click', e => {
                e.stopPropagation();
                video.muted = !video.muted;
                syncVideoState();
                wakeControls();
            });
        }
        if (speedBtn) {
            speedBtn.addEventListener('click', e => {
                e.stopPropagation();
                rateIdx = (rateIdx + 1) % RATES.length;
                video.playbackRate = RATES[rateIdx];
                syncVideoState();
                wakeControls();
            });
        }
        if (pipBtn) {
            pipBtn.addEventListener('click', async e => {
                e.stopPropagation();
                try {
                    if (document.pictureInPictureElement) await document.exitPictureInPicture();
                    else await video.requestPictureInPicture();
                } catch {}
            });
        }
        if (fsBtn) {
            fsBtn.addEventListener('click', async e => {
                e.stopPropagation();
                try {
                    if (document.fullscreenElement || document.webkitFullscreenElement) {
                        if (document.exitFullscreen) await document.exitFullscreen();
                        else if (document.webkitExitFullscreen) document.webkitExitFullscreen();
                    } else if (root.requestFullscreen) {
                        await root.requestFullscreen();
                    } else if (root.webkitRequestFullscreen) {
                        root.webkitRequestFullscreen();
                    } else if (video.webkitEnterFullscreen) {
                        video.webkitEnterFullscreen();
                    }
                } catch {}
            });
        }

        if (rangeEl) {
            rangeEl.addEventListener('pointerdown', () => { isSeeking = true; });
            rangeEl.addEventListener('input', () => {
                isSeeking = true;
                const pct = Number(rangeEl.value) / 1000;
                updateProgress(pct);
                if (tipEl) {
                    const dur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
                    tipEl.hidden = false;
                    tipEl.textContent = fmtTime(pct * dur);
                    tipEl.style.left = (pct * 100).toFixed(1) + '%';
                }
            });
            const endScrub = () => {
                if (!isSeeking) return;
                isSeeking = false;
                if (tipEl) tipEl.hidden = true;
                const dur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
                if (dur > 0) {
                    try { video.currentTime = (Number(rangeEl.value) / 1000) * dur; } catch {}
                }
                wakeControls();
            };
            rangeEl.addEventListener('change', endScrub);
            rangeEl.addEventListener('pointerup', endScrub);
            rangeEl.addEventListener('pointercancel', endScrub);
        }

        if (controlsEl) {
            controlsEl.addEventListener('click', e => e.stopPropagation());
        }

        video.addEventListener('loadedmetadata', () => updateProgress());
        video.addEventListener('timeupdate', () => { if (!isSeeking) updateProgress(); });
        video.addEventListener('progress', () => updateProgress());
        video.addEventListener('waiting', () => root.classList.add('is-buffering'));
        video.addEventListener('playing', () => {
            root.classList.remove('is-buffering');
            syncVideoState();
        });
        video.addEventListener('pause', syncVideoState);
        video.addEventListener('ended', syncVideoState);
        video.addEventListener('volumechange', syncVideoState);
        document.addEventListener('fullscreenchange', syncVideoState);
        document.addEventListener('webkitfullscreenchange', syncVideoState);

        root.addEventListener('pointermove', wakeControls);
        root.addEventListener('touchstart', wakeControls, { passive: true });
        root.tabIndex = 0;
        root.addEventListener('keydown', e => {
            if (e.target && e.target.tagName === 'INPUT') return;
            if (e.key === ' ' || e.key === 'k') { e.preventDefault(); toggleVideo(); }
            else if (e.key === 'ArrowLeft' || e.key === 'j') { e.preventDefault(); seekBy(-15); }
            else if (e.key === 'ArrowRight' || e.key === 'l') { e.preventDefault(); seekBy(15); }
            else if (e.key === 'm') { e.preventDefault(); video.muted = !video.muted; syncVideoState(); }
            else if (e.key === 'f' && fsBtn) { e.preventDefault(); fsBtn.click(); }
        });

        syncVideoState();
    }

    function mountOrigFallback() {
        const grid = document.getElementById('orig-pods-grid');
        if (!grid) return;
        const buttons = [...grid.querySelectorAll('[data-orig-audio-btn]')];
        if (!buttons.length) return;

        const audio = new Audio();
        audio.preload = 'metadata';
        const stickyBar = createStickyBar();
        bindStickyBarOnce(stickyBar);
        let current = null;
        let state = 'idle';

        function syncCards() {
            buttons.forEach(btn => {
                const isThis = Boolean(current && current.id === btn.dataset.origId);
                const playing = isThis && state === 'playing';
                btn.setAttribute('aria-pressed', String(playing));
                const card = btn.closest('.orig-pod-card');
                if (card) {
                    card.classList.toggle('is-active', isThis);
                    card.classList.toggle('is-playing', playing);
                    if (!isThis) {
                        const f = card.querySelector('.orig-pod-progress-fill');
                        if (f) f.style.width = '0%';
                    }
                }
                const lbl = btn.querySelector('.orig-btn-label');
                const labels = getLabels();
                if (lbl) lbl.textContent = (isThis && state === 'loading') ? labels.loading : playing ? labels.pause : labels.listen;
            });
            const show = Boolean(current && state !== 'idle');
            stickyBar.hidden = !show;
            stickyBar.classList.toggle('is-playing', state === 'playing');
            if (show) {
                stickyBar.querySelector('.psg-mini-title').textContent = current.title;
                stickyBar.querySelector('.psg-mini-play').setAttribute('aria-label', state === 'playing' ? 'Pause podcast' : 'Resume podcast');
            }
        }

        function updateBar() {
            if (!current) return;
            const dur = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : current.duration;
            const cur = Number.isFinite(audio.currentTime) ? audio.currentTime : 0;
            const pct = dur > 0 ? Math.min(1, cur / dur) : 0;
            const cardFill = current.card?.querySelector('.orig-pod-progress-fill');
            if (cardFill) cardFill.style.width = (pct * 100).toFixed(1) + '%';
            const miniFill = stickyBar.querySelector('.psg-mini-progress-fill');
            const miniTime = stickyBar.querySelector('.psg-mini-time');
            if (miniFill) miniFill.style.width = (pct * 100).toFixed(2) + '%';
            if (miniTime) miniTime.textContent = `${fmtTime(cur)} / ${dur ? fmtTime(dur) : '–:––'}`;
        }

        const ctrl = {
            togglePlay: () => {
                if (state === 'playing') { audio.pause(); state = 'paused'; syncCards(); }
                else if (current) { audio.play().then(() => { state = 'playing'; syncCards(); }).catch(() => {}); }
            },
            pausePlayback: () => { audio.pause(); if (state === 'playing' || state === 'loading') { state = 'paused'; syncCards(); } },
            stopAll: () => { audio.pause(); try { audio.currentTime = 0; } catch {} current = null; state = 'idle'; syncCards(); },
            skipBy: d => { try { audio.currentTime = Math.max(0, audio.currentTime + d); } catch {} updateBar(); },
        };

        audio.addEventListener('timeupdate', updateBar);
        audio.addEventListener('ended', () => { state = 'idle'; try { audio.currentTime = 0; } catch {} syncCards(); });

        grid.addEventListener('click', e => {
            const btn = e.target.closest('[data-orig-audio-btn]');
            if (!btn) return;
            const id = btn.dataset.origId || '';
            if (current && current.id === id) {
                ctrl.togglePlay();
                return;
            }
            if (activeController && activeController !== ctrl) activeController.pausePlayback();
            activeController = ctrl;
            current = {
                id,
                url: btn.dataset.origUrl || '',
                title: btn.dataset.origTitle || 'Studio Audio',
                duration: Number(btn.dataset.origDuration) || 0,
                card: btn.closest('.orig-pod-card'),
            };
            audio.src = current.url;
            state = 'loading';
            syncCards();
            audio.play().then(() => {
                pingOriginalPlay(id);
                state = 'playing';
                syncCards();
            }).catch(() => {
                state = 'idle';
                syncCards();
            });
        });
    }

    function boot() {
        document.querySelectorAll('.voice[data-slug], .voice[data-briefing], .voice[data-roundup]').forEach(mountVoice);
        document.querySelectorAll('.voice[data-direct-audio]').forEach(el => {
            if (mountedDirectNodes.has(el)) return;
            mountedDirectNodes.add(el);
            mountDirectAudio(el);
        });
        document.querySelectorAll('[data-studio-video]').forEach(el => {
            if (mountedVideoNodes.has(el)) return;
            mountedVideoNodes.add(el);
            mountStudioVideo(el);
        });
        if (!document.querySelector('.voice[data-briefing]')) {
            mountOrigFallback();
        }
    }

    window.imoleStopAllPlayers = function () {
        try {
            if (activeController && typeof activeController.stopAll === 'function') {
                activeController.stopAll();
            }
        } catch (e) {}
    };
    window.imoleMountPlayers = boot;

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', boot);
    } else {
        boot();
    }
})();
