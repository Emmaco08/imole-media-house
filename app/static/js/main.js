/**
 * Imole Media House — Navigation, search and reader preferences
 * Handles: sticky header, BBC slide-out drawer, GPU reading progress,
 * editorial scroll reveal & stagger choreography, Command Search (Ctrl+K / /),
 * Dark and light mode,
 * Back-to-Top button, and flash toasts.
 */

document.addEventListener('DOMContentLoaded', function () {
    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    const date = document.querySelector('[data-edition-date]');
    if (date) {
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
    const strip = document.querySelector('.imole-sections');
    const selected = strip?.querySelector('[aria-current]');
    if (selected) {
        const center = () => { strip.scrollLeft = selected.offsetLeft - (strip.clientWidth - selected.offsetWidth) / 2; };
        document.fonts.ready.then(center);
        window.addEventListener('resize', center);
    }
    const more = document.querySelector('.psg-nav-more');
    if (more) {
        const button = more.querySelector('button');
        const panel = more.querySelector('.psg-dropdown');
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
            mobileDrawer.querySelector('.bbc-drawer-body').scrollTop = 0;
            mobileCloseBtn?.focus({preventScroll:true});
        }
        else mobileMenuBtn?.focus();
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

    // BBC-style accordion sub-sections inside drawer
    if (mobileDrawer) {
        mobileDrawer.inert = true;
        mobileDrawer.querySelectorAll('.bbc-drawer-acc-toggle').forEach((btn) => {
            btn.addEventListener('click', () => {
                const wrap = btn.closest('.bbc-drawer-acc');
                const sub = wrap ? wrap.querySelector('.bbc-drawer-sublist') : null;
                if (!wrap || !sub) return;
                const willExpand = !wrap.classList.contains('is-expanded');
                wrap.classList.toggle('is-expanded', willExpand);
                sub.hidden = !willExpand;
                btn.setAttribute('aria-expanded', willExpand ? 'true' : 'false');
            });
        });
    }

    /* ---------- 4. Instant BBC Command Search Overlay (/ or Ctrl+K) ---------- */
    const cmdOverlay = document.getElementById('psg-cmd-search');
    const cmdInput = document.getElementById('psg-cmd-input');
    const cmdResults = document.getElementById('psg-cmd-results');
    const initialCmdHtml = cmdResults ? cmdResults.innerHTML : '';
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

    /* ---------- 7. GPU-Composited Reading Progress Bar ---------- */
    const articleBody = document.getElementById('story-body') || document.querySelector('.prose');
    if (articleBody) {
        const progressBar = document.createElement('div');
        progressBar.id = 'reading-progress';
        progressBar.setAttribute('aria-hidden', 'true');
        document.body.appendChild(progressBar);

        let rTick = false;
        const updateProgress = () => {
            const rect = articleBody.getBoundingClientRect();
            const total = articleBody.offsetHeight - window.innerHeight * 0.65;
            const scrolled = -rect.top + window.innerHeight * 0.25;
            const ratio = total > 0 ? Math.max(0, Math.min(1, scrolled / total)) : 0;
            progressBar.style.transform = `scaleX(${ratio})`;
            rTick = false;
        };

        window.addEventListener('scroll', () => {
            if (!rTick) {
                window.requestAnimationFrame(updateProgress);
                rTick = true;
            }
        }, { passive: true });
        updateProgress();
    }

    /* ---------- 8. Editorial Scroll Reveal & Stagger Choreography ---------- */
    const revealEls = document.querySelectorAll('[data-reveal], [data-stagger]');
    if (revealEls.length > 0) {
        if (prefersReducedMotion || !('IntersectionObserver' in window)) {
            revealEls.forEach((el) => el.classList.add('is-visible'));
        } else {
            const io = new IntersectionObserver((entries, observer) => {
                entries.forEach((entry) => {
                    if (entry.isIntersecting) {
                        entry.target.classList.add('is-visible');
                        observer.unobserve(entry.target);
                    }
                });
            }, { threshold: 0.02, rootMargin: '0px 0px 40px 0px' });

            revealEls.forEach((el) => io.observe(el));
        }
    }

    /* ---------- 9. Smooth Anchor Scroll ---------- */
    document.querySelectorAll('a[href^="#"]').forEach((anchor) => {
        anchor.addEventListener('click', function (e) {
            const href = this.getAttribute('href');
            if (!href || href === '#') return;
            const target = document.querySelector(href);
            if (target) {
                e.preventDefault();
                target.scrollIntoView({ behavior: prefersReducedMotion ? 'auto' : 'smooth', block: 'start' });
            }
        });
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
    const hasLoggedInFlag = document.cookie.split(';').some((c) => c.trim() === 'imole_logged_in=1');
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
});
