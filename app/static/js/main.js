/**
 * Imole Media House — Navigation, search and reader preferences
 * Handles: sticky header, BBC slide-out drawer, GPU reading progress,
 * editorial scroll reveal & stagger choreography, Command Search (Ctrl+K / /),
 * Dark and light mode,
 * Back-to-Top button, and flash toasts.
 */

document.addEventListener('DOMContentLoaded', function () {
    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    function renderEditionDate() {
        const date = document.querySelector('[data-edition-date]');
        if (!date) return;
        const now = new Date();
        date.dateTime = now.toISOString();
        if (document.documentElement.lang === 'yo') {
            const parts = new Intl.DateTimeFormat('en-US', {
                timeZone: 'Africa/Lagos', weekday: 'short', day: 'numeric', month: 'numeric', year: 'numeric'
            }).formatToParts(now);
            const map = {};
            parts.forEach(p => { map[p.type] = p.value; });
            const yoDays = { Sun: 'Àìkú', Mon: 'Ajé', Tue: 'Ìṣẹ́gun', Wed: 'Ọjọ́rú', Thu: 'Ọjọ́bọ̀', Fri: 'Ẹtì', Sat: 'Àbámẹ́ta' };
            const yoMonths = {
                1: 'Ṣẹ́rẹ́', 2: 'Èrèlé', 3: 'Ẹrẹ̀nà', 4: 'Ìgbé', 5: 'Ẹ̀bibi', 6: 'Òkúdu',
                7: 'Agẹmọ', 8: 'Ògún', 9: 'Ọwẹ́wẹ̀', 10: 'Ọ̀wàrà', 11: 'Bélú', 12: 'Ọ̀pẹ'
            };
            const wd = yoDays[map.weekday] || map.weekday || '';
            const mo = yoMonths[Number(map.month)] || '';
            date.textContent = `${wd}, ${map.day || ''} ${mo} ${map.year || ''}`.trim();
        } else {
            date.textContent = new Intl.DateTimeFormat('en-NG',
                { timeZone: 'Africa/Lagos', weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }).format(now);
        }
    }
    renderEditionDate();

    function initSectionStrip() {
        const strip = document.querySelector('.imole-sections');
        const selected = strip?.querySelector('[aria-current]');
        if (selected && strip) {
            const center = () => { strip.scrollLeft = selected.offsetLeft - (strip.clientWidth - selected.offsetWidth) / 2; };
            document.fonts?.ready?.then(center);
            if (!strip.dataset.resizeBound) {
                strip.dataset.resizeBound = '1';
                window.addEventListener('resize', center);
            }
        }
    }
    initSectionStrip();

    function initNavMore() {
        const more = document.querySelector('.psg-nav-more');
        if (!more || more.dataset.moreBound === '1') return;
        more.dataset.moreBound = '1';
        const button = more.querySelector('button');
        const panel = more.querySelector('.psg-dropdown');
        if (!button || !panel) return;
        function open(value) {
            button.setAttribute('aria-expanded', String(value));
            panel.hidden = !value;
        }
        open(false);
        button.addEventListener('click', () => open(panel.hidden));
        more.addEventListener('keydown', e => {
            if (e.key === 'Escape') { open(false); button.focus(); }
        });
        document.addEventListener('click', e => { if (!more.contains(e.target)) open(false); });
        more.addEventListener('focusout', e => { if (!more.contains(e.relatedTarget)) open(false); });
    }
    initNavMore();

    /* ---------- 1. Sticky Header Elevation + Floating Back-to-Top ---------- */
    const siteHeader = document.getElementById('psg-header');
    const scrollTopBtn = document.getElementById('psg-scroll-top');
    if (siteHeader || scrollTopBtn) {
        let ticking = false;
        const updateScrollUI = () => {
            const y = window.scrollY || 0;
            if (siteHeader) siteHeader.classList.toggle('is-scrolled', y > 12);
            if (scrollTopBtn) scrollTopBtn.classList.toggle('is-visible', y > 360);
            ticking = false;
        };
        window.addEventListener('scroll', () => {
            if (!ticking) {
                window.requestAnimationFrame(updateScrollUI);
                ticking = true;
            }
        }, { passive: true });
        updateScrollUI();
    }

    if (scrollTopBtn) {
        scrollTopBtn.addEventListener('click', () => {
            window.scrollTo({ top: 0, behavior: prefersReducedMotion ? 'auto' : 'smooth' });
        });
    }

    /* ---------- 2. Monochrome Dark / Light Theme Toggle ---------- */
    const themeToggle = document.getElementById('psg-theme-toggle');
    const themeMeta = document.getElementById('psg-theme-color');
    function applyTheme(mode) {
        const isDark = mode === 'dark';
        if (isDark) {
            document.documentElement.setAttribute('data-theme', 'dark');
            if (themeMeta) themeMeta.setAttribute('content', '#0D0D0D');
        } else {
            document.documentElement.removeAttribute('data-theme');
            if (themeMeta) themeMeta.setAttribute('content', '#ffffff');
        }
        if (themeToggle) {
            themeToggle.setAttribute('aria-pressed', isDark ? 'true' : 'false');
            themeToggle.title = isDark ? 'Switch to light mode' : 'Switch to dark mode';
            themeToggle.setAttribute('aria-label', isDark ? 'Switch to light mode' : 'Switch to dark mode');
        }
    }
    if (themeToggle) {
        const currentDark = document.documentElement.getAttribute('data-theme') === 'dark';
        applyTheme(currentDark ? 'dark' : 'light');
        themeToggle.addEventListener('click', () => {
            const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
            try { localStorage.setItem('psg_theme', next); } catch (e) {}
            applyTheme(next);
        });
    }

    /* ---------- 3. Accessible BBC Left Slide-Out Accordion Drawer ---------- */
    const mobileMenuBtn = document.getElementById('mobile-menu-btn');
    const mobileDrawer = document.getElementById('psg-mobile-drawer');
    const mobileCloseBtn = document.getElementById('mobile-drawer-close');
    const mobileBackdrop = document.getElementById('mobile-drawer-backdrop');

    function setDrawerOpen(open) {
        if (!mobileDrawer) return;
        mobileDrawer.classList.toggle('is-open', open);
        mobileDrawer.inert = !open;
        if (open) {
            const bodyEl = mobileDrawer.querySelector('.bbc-drawer-body');
            if (bodyEl) bodyEl.scrollTop = 0;
            mobileCloseBtn?.focus({ preventScroll: true });
        } else {
            mobileMenuBtn?.focus({ preventScroll: true });
        }
        mobileDrawer.setAttribute('aria-hidden', open ? 'false' : 'true');
        if (mobileMenuBtn) {
            mobileMenuBtn.classList.toggle('is-open', open);
            mobileMenuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
            mobileMenuBtn.setAttribute('aria-label', open ? 'Close menu' : 'Open menu and search');
        }
        document.body.style.overflow = open ? 'hidden' : '';
    }

    if (mobileMenuBtn && mobileDrawer) {
        mobileMenuBtn.addEventListener('click', () => {
            setDrawerOpen(!mobileDrawer.classList.contains('is-open'));
        });
    }
    if (mobileCloseBtn) mobileCloseBtn.addEventListener('click', () => setDrawerOpen(false));
    if (mobileBackdrop) mobileBackdrop.addEventListener('click', () => setDrawerOpen(false));

    // BBC-style accordion sub-sections inside drawer (delegated so zero-reload language swaps stay live)
    if (mobileDrawer) {
        mobileDrawer.inert = true;
        mobileDrawer.addEventListener('click', (e) => {
            const btn = e.target.closest('.bbc-drawer-acc-toggle');
            if (!btn || !mobileDrawer.contains(btn)) return;
            const wrap = btn.closest('.bbc-drawer-acc');
            const sub = wrap ? wrap.querySelector('.bbc-drawer-sublist') : null;
            if (!wrap || !sub) return;
            const willExpand = !wrap.classList.contains('is-expanded');
            wrap.classList.toggle('is-expanded', willExpand);
            sub.hidden = !willExpand;
            btn.setAttribute('aria-expanded', willExpand ? 'true' : 'false');
        });
    }

    /* ---------- 4. Instant BBC Command Search Overlay (/ or Ctrl+K) ---------- */
    const cmdOverlay = document.getElementById('psg-cmd-search');
    const cmdInput = document.getElementById('psg-cmd-input');
    const cmdResults = document.getElementById('psg-cmd-results');
    let initialCmdHtml = cmdResults ? cmdResults.innerHTML : '';
    let cmdTimer = null;
    let cmdAbort = null;

    let restoreFocus;
    function openCmdSearch() {
        if (!cmdOverlay || document.querySelector('dialog[open], .bbc-sub-modal.is-open')) return;
        restoreFocus = mobileDrawer?.classList.contains('is-open') ? mobileMenuBtn : document.activeElement;
        cmdOverlay.inert = false;
        if (mobileDrawer?.classList.contains('is-open')) setDrawerOpen(false);
        cmdOverlay.classList.add('is-open');
        cmdOverlay.setAttribute('aria-hidden', 'false');
        document.body.style.overflow = 'hidden';
        if (cmdInput) {
            setTimeout(() => { cmdInput.focus(); cmdInput.select(); }, 40);
        }
    }

    function closeCmdSearch() {
        if (!cmdOverlay || !cmdOverlay.classList.contains('is-open')) return;
        cmdOverlay.inert = true;
        restoreFocus?.focus();
        cmdOverlay.classList.remove('is-open');
        cmdOverlay.setAttribute('aria-hidden', 'true');
        document.body.style.overflow = '';
    }

    document.querySelectorAll('[data-cmd-open]').forEach((btn) => {
        btn.addEventListener('click', openCmdSearch);
    });
    document.querySelectorAll('[data-cmd-close]').forEach((btn) => {
        btn.addEventListener('click', closeCmdSearch);
    });

    document.addEventListener('keydown', (e) => {
        const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
        const isTyping = tag === 'input' || tag === 'textarea' || tag === 'select' || (e.target && e.target.isContentEditable);

        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
            e.preventDefault();
            if (cmdOverlay && cmdOverlay.classList.contains('is-open')) closeCmdSearch();
            else openCmdSearch();
            return;
        }
        if (e.key === '/' && !isTyping && !e.ctrlKey && !e.metaKey && !e.altKey) {
            if (cmdOverlay) {
                e.preventDefault();
                openCmdSearch();
            }
            return;
        }
        if (e.key === 'Escape') {
            if (cmdOverlay && cmdOverlay.classList.contains('is-open')) closeCmdSearch();
            if (mobileDrawer && mobileDrawer.classList.contains('is-open')) setDrawerOpen(false);
        }
    });

    function esc(str) {
        const d = document.createElement('div');
        d.textContent = String(str || '');
        return d.innerHTML.replaceAll('"', '&quot;').replaceAll("'", '&#39;');
    }

    if (cmdInput && cmdResults) {
        cmdInput.addEventListener('input', () => {
            const q = cmdInput.value.trim();
            if (cmdTimer) clearTimeout(cmdTimer);
            if (q.length < 2) {
                cmdResults.innerHTML = initialCmdHtml;
                return;
            }
            cmdTimer = setTimeout(() => {
                if (cmdAbort) cmdAbort.abort();
                cmdAbort = typeof AbortController !== 'undefined' ? new AbortController() : null;
                cmdResults.innerHTML = '<div class="bbc-cmd-hint">Searching headlines...</div>';
                fetch('/api/search/suggest?q=' + encodeURIComponent(q), cmdAbort ? { signal: cmdAbort.signal } : {})
                    .then((r) => r.json())
                    .then((data) => {
                        const items = Array.isArray(data.results) ? data.results : [];
                        const total = Number(data.total || items.length || 0);
                        if (!items.length) {
                            cmdResults.innerHTML = `<div class="bbc-cmd-hint">Sorry, no instant matches for &ldquo;<strong>${esc(q)}</strong>&rdquo;. Press Enter to search the full archive.</div>`;
                            return;
                        }
                        const listHtml = items.map((item) => {
                            const href = item.url || (item.slug ? '/article/' + encodeURIComponent(item.slug) : '#');
                            const dateStr = item.published || item.time_ago || '';
                            const brk = item.is_breaking ? '<span class="bbc-breaking-badge bbc-breaking-badge--xs" style="margin-right:6px;">Breaking</span>' : '';
                            return `
                            <a href="${esc(href)}" class="bbc-cmd-item">
                                ${item.image ? `<img src="${esc(item.image)}" alt="" class="bbc-cmd-thumb" loading="lazy">` : '<span class="bbc-cmd-thumb bbc-cmd-thumb--empty"></span>'}
                                <div class="bbc-cmd-item-body">
                                    <span class="bbc-cmd-item-title">${brk}${esc(item.title)}</span>
                                    <span class="bbc-cmd-item-meta">${esc(item.category)}${dateStr ? ' &middot; ' + esc(dateStr) : ''}</span>
                                </div>
                                <span class="bbc-cmd-arrow" aria-hidden="true">&rsaquo;</span>
                            </a>
                        `;
                        }).join('');
                        const countLabel = total > items.length ? ` all ${total}` : ' all';
                        cmdResults.innerHTML = `
                            <div class="bbc-cmd-list">${listHtml}</div>
                            <a href="/search?q=${encodeURIComponent(q)}" class="bbc-cmd-all">View${countLabel} results for &ldquo;${esc(q)}&rdquo; &rsaquo;</a>
                        `;
                    })
                    .catch((err) => {
                        if (err && err.name === 'AbortError') return;
                        cmdResults.innerHTML = '<div class="bbc-cmd-hint">Press Enter to search the archive.</div>';
                    });
            }, 180);
        });
    }

    /* ---------- 7. GPU-Composited Reading Progress Bar (live DOM lookup across zero-reload swaps) ---------- */
    let progressBar = null;
    let rTick = false;
    function updateReadingProgress() {
        const body = document.getElementById('story-body') || document.querySelector('.prose');
        if (!body) {
            if (progressBar) progressBar.style.transform = 'scaleX(0)';
            rTick = false;
            return;
        }
        if (!progressBar) {
            progressBar = document.createElement('div');
            progressBar.id = 'reading-progress';
            progressBar.setAttribute('aria-hidden', 'true');
            document.body.appendChild(progressBar);
        }
        const rect = body.getBoundingClientRect();
        const total = body.offsetHeight - window.innerHeight * 0.65;
        const scrolled = -rect.top + window.innerHeight * 0.25;
        const ratio = total > 0 ? Math.max(0, Math.min(1, scrolled / total)) : 0;
        progressBar.style.transform = `scaleX(${ratio})`;
        rTick = false;
    }
    if (document.getElementById('story-body') || document.querySelector('.prose')) {
        window.addEventListener('scroll', () => {
            if (!rTick) {
                window.requestAnimationFrame(updateReadingProgress);
                rTick = true;
            }
        }, { passive: true });
        updateReadingProgress();
    }

    /* ---------- 8. Editorial Scroll Reveal & Stagger Choreography ---------- */
    function initScrollReveals() {
        const revealEls = document.querySelectorAll('[data-reveal], [data-stagger]');
        if (!revealEls.length) return;
        if (prefersReducedMotion || !('IntersectionObserver' in window)) {
            revealEls.forEach((el) => el.classList.add('is-visible'));
            return;
        }
        const io = new IntersectionObserver((entries, observer) => {
            entries.forEach((entry) => {
                if (entry.isIntersecting) {
                    entry.target.classList.add('is-visible');
                    observer.unobserve(entry.target);
                }
            });
        }, { threshold: 0.02, rootMargin: '0px 0px 40px 0px' });

        revealEls.forEach((el) => {
            if (!el.classList.contains('is-visible')) io.observe(el);
        });
    }
    initScrollReveals();

    /* ---------- 9. Smooth Anchor Scroll (delegated across swaps) ---------- */
    document.addEventListener('click', (e) => {
        const anchor = e.target.closest('a[href^="#"]');
        if (!anchor) return;
        const href = anchor.getAttribute('href');
        if (!href || href === '#') return;
        const target = document.querySelector(href);
        if (target) {
            e.preventDefault();
            target.scrollIntoView({ behavior: prefersReducedMotion ? 'auto' : 'smooth', block: 'start' });
        }
    });

    /* ---------- 10. Auto-dismiss Flash Messages ---------- */
    const flashMessages = document.querySelectorAll('.flash-message');
    if (flashMessages.length > 0) {
        setTimeout(() => {
            flashMessages.forEach((el) => {
                el.style.opacity = '0';
                el.style.transform = 'translateX(24px)';
                setTimeout(() => el.remove(), 280);
            });
        }, 5000);
    }

    /* ---------- 11. Monochrome Toast & Native Share Helper ---------- */
    window.psgToast = function (message) {
        const toast = document.createElement('div');
        toast.textContent = message;
        document.querySelector('.reader-notice')?.remove();
        toast.className = 'reader-notice';
        toast.setAttribute('role', 'status');
        document.body.appendChild(toast);
        setTimeout(() => toast.remove(), 4200);
    };

    const shareButton = document.querySelector('[data-share]');
    if (shareButton && navigator.share) {
        shareButton.addEventListener('click', () => {
            navigator.share({ title: document.title, url: window.location.href }).catch(() => {});
        });
    }

    /* ---------- 13. Logged-In Header & Article Action Hydration on Edge-Cached Pages ---------- */
    function isLoggedInSession() {
        return Boolean(
            window.psgIsAuthenticated
            || document.cookie.split(';').some((c) => c.trim() === 'imole_logged_in=1')
        );
    }
    const hasLoggedInFlag = isLoggedInSession();
    const authDesktop = document.querySelector('.bbc-auth-desktop');
    const needsHeaderHydration = Boolean(authDesktop && authDesktop.querySelector('a[href*="/auth/login"]'));
    const needsArticleHydration = Boolean(window.psgArticleId && !window.psgIsAuthenticated);
    if (hasLoggedInFlag && (needsHeaderHydration || needsArticleHydration)) {
        const navUrl = window.psgArticleId
            ? `/api/auth/nav-state?article_id=${encodeURIComponent(window.psgArticleId)}`
            : '/api/auth/nav-state';
        fetch(navUrl, { credentials: 'same-origin' })
            .then((r) => (r.ok ? r.json() : null))
            .then((data) => {
                if (!data) return;
                if (!data.authenticated) {
                    document.cookie = 'imole_logged_in=; Max-Age=0; path=/; SameSite=Lax';
                    return;
                }
                window.psgIsAuthenticated = true;
                if (data.csrf_token) window.psgArticleCsrf = data.csrf_token;
                if (authDesktop && needsHeaderHydration) {
                    const safeAvatar = data.avatar && /^https?:\/\//i.test(data.avatar)
                        ? `<img src="${esc(data.avatar)}" alt="${esc(data.name)}">`
                        : esc(data.initial || 'U');
                    authDesktop.innerHTML = [
                        data.is_staff && data.dashboard_url
                            ? `<a href="${esc(data.dashboard_url)}" class="bbc-btn-solid">Newsroom</a>`
                            : '',
                        `<a href="${esc(data.account_url || '/account')}" class="bbc-btn-text bbc-header-user-link"><span class="bbc-header-avatar" aria-hidden="true">${safeAvatar}</span><span>${esc(data.name || 'Account')}</span></a>`,
                        `<a href="${esc(data.logout_url || '/auth/logout')}" class="bbc-btn-text bbc-btn-text--muted">Sign Out</a>`,
                    ].join('');
                }
                const mobileBtn = document.querySelector('.bbc-mobile-profile-btn');
                if (mobileBtn && needsHeaderHydration) {
                    mobileBtn.href = (data.is_staff && data.dashboard_url) ? data.dashboard_url : (data.account_url || '/account');
                    mobileBtn.setAttribute('aria-label', `My Account (${data.name || 'Reader'})`);
                    const safeMobAvatar = data.avatar && /^https?:\/\//i.test(data.avatar)
                        ? `<img src="${esc(data.avatar)}" alt="${esc(data.name)}">`
                        : esc(data.initial || 'U');
                    mobileBtn.innerHTML = `<span class="bbc-mobile-avatar">${safeMobAvatar}</span>`;
                }
                if (data.article) {
                    document.querySelectorAll('[data-like]').forEach((btn) => {
                        const cnt = btn.querySelector('[data-like-count]');
                        if (cnt) cnt.textContent = String(data.article.like_count ?? 0);
                        btn.classList.toggle('is-active', !!data.article.liked);
                        btn.setAttribute('aria-pressed', String(!!data.article.liked));
                        const svg = btn.querySelector('svg');
                        if (svg) svg.setAttribute('fill', data.article.liked ? 'currentColor' : 'none');
                    });
                    const bmBtn = document.getElementById('bookmark-btn');
                    if (bmBtn) {
                        bmBtn.classList.toggle('is-active', !!data.article.bookmarked);
                        const svg = bmBtn.querySelector('svg');
                        const sp = bmBtn.querySelector('span');
                        if (svg) svg.setAttribute('fill', data.article.bookmarked ? 'currentColor' : 'none');
                        if (sp) sp.textContent = data.article.bookmarked ? 'Saved' : 'Save';
                    }
                }
            })
            .catch(() => {});
    }

    /* ---------- 14. Zero-Reload Instant Language Switcher & Cross-Page Persistence ---------- */
    const langHtmlCache = new Map();
    let langSwitchCtrl = null;
    let langSwitchSeq = 0;

    function normLangMode(raw) {
        const v = String(raw || '').trim().toLowerCase();
        if (v === 'en' || v === 'english') return 'english';
        if (v === 'yo' || v === 'yoruba') return 'yoruba';
        if (v === 'normal') return 'normal';
        return '';
    }

    function readCookieVal(name) {
        const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        const m = document.cookie.match(new RegExp('(?:^|;\\s*)' + escaped + '=([^;]*)'));
        return m ? decodeURIComponent(m[1]) : '';
    }

    function getDefaultLangMode() {
        return normLangMode(document.documentElement.dataset.defaultLang) || 'normal';
    }

    function getRenderedLangMode() {
        const ds = normLangMode(document.documentElement.dataset.langMode);
        if (ds) return ds;
        const active = document.querySelector('.imole-lang-switch--drawer a.is-active, .imole-lang-switch--desktop a.is-active');
        if (active && active.dataset.langSwitch) return normLangMode(active.dataset.langSwitch) || 'normal';
        return document.documentElement.lang === 'yo' ? 'yoruba' : 'normal';
    }

    function getSavedCookieLang() {
        const cLang = normLangMode(readCookieVal('imole_lang'));
        if (!cLang) return '';
        const curVer = (document.documentElement.dataset.langVer || '1').trim();
        const cVer = readCookieVal('imole_lang_v').trim();
        if ((curVer === '1' && !cVer) || (cVer && cVer === curVer)) {
            return cLang;
        }
        return '';
    }

    function getCurrentLangMode() {
        const urlLang = normLangMode(new URLSearchParams(window.location.search).get('lang'));
        if (urlLang) return urlLang;
        return getRenderedLangMode();
    }

    function getStickyLangMode() {
        if (!document.querySelector('.imole-lang-switch')) return '';
        const urlLang = normLangMode(new URLSearchParams(window.location.search).get('lang'));
        if (urlLang) return urlLang;
        const saved = getSavedCookieLang();
        if (saved && saved !== getDefaultLangMode()) return saved;
        return '';
    }

    function buildLangUrl(mode, extraParams) {
        const u = new URL(window.location.href);
        u.searchParams.delete('_nc');
        u.searchParams.set('lang', mode);
        if (extraParams) {
            Object.entries(extraParams).forEach(([k, v]) => u.searchParams.set(k, v));
        }
        return u.pathname + (u.search ? u.search : '') + (u.hash ? u.hash : '');
    }

    function cacheKeyFor(mode) {
        const u = new URL(window.location.href);
        u.searchParams.delete('lang');
        u.searchParams.delete('_nc');
        u.searchParams.sort();
        return `${isLoggedInSession() ? 'auth' : 'anon'}|${u.pathname}?${u.searchParams.toString()}|${mode}`;
    }

    function setLangCookie(mode) {
        const secure = window.location.protocol === 'https:' ? '; Secure' : '';
        const ver = (document.documentElement.dataset.langVer || '1').trim();
        document.cookie = `imole_lang=${encodeURIComponent(mode)}; path=/; max-age=2592000; SameSite=Lax${secure}`;
        document.cookie = `imole_lang_v=${encodeURIComponent(ver)}; path=/; max-age=2592000; SameSite=Lax${secure}`;
    }

    function isPublicNavPath(pathname) {
        const p = String(pathname || '/');
        if (p === '/') return true;
        if (/^\/(?:admin|auth|account|api|static|uploads|set-language|feed|sitemap|og|live|robots\.txt|ads\.txt|llms|ai\.txt|opensearch)/i.test(p)) {
            return false;
        }
        return /^\/(?:article|category|topic|author|audio|podcast|search|about-us|contact|privacy-policy|terms-of-service|editorial-policy|corrections|advertise|subscribe)(?:\/|$)/i.test(p);
    }

    function applyLangToAnchor(a, mode, forceStamp) {
        if (!a || a.hasAttribute('data-lang-switch') || a.hasAttribute('download')) return;
        const rawHref = a.getAttribute('href');
        if (!rawHref || rawHref.startsWith('#') || rawHref.startsWith('mailto:') || rawHref.startsWith('tel:') || rawHref.startsWith('javascript:')) return;
        try {
            const u = new URL(rawHref, window.location.origin);
            if (u.origin !== window.location.origin || !isPublicNavPath(u.pathname)) return;
            if (forceStamp && mode) {
                if (u.searchParams.get('lang') !== mode) {
                    u.searchParams.set('lang', mode);
                    a.setAttribute('href', u.pathname + u.search + u.hash);
                }
            } else if (!forceStamp && u.searchParams.has('lang')) {
                u.searchParams.delete('lang');
                a.setAttribute('href', u.pathname + u.search + u.hash);
            }
        } catch (err) {}
    }

    function syncInternalLinksLang(mode) {
        const clean = normLangMode(mode);
        const defLang = getDefaultLangMode();
        const urlHasLang = Boolean(normLangMode(new URLSearchParams(window.location.search).get('lang')));
        const shouldStamp = Boolean(clean && (clean !== defLang || urlHasLang));
        document.querySelectorAll('a[href]').forEach((a) => applyLangToAnchor(a, clean, shouldStamp));
        document.querySelectorAll('form[action*="/search"]').forEach((form) => {
            let inp = form.querySelector('input[type="hidden"][name="lang"]');
            if (shouldStamp) {
                if (!inp) {
                    inp = document.createElement('input');
                    inp.type = 'hidden';
                    inp.name = 'lang';
                    form.appendChild(inp);
                }
                inp.value = clean;
            } else if (inp) {
                inp.remove();
            }
        });
    }

    function replaceNodeBySelector(targetRoot, nextDoc, selector) {
        const cur = targetRoot.querySelector(selector);
        const nxt = nextDoc.querySelector(selector);
        if (cur && nxt) {
            cur.replaceWith(document.importNode(nxt, true));
            return true;
        }
        if (cur && !nxt) {
            cur.remove();
            return true;
        }
        return false;
    }

    function syncInfiniteScrollLang(mode) {
        document.querySelectorAll('[data-infinite-sentinel][data-next-url]').forEach((el) => {
            const raw = el.getAttribute('data-next-url');
            if (!raw) return;
            try {
                const u = new URL(raw, window.location.origin);
                u.searchParams.set('lang', mode);
                el.setAttribute('data-next-url', u.pathname + u.search);
            } catch (err) {}
        });
    }

    function applySwappedDocument(nextDoc, mode, targetUrl) {
        window.imoleStopAllPlayers?.();

        if (nextDoc.documentElement && nextDoc.documentElement.lang) {
            document.documentElement.lang = nextDoc.documentElement.lang;
        } else {
            document.documentElement.lang = mode === 'yoruba' ? 'yo' : 'en';
        }
        document.documentElement.dataset.langMode =
            (nextDoc.documentElement && nextDoc.documentElement.dataset.langMode) || mode;
        if (nextDoc.documentElement && nextDoc.documentElement.dataset.defaultLang) {
            document.documentElement.dataset.defaultLang = nextDoc.documentElement.dataset.defaultLang;
        }
        if (nextDoc.documentElement && nextDoc.documentElement.dataset.langVer) {
            document.documentElement.dataset.langVer = nextDoc.documentElement.dataset.langVer;
        }
        if (nextDoc.title) {
            document.title = nextDoc.title;
        }

        const loggedInNow = isLoggedInSession();

        // Swap translatable header segments WITHOUT replacing root #psg-header or menu/theme buttons
        const hdr = document.getElementById('psg-header');
        if (hdr) {
            replaceNodeBySelector(hdr, nextDoc, '.imole-lang-switch--desktop');
            replaceNodeBySelector(hdr, nextDoc, '.imole-sections');
            replaceNodeBySelector(hdr, nextDoc, '.bbc-nav-bar');

            const curBrand = hdr.querySelector('.psg-brand-link');
            const nxtBrand = nextDoc.querySelector('#psg-header .psg-brand-link');
            if (curBrand && nxtBrand && nxtBrand.getAttribute('aria-label')) {
                curBrand.setAttribute('aria-label', nxtBrand.getAttribute('aria-label'));
            }

            const curAuth = hdr.querySelector('.bbc-auth-desktop');
            const nxtAuth = nextDoc.querySelector('#psg-header .bbc-auth-desktop');
            const nxtLooksAnon = Boolean(nxtAuth && nxtAuth.querySelector('a[href*="/auth/login"]'));
            if (curAuth && nxtAuth && !(loggedInNow && nxtLooksAnon)) {
                curAuth.replaceWith(document.importNode(nxtAuth, true));
            }

            const curMobProf = hdr.querySelector('.bbc-mobile-profile-btn');
            const nxtMobProf = nextDoc.querySelector('#psg-header .bbc-mobile-profile-btn');
            if (curMobProf && nxtMobProf) {
                const nxtMobAnon = !nxtMobProf.querySelector('.bbc-mobile-avatar');
                if (!(loggedInNow && nxtMobAnon)) {
                    if (nxtMobProf.getAttribute('aria-label')) {
                        curMobProf.setAttribute('aria-label', nxtMobProf.getAttribute('aria-label'));
                    }
                    if (nxtMobProf.getAttribute('href')) {
                        curMobProf.setAttribute('href', nxtMobProf.getAttribute('href'));
                    }
                }
            }

            const curAlert = hdr.querySelector('.bbc-global-alert');
            const nxtAlert = nextDoc.querySelector('#psg-header .bbc-global-alert');
            if (curAlert && nxtAlert) curAlert.replaceWith(document.importNode(nxtAlert, true));
            else if (curAlert && !nxtAlert) curAlert.remove();
            else if (!curAlert && nxtAlert) hdr.appendChild(document.importNode(nxtAlert, true));

            const curFlash = hdr.querySelector('.newsflash');
            const nxtFlash = nextDoc.querySelector('#psg-header .newsflash');
            if (curFlash && nxtFlash) curFlash.replaceWith(document.importNode(nxtFlash, true));
            else if (curFlash && !nxtFlash) curFlash.remove();
            else if (!curFlash && nxtFlash) hdr.appendChild(document.importNode(nxtFlash, true));
        }

        // Swap slide-out menu drawer body cleanly so next open matches active language
        const curDrawerBody = document.querySelector('#psg-mobile-drawer .bbc-drawer-body');
        const nxtDrawerBody = nextDoc.querySelector('#psg-mobile-drawer .bbc-drawer-body');
        if (curDrawerBody && nxtDrawerBody) {
            curDrawerBody.innerHTML = nxtDrawerBody.innerHTML;
            curDrawerBody.scrollTop = 0;
        }

        // Keep Command Search labels & quick desks synced to active language
        const nxtCmdInput = nextDoc.getElementById('psg-cmd-input');
        if (cmdInput && nxtCmdInput) {
            if (nxtCmdInput.placeholder) cmdInput.placeholder = nxtCmdInput.placeholder;
            if (nxtCmdInput.getAttribute('aria-label')) cmdInput.setAttribute('aria-label', nxtCmdInput.getAttribute('aria-label'));
        }
        const nxtCmdResults = nextDoc.getElementById('psg-cmd-results');
        if (cmdResults && nxtCmdResults) {
            initialCmdHtml = nxtCmdResults.innerHTML;
            if (!cmdInput || cmdInput.value.trim().length < 2) {
                cmdResults.innerHTML = initialCmdHtml;
            }
        }

        // Swap main page content
        const curMain = document.getElementById('content');
        const nxtMain = nextDoc.getElementById('content');
        if (curMain && nxtMain) {
            curMain.innerHTML = nxtMain.innerHTML;
        }

        // Swap footer
        const curFooter = document.querySelector('.bbc-footer');
        const nxtFooter = nextDoc.querySelector('.bbc-footer');
        if (curFooter && nxtFooter) {
            curFooter.innerHTML = nxtFooter.innerHTML;
        }

        try {
            window.history.replaceState({ imoleLang: mode }, '', targetUrl);
        } catch (e) {}

        syncInfiniteScrollLang(mode);
        syncInternalLinksLang(mode);

        // Re-bind all interactive widgets on freshly swapped nodes
        renderEditionDate();
        initSectionStrip();
        initNavMore();
        initScrollReveals();
        updateReadingProgress();
        window.imoleInitReader?.();
        window.imoleInitEdition?.();
        window.imoleInitArticleUI?.();
        window.imoleInitHomeRailTabs?.();
        window.imoleMountPlayers?.();
        window.imoleInitPlacements?.();
    }

    function switchPageLanguage(mode, fallbackHref) {
        const clean = normLangMode(mode);
        if (!clean) return;
        setLangCookie(clean);
        const targetUrl = buildLangUrl(clean);
        const fetchUrl = isLoggedInSession() ? buildLangUrl(clean, { _nc: '1' }) : targetUrl;
        const nextKey = cacheKeyFor(clean);
        const mainEl = document.getElementById('content');
        const seq = ++langSwitchSeq;

        if (langHtmlCache.has(nextKey)) {
            const cachedHtml = langHtmlCache.get(nextKey);
            const nextDoc = new DOMParser().parseFromString(cachedHtml, 'text/html');
            applySwappedDocument(nextDoc, clean, targetUrl);
            return;
        }

        if (langSwitchCtrl) {
            try { langSwitchCtrl.abort(); } catch (err) {}
        }
        langSwitchCtrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
        if (mainEl) mainEl.classList.add('is-lang-switching');

        fetch(fetchUrl, {
            credentials: 'same-origin',
            cache: isLoggedInSession() ? 'no-store' : 'default',
            headers: { 'X-Requested-With': 'ImoleLangSwitch', Accept: 'text/html' },
            signal: langSwitchCtrl ? langSwitchCtrl.signal : undefined,
        })
            .then((res) => {
                if (!res.ok) throw new Error('HTTP ' + res.status);
                return res.text();
            })
            .then((html) => {
                if (seq !== langSwitchSeq) return;
                const nextDoc = new DOMParser().parseFromString(html, 'text/html');
                if (!nextDoc.getElementById('content')) {
                    throw new Error('Missing main content container');
                }
                if (langHtmlCache.size >= 12) {
                    langHtmlCache.delete(langHtmlCache.keys().next().value);
                }
                langHtmlCache.set(nextKey, html);
                applySwappedDocument(nextDoc, clean, targetUrl);
            })
            .catch((err) => {
                if (err && err.name === 'AbortError') return;
                if (fallbackHref) window.location.assign(fallbackHref);
            })
            .finally(() => {
                if (seq === langSwitchSeq && mainEl) {
                    mainEl.classList.remove('is-lang-switching');
                }
            });
    }

    function reconcilePersistedLanguage() {
        if (!document.querySelector('.imole-lang-switch')) return;
        const urlLang = normLangMode(new URLSearchParams(window.location.search).get('lang'));
        if (urlLang) {
            setLangCookie(urlLang);
            syncInternalLinksLang(urlLang);
            syncInfiniteScrollLang(urlLang);
            return;
        }
        const saved = getSavedCookieLang();
        if (!saved) return;
        const rendered = getRenderedLangMode();
        if (saved !== rendered && isPublicNavPath(window.location.pathname)) {
            switchPageLanguage(saved, null);
        } else if (saved !== getDefaultLangMode()) {
            syncInternalLinksLang(saved);
            syncInfiniteScrollLang(saved);
        }
    }

    reconcilePersistedLanguage();
    window.addEventListener('pageshow', (ev) => {
        if (ev.persisted) reconcilePersistedLanguage();
    });

    // Propagate active language preference onto dynamically added links (infinite scroll, search results, etc.) before navigation
    document.addEventListener('click', (e) => {
        const a = e.target.closest('a[href]');
        if (!a || a.hasAttribute('data-lang-switch')) return;
        const sticky = getStickyLangMode();
        if (sticky) {
            applyLangToAnchor(a, sticky, true);
        }
    }, true);

    document.addEventListener('click', (e) => {
        if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        const link = e.target.closest('a[data-lang-switch]');
        if (!link) return;
        const mode = normLangMode(link.dataset.langSwitch);
        if (!mode) return;

        e.preventDefault();
        const fromDrawer = Boolean(link.closest('#psg-mobile-drawer'));
        const isArticleSwitch = Boolean(link.closest('.imole-lang-switch--article'));
        const currentMode = getCurrentLangMode();
        const alreadySame = isArticleSwitch
            ? (link.classList.contains('is-active') && currentMode === mode)
            : (currentMode === mode);
        if (alreadySame) {
            setLangCookie(mode);
            syncInternalLinksLang(mode);
            if (fromDrawer && mobileDrawer?.classList.contains('is-open')) setDrawerOpen(false);
            return;
        }

        // Close slide-out drawer immediately so the reader watches the news page transition cleanly
        if (fromDrawer && mobileDrawer?.classList.contains('is-open')) {
            setDrawerOpen(false);
        }

        // Immediate optimistic highlight on matching site/article switchers
        document.querySelectorAll('.imole-lang-switch a[data-lang-switch]').forEach((a) => {
            const grp = a.closest('.imole-lang-switch');
            if (!grp) return;
            if (grp.classList.contains('imole-lang-switch--article') && mode === 'normal') return;
            const isAct = normLangMode(a.dataset.langSwitch) === mode;
            a.classList.toggle('is-active', isAct);
            if (isAct) a.setAttribute('aria-current', 'true');
            else a.removeAttribute('aria-current');
        });

        switchPageLanguage(mode, link.href);
    });
});
