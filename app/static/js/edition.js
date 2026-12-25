// Seamless invisible auto-loading infinite scroll across Category, Topic, Search & Author feeds.
// Conservative by design: fires ZERO extra requests on initial load (bots/bounces cost nothing),
// then pre-fetches lightweight ?partial=1 JSON (~4 KB, CDN-cached) 750px before the reader reaches
// the bottom once scrolling starts so pagination feels completely continuous and invisible.
const _imoleInfiniteBound = new WeakSet();
const _imoleClearBound = new WeakSet();

function initSeamlessInfiniteScroll() {
    const sentinels = document.querySelectorAll('[data-infinite-sentinel]');
    if (!sentinels.length) return;

    sentinels.forEach((sentinel) => {
        if (_imoleInfiniteBound.has(sentinel)) return;
        _imoleInfiniteBound.add(sentinel);
        const targetSel = sentinel.getAttribute('data-feed-target');
        const feed = targetSel ? document.querySelector(targetSel) : null;
        if (!feed) return;

        const loader = sentinel.querySelector('.bbc-infinite-loader');
        let nextUrl = sentinel.getAttribute('data-next-url') || '';
        let loading = false;
        let retryBtn = null;
        let hasUserScrolled = (window.scrollY || 0) > 40;
        let observer = null;

        // Track every article link already visible in <main> to guarantee zero duplicate rows if breaking news publishes mid-scroll.
        const seenHrefs = new Set();
        document.querySelectorAll('main a[href*="/article/"]').forEach((a) => {
            const href = a.getAttribute('href');
            if (href) seenHrefs.add(href);
        });
        const registerHref = (node) => {
            const link = node.querySelector && node.querySelector('a[href]');
            const href = link ? link.getAttribute('href') : '';
            if (!href) return true;
            if (seenHrefs.has(href)) return false;
            seenHrefs.add(href);
            return true;
        };

        function clearRetry() {
            if (retryBtn) {
                retryBtn.remove();
                retryBtn = null;
            }
        }

        function showRetry() {
            clearRetry();
            retryBtn = document.createElement('button');
            retryBtn.type = 'button';
            retryBtn.className = 'bbc-infinite-retry';
            retryBtn.textContent = 'Load more stories';
            retryBtn.addEventListener('click', () => {
                clearRetry();
                loadNext();
            });
            sentinel.appendChild(retryBtn);
        }

        async function loadNext() {
            if (loading || !nextUrl) return;
            loading = true;
            clearRetry();

            // Keep fast CDN-cached loads 100% invisible; only show minimalist hairline shimmer if > 350ms.
            const shimmerTimer = window.setTimeout(() => {
                if (loading && loader) loader.hidden = false;
            }, 350);

            let appended = 0;
            try {
                const res = await fetch(nextUrl, {
                    headers: { Accept: 'application/json' },
                    signal: typeof AbortSignal !== 'undefined' && AbortSignal.timeout
                        ? AbortSignal.timeout(12000)
                        : undefined,
                });
                if (!res.ok) throw new Error('HTTP ' + res.status);
                const payload = await res.json();
                const html = (payload && typeof payload.html === 'string') ? payload.html.trim() : '';

                if (html) {
                    const tpl = document.createElement('template');
                    tpl.innerHTML = html;
                    const fragment = document.createDocumentFragment();
                    Array.from(tpl.content.children).forEach((el) => {
                        if (registerHref(el)) {
                            fragment.appendChild(el);
                            appended += 1;
                        }
                    });
                    if (appended > 0) {
                        feed.appendChild(fragment);
                        window.psgScanPortraitFrames?.(feed);
                    }
                }

                nextUrl = (payload && payload.has_more && payload.next_url) ? String(payload.next_url) : '';
                if (nextUrl) {
                    sentinel.setAttribute('data-next-url', nextUrl);
                } else {
                    if (observer) observer.disconnect();
                    sentinel.remove();
                }
            } catch {
                showRetry();
            } finally {
                window.clearTimeout(shimmerTimer);
                if (loader) loader.hidden = true;
                loading = false;
                if (hasUserScrolled && appended > 0 && nextUrl && sentinel.isConnected && !retryBtn) {
                    const rect = sentinel.getBoundingClientRect();
                    if (rect.top <= window.innerHeight + 750) {
                        window.requestAnimationFrame(() => loadNext());
                    }
                }
            }
        }

        function armObserver() {
            if (observer || !nextUrl || !sentinel.isConnected) return;
            if ('IntersectionObserver' in window) {
                observer = new IntersectionObserver((entries) => {
                    if (entries.some((e) => e.isIntersecting)) {
                        loadNext();
                    }
                }, { rootMargin: '750px 0px' });
                observer.observe(sentinel);
            } else {
                showRetry();
            }
        }

        if (hasUserScrolled) {
            armObserver();
        } else {
            const onFirstScroll = () => {
                if ((window.scrollY || 0) > 40) {
                    hasUserScrolled = true;
                    window.removeEventListener('scroll', onFirstScroll);
                    armObserver();
                }
            };
            window.addEventListener('scroll', onFirstScroll, { passive: true });
        }
    });
}
initSeamlessInfiniteScroll();

// Keep keyboard navigation inside the visible modal.
document.addEventListener('keydown', event => {
    if (event.key !== 'Tab') return;
    const modal = document.querySelector('.bbc-sub-modal.is-open, .bbc-drawer.is-open, .bbc-cmd-overlay.is-open');
    if (!modal) return;
    const stops = [...modal.querySelectorAll('a[href],button:enabled,input:enabled,summary')]
        .filter(el => el.getClientRects().length);
    const first = stops[0], last = stops.at(-1);
    if (!first) return;
    if (!modal.contains(document.activeElement) || document.activeElement === (event.shiftKey ? first : last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
    }
});

// An optional distraction-free view keeps the story tools and full text.
function mountReadingViewButton() {
    const story = document.getElementById('story-body');
    const actions = document.querySelector('.bbc-article-meta-actions');
    if (!story || !actions) return;
    let focus = actions.querySelector('.reading-view');
    if (!focus) {
        focus = document.createElement('button');
        focus.type = 'button';
        focus.className = 'reading-view';
        focus.title = 'Reading view';
        focus.setAttribute('aria-label', focus.title);
        focus.innerHTML = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14"/></svg>';
        actions.append(focus);
    }
    focus.ariaPressed = String(document.body.classList.contains('reading'));
    focus.onclick = () => {
        focus.ariaPressed = String(document.body.classList.toggle('reading'));
    };
}
mountReadingViewButton();

// Broadcast Ambient-Blur Portrait Framing for 9:16, 3:4, 4:5, and 1:1 editorial photos inside 16:9 frames.
(function initPortraitFrames() {
    const FRAME_SELECTOR = [
        '.bbc-article-media-frame',
        '.ed-lead-media',
        '.ed-bbc-side-media',
        '.ed-card-media',
        '.ed-only-media',
        '.ed-spot-lead-media',
        '.ed-spot-row-media',
        '.ed-split-lead-media',
        '.ed-compact-media',
        '.ed-wire-thumb',
        '.ed-ranked-thumb',
        '.ed-mini-thumb',
        '.ed-matrix-mini-thumb',
        '.bbc-cat-hero-img-wrap',
        '.bbc-cat-side-thumb',
        '.bbc-cat-card-thumb',
        '.bbc-feed-thumb',
        '.bbc-sr-thumb',
        '.bbc-related-card-media',
        '.bbc-inline-rel-media',
        '.bbc-inline-related-thumb',
        '.bbc-auth-dispatch-media',
        '.bbc-liverpool-thumb',
    ].join(',');

    function evaluateImg(img) {
        if (!img || img.tagName !== 'IMG') return;
        const frame = img.parentElement && img.parentElement.matches(FRAME_SELECTOR)
            ? img.parentElement
            : img.closest(FRAME_SELECTOR);
        if (!frame) return;
        const w = img.naturalWidth;
        const h = img.naturalHeight;
        if (!w || !h) return;
        const ratio = w / h;
        if (ratio < 1.15) {
            const src = img.currentSrc || img.src || '';
            if (src) {
                frame.style.setProperty('--psg-blur-bg', `url(${JSON.stringify(src)})`);
                frame.classList.add('is-portrait-frame');
            }
        } else {
            frame.classList.remove('is-portrait-frame');
            frame.style.removeProperty('--psg-blur-bg');
        }
    }

    function scanRoot(root) {
        (root || document).querySelectorAll(FRAME_SELECTOR).forEach(frame => {
            const img = frame.querySelector('img');
            if (img && img.complete && img.naturalWidth > 0) evaluateImg(img);
        });
    }

    // Catch every lazy-loaded or dynamically injected image as soon as it finishes decoding.
    document.addEventListener('load', event => {
        if (event.target && event.target.tagName === 'IMG') evaluateImg(event.target);
    }, true);

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => scanRoot(document));
    } else {
        scanRoot(document);
    }
    window.addEventListener('load', () => scanRoot(document), { once: true });

    window.psgScanPortraitFrames = scanRoot;
})();

// Exact BBC Search Clear (x) Button Toggle
function initBbcSearchClear() {
    const input = document.getElementById('bbc-sr-input');
    const clearBtn = document.getElementById('bbc-sr-clear');
    if (!input || !clearBtn || _imoleClearBound.has(clearBtn)) return;
    _imoleClearBound.add(clearBtn);

    function sync() {
        clearBtn.hidden = input.value.trim().length === 0;
    }

    input.addEventListener('input', sync);
    clearBtn.addEventListener('click', () => {
        input.value = '';
        sync();
        input.focus();
    });
    sync();
}
initBbcSearchClear();

window.imoleInitEdition = function () {
    initSeamlessInfiniteScroll();
    mountReadingViewButton();
    initBbcSearchClear();
    window.psgScanPortraitFrames?.(document);
};


