(() => {
    const page = document.body.dataset.studioPage;

    // =========================================================================
    // RELOAD-FREE EDITORIAL STUDIO ENGINE (Imole Media House)
    // =========================================================================
    let asyncInFlight = 0;

    function setAsyncLoading(active) {
        const bar = document.getElementById('nr-async-bar');
        asyncInFlight = Math.max(0, asyncInFlight + (active ? 1 : -1));
        if (bar) bar.classList.toggle('is-active', asyncInFlight > 0);
    }

    function looksDangerous(msg, url) {
        const hay = ((msg || '') + ' ' + (url || '')).toLowerCase();
        return /(delete|remove|revoke|permanently|pause all|unpublish|discard)/.test(hay);
    }

    function inferConfirmCopy(msg, danger) {
        const low = (msg || '').toLowerCase();
        if (low.includes('revoke')) return { title: 'Revoke invitation?', label: 'Revoke' };
        if (low.includes('delete') || low.includes('remove')) return { title: 'Confirm deletion', label: 'Delete' };
        if (low.includes('pause all')) return { title: 'Pause all campaigns?', label: 'Pause All' };
        if (low.includes('activate all')) return { title: 'Activate campaigns?', label: 'Activate All' };
        if (low.includes('unpublish') || low.includes('draft')) return { title: 'Move back to draft?', label: 'Unpublish' };
        if (low.includes('publish')) return { title: 'Publish live now?', label: 'Publish Live' };
        if (low.includes('restore revision')) return { title: 'Restore earlier version?', label: 'Restore' };
        if (low.includes('send this news briefing')) return { title: 'Send briefing blast?', label: 'Send Briefing' };
        return { title: danger ? 'Confirm action' : 'Continue?', label: danger ? 'Confirm' : 'Continue' };
    }

    window.psgAdminConfirm = function (message, opts) {
        opts = opts || {};
        const danger = typeof opts.danger === 'boolean' ? opts.danger : looksDangerous(message, opts.url);
        const inferred = inferConfirmCopy(message, danger);
        const title = opts.title || inferred.title;
        const confirmLabel = opts.confirmLabel || inferred.label;
        const cancelLabel = opts.cancelLabel || 'Cancel';

        if (typeof HTMLDialogElement === 'undefined') {
            return Promise.resolve(window.confirm(message));
        }

        return new Promise((resolve) => {
            const dlg = document.createElement('dialog');
            dlg.className = 'nr-confirm-dialog' + (danger ? ' is-danger' : '');
            dlg.setAttribute('aria-labelledby', 'nr-confirm-title');
            dlg.setAttribute('aria-describedby', 'nr-confirm-msg');
            dlg.innerHTML = `
                <div class="nr-confirm-body">
                    <div class="nr-confirm-kicker">${danger ? 'Confirm destructive action' : 'Editorial Studio'}</div>
                    <h2 class="nr-confirm-title" id="nr-confirm-title"></h2>
                    <p class="nr-confirm-msg" id="nr-confirm-msg"></p>
                </div>
                <div class="nr-confirm-foot">
                    <button type="button" class="nr-btn nr-btn--sm" data-confirm-cancel></button>
                    <button type="button" class="nr-btn nr-btn--sm nr-confirm-accept" data-confirm-ok></button>
                </div>
            `;
            dlg.querySelector('#nr-confirm-title').textContent = title;
            dlg.querySelector('#nr-confirm-msg').textContent = message || 'Are you sure you want to continue?';
            const cancelBtn = dlg.querySelector('[data-confirm-cancel]');
            const okBtn = dlg.querySelector('[data-confirm-ok]');
            cancelBtn.textContent = cancelLabel;
            okBtn.textContent = confirmLabel;

            let settled = false;
            const finish = (val) => {
                if (settled) return;
                settled = true;
                try { dlg.close(); } catch (e) {}
                dlg.remove();
                resolve(Boolean(val));
            };

            cancelBtn.addEventListener('click', () => finish(false));
            okBtn.addEventListener('click', () => finish(true));
            dlg.addEventListener('cancel', (ev) => { ev.preventDefault(); finish(false); });
            dlg.addEventListener('click', (ev) => {
                if (ev.target === dlg) finish(false);
            });

            document.body.appendChild(dlg);
            dlg.showModal();
            (danger ? cancelBtn : okBtn).focus({ preventScroll: true });
        });
    };

    function isEditorPath(pathname) {
        return pathname === '/admin/articles/new' || /^\/admin\/articles\/\d+\/edit$/.test(pathname);
    }

    function sameAdminSurface(curPath, nextPath) {
        if (curPath === nextPath) return true;
        if (isEditorPath(curPath) && isEditorPath(nextPath)) return true;
        return false;
    }

    function syncShellMetadata(doc) {
        const freshCsrf = doc.querySelector('meta[name="studio-csrf"]')?.content;
        if (freshCsrf) {
            const curMeta = document.querySelector('meta[name="studio-csrf"]');
            if (curMeta) curMeta.content = freshCsrf;
            document.querySelectorAll('input[name="csrf_token"]').forEach((inp) => {
                inp.value = freshCsrf;
            });
        }

        // Keep sidebar badge counts (review queue, pending comments) live
        const docLinks = doc.querySelectorAll('.nr-nav .nr-nav-link');
        const curLinks = document.querySelectorAll('.nr-nav .nr-nav-link');
        if (docLinks.length && curLinks.length) {
            const freshByHref = new Map();
            docLinks.forEach((a) => freshByHref.set(a.getAttribute('href'), a));
            curLinks.forEach((curA) => {
                const matchA = freshByHref.get(curA.getAttribute('href'));
                if (!matchA) return;
                const curBadge = curA.querySelector('.nr-nav-badge');
                const freshBadge = matchA.querySelector('.nr-nav-badge');
                if (freshBadge && curBadge) {
                    curBadge.textContent = freshBadge.textContent;
                    curBadge.className = freshBadge.className;
                } else if (freshBadge && !curBadge) {
                    curA.appendChild(document.importNode(freshBadge, true));
                } else if (!freshBadge && curBadge) {
                    curBadge.remove();
                }
            });
        }

        // Keep sidebar user avatar & name synced after profile/avatar edits
        const freshUserBox = doc.querySelector('.nr-user-box');
        const curUserBox = document.querySelector('.nr-user-box');
        if (freshUserBox && curUserBox) {
            curUserBox.innerHTML = freshUserBox.innerHTML;
        }
    }

    function extractAndShowFlashes(doc) {
        const flashes = [];
        let hasError = false;
        doc.querySelectorAll('#nr-flash-stack .nr-flash, .nr-flash-stack .nr-flash').forEach((el) => {
            const span = el.querySelector('span');
            const text = (span ? span.textContent : el.textContent).replace(/×\s*$/, '').trim();
            let cat = 'info';
            if (el.classList.contains('nr-flash--success')) cat = 'success';
            else if (el.classList.contains('nr-flash--error') || el.classList.contains('nr-flash--danger')) {
                cat = 'error';
                hasError = true;
            } else if (el.classList.contains('nr-flash--warning')) cat = 'warning';
            if (text) {
                flashes.push({ text, cat });
                if (window.nrToast) window.nrToast(text, cat);
            }
        });
        return { flashes, hasError };
    }

    function rebuildSettingsJump() {
        const jump = document.getElementById('settings-jump');
        if (!jump) return;
        jump.innerHTML = '';
        document.querySelectorAll('.nr-settings-section').forEach((section, i) => {
            section.id ||= 'settings-' + i;
            const heading = section.querySelector('h2');
            if (!heading) return;
            const link = document.createElement('a');
            link.href = '#' + section.id;
            link.textContent = heading.textContent;
            jump.append(link);
        });
    }

    function syncPageHelpers() {
        rebuildSettingsJump();
        // Re-apply comment text filter if user had typed a term before approving/deleting
        const cFilter = document.getElementById('filter-comments');
        if (cFilter && cFilter.value.trim()) {
            const term = cFilter.value.trim().toLowerCase();
            document.querySelectorAll('.moderation-item').forEach((item) => {
                item.hidden = !item.textContent.toLowerCase().includes(term);
            });
        }
    }

    function swapDomFromDoc(doc, opts) {
        opts = opts || {};
        const swapZones = Array.isArray(opts.swapZones) && opts.swapZones.length ? opts.swapZones : null;

        // Remember open <details id="..."> panels across full swaps
        const openDetailsIds = [];
        document.querySelectorAll('details[id][open]').forEach((d) => openDetailsIds.push(d.id));

        if (swapZones) {
            swapZones.forEach((zoneName) => {
                const curEl = document.querySelector(`[data-async-zone="${zoneName}"]`);
                const nextEl = doc.querySelector(`[data-async-zone="${zoneName}"]`);
                if (curEl && nextEl) {
                    curEl.innerHTML = nextEl.innerHTML;
                }
            });
        } else {
            const curContent = document.querySelector('main.nr-content');
            const nextContent = doc.querySelector('main.nr-content');
            if (curContent && nextContent) {
                curContent.innerHTML = nextContent.innerHTML;
            }
            const curTopActions = document.querySelector('[data-async-zone="topbar-actions"]');
            const nextTopActions = doc.querySelector('[data-async-zone="topbar-actions"]');
            if (curTopActions && nextTopActions) {
                curTopActions.innerHTML = nextTopActions.innerHTML;
            }
            const freshSearch = doc.getElementById('nr-global-search');
            const curSearch = document.getElementById('nr-global-search');
            if (freshSearch && curSearch && document.activeElement !== curSearch) {
                curSearch.value = freshSearch.value;
            }
        }

        // Restore open <details> panels
        openDetailsIds.forEach((id) => {
            const el = document.getElementById(id);
            if (el && el.tagName === 'DETAILS') el.open = true;
        });

        // Update page title & heading if changed (e.g. New story -> Editing Story)
        const nextTitle = doc.querySelector('title');
        if (nextTitle && nextTitle.textContent) document.title = nextTitle.textContent;
        const curH1 = document.querySelector('.nr-page-title');
        const nextH1 = doc.querySelector('.nr-page-title');
        if (curH1 && nextH1 && curH1.textContent !== nextH1.textContent) {
            curH1.textContent = nextH1.textContent;
        }

        syncShellMetadata(doc);
        syncPageHelpers();

        if (opts.preserveScroll !== false && typeof opts.savedScrollY === 'number') {
            const maxY = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
            window.scrollTo({ top: Math.min(opts.savedScrollY, maxY), behavior: 'instant' });
        } else if (opts.preserveScroll === false && window.scrollY > 120) {
            window.scrollTo({ top: 0, behavior: 'smooth' });
        }
    }

    function parseZonesList(val) {
        if (Array.isArray(val)) return val.filter(Boolean);
        if (typeof val === 'string' && val.trim()) {
            return val.split(',').map((s) => s.trim()).filter(Boolean);
        }
        return [];
    }

    window.psgAdminRefresh = async function (targetUrl, opts) {
        opts = opts || {};
        const urlObj = new URL(targetUrl || window.location.href, window.location.href);
        if (urlObj.origin !== window.location.origin) {
            window.location.assign(urlObj.href);
            return false;
        }

        const savedScrollY = window.scrollY;
        const swapZones = parseZonesList(opts.swapZones);
        const contentEl = document.querySelector('main.nr-content');
        setAsyncLoading(true);
        if (contentEl && !swapZones.length) contentEl.classList.add('nr-zone-updating');

        try {
            const res = await fetch(urlObj.href, {
                method: 'GET',
                credentials: 'same-origin',
                headers: {
                    'X-Requested-With': 'XMLHttpRequest',
                    'X-PSG-Admin-Async': '1',
                },
            });

            if (res.status === 401 || /\/auth\/|\/login/.test(new URL(res.url, window.location.href).pathname)) {
                if (window.nrToast) window.nrToast('Session expired. Please sign in again.', 'warning');
                window.location.assign(res.url);
                return false;
            }
            if (!res.ok) {
                if (window.nrToast) window.nrToast('Could not refresh view. Please try again.', 'error');
                return false;
            }

            const html = await res.text();
            const doc = new DOMParser().parseFromString(html, 'text/html');
            const finalUrl = new URL(res.url || urlObj.href, window.location.href);

            if (!sameAdminSurface(window.location.pathname, finalUrl.pathname)) {
                window.location.assign(finalUrl.href);
                return false;
            }

            extractAndShowFlashes(doc);
            swapDomFromDoc(doc, {
                swapZones,
                preserveScroll: opts.preserveScroll !== false,
                savedScrollY,
            });

            const nextRel = finalUrl.pathname + finalUrl.search + (urlObj.hash || '');
            const curRel = window.location.pathname + window.location.search + window.location.hash;
            if (nextRel !== curRel) {
                if (opts.pushState) window.history.pushState({ psgAdmin: true }, '', nextRel);
                else window.history.replaceState({ psgAdmin: true }, '', nextRel);
            }

            document.dispatchEvent(new CustomEvent('psg:admin-swapped', {
                detail: { url: finalUrl.href, doc, zones: swapZones, method: 'GET' },
            }));
            return true;
        } catch (err) {
            if (window.nrToast) window.nrToast('Connection issue while updating view.', 'error');
            return false;
        } finally {
            if (contentEl) contentEl.classList.remove('nr-zone-updating');
            setAsyncLoading(false);
        }
    };

    window.psgAdminSubmit = async function (form, opts) {
        opts = opts || {};
        if (!form) return false;
        if (form.dataset.psgBusy === '1') return false;

        const actionUrl = new URL(opts.action || form.getAttribute('action') || window.location.href, window.location.href);
        if (actionUrl.origin !== window.location.origin) {
            form.submit();
            return false;
        }

        const submitter = opts.submitter || null;
        const swapZones = parseZonesList(opts.swapZones || form.dataset.asyncZones);
        const resetOnSuccess = Boolean(opts.resetOnSuccess || form.dataset.asyncReset === 'true');
        const savedScrollY = window.scrollY;

        const targetRows = [];
        if (opts.targetRows) {
            Array.from(opts.targetRows).forEach((el) => { if (el) targetRows.push(el); });
        } else if (opts.targetRow) {
            targetRows.push(opts.targetRow);
        }

        const isDelete = typeof opts.isDelete === 'boolean'
            ? opts.isDelete
            : /\/(delete|revoke)(\/|$)/.test(actionUrl.pathname);

        const fd = new FormData(form);
        if (submitter && submitter.name) {
            fd.append(submitter.name, submitter.value || '');
        }
        // Always ensure csrf_token is present for POST safety
        if (!fd.has('csrf_token')) {
            const metaCsrf = document.querySelector('meta[name="studio-csrf"]')?.content;
            if (metaCsrf) fd.append('csrf_token', metaCsrf);
        }

        form.dataset.psgBusy = '1';
        setAsyncLoading(true);

        const origBtnHtml = submitter ? submitter.innerHTML : null;
        const origBtnDisabled = submitter ? submitter.disabled : false;
        if (submitter) {
            submitter.classList.add('is-busy');
            submitter.disabled = true;
            if (submitter.dataset.busyText) {
                submitter.textContent = submitter.dataset.busyText;
            }
        }
        if (isDelete) {
            targetRows.forEach((row) => row.classList.add('nr-row-removing'));
        }

        try {
            const res = await fetch(actionUrl.href, {
                method: (opts.method || form.getAttribute('method') || 'POST').toUpperCase(),
                body: fd,
                credentials: 'same-origin',
                headers: {
                    'X-Requested-With': 'XMLHttpRequest',
                    'X-PSG-Admin-Async': '1',
                    'X-PSG-Return-Url': window.location.pathname + window.location.search,
                },
            });

            const finalUrl = new URL(res.url || window.location.href, window.location.href);
            if (res.status === 401 || /\/auth\/|\/login/.test(finalUrl.pathname)) {
                if (window.nrToast) window.nrToast('Session expired. Please sign in again.', 'warning');
                window.location.assign(finalUrl.href);
                return false;
            }

            const ct = (res.headers.get('content-type') || '').toLowerCase();
            if (ct.includes('application/json')) {
                const data = await res.json();
                const ok = res.ok && data.ok !== false && data.success !== false;
                if (data.message || data.error) {
                    if (window.nrToast) window.nrToast(data.message || data.error, ok ? 'success' : 'error');
                }
                if (!ok) {
                    targetRows.forEach((row) => row.classList.remove('nr-row-removing'));
                    if (typeof opts.onError === 'function') opts.onError(data);
                    return false;
                }
                if (typeof opts.onSuccess === 'function') opts.onSuccess({ res, data, hasError: false });
                if (opts.refreshAfterJson !== false) {
                    await window.psgAdminRefresh(window.location.href, { swapZones, preserveScroll: true });
                }
                return true;
            }

            if (res.status >= 500) {
                targetRows.forEach((row) => row.classList.remove('nr-row-removing'));
                if (window.nrToast) window.nrToast('Server error while saving changes. Please try again.', 'error');
                if (typeof opts.onError === 'function') opts.onError(new Error('HTTP ' + res.status));
                return false;
            }

            const html = await res.text();
            const doc = new DOMParser().parseFromString(html, 'text/html');

            // If server intentionally redirected to a different admin section, navigate cleanly
            if (!sameAdminSurface(window.location.pathname, finalUrl.pathname)) {
                window.location.assign(finalUrl.href);
                return true;
            }

            const { hasError } = extractAndShowFlashes(doc);
            if (hasError) {
                targetRows.forEach((row) => row.classList.remove('nr-row-removing'));
            } else {
                // Close any open edit modals cleanly once saved
                document.querySelectorAll('.nr-modal-backdrop.is-open').forEach((m) => m.classList.remove('is-open'));
            }

            swapDomFromDoc(doc, {
                swapZones,
                preserveScroll: opts.preserveScroll !== false,
                savedScrollY,
            });

            // Sync URL cleanly (e.g., /articles/new -> /articles/42/edit or clamped page)
            const nextRel = finalUrl.pathname + finalUrl.search;
            const curRel = window.location.pathname + window.location.search;
            if (nextRel !== curRel) {
                window.history.replaceState({ psgAdmin: true }, '', nextRel);
            }

            if (!hasError && resetOnSuccess && form.isConnected) {
                form.reset();
            }

            document.dispatchEvent(new CustomEvent('psg:admin-swapped', {
                detail: { url: finalUrl.href, doc, form, zones: swapZones, hasError, method: 'POST' },
            }));

            if (typeof opts.onSuccess === 'function') {
                opts.onSuccess({ res, doc, hasError, url: finalUrl.href });
            }
            return !hasError;
        } catch (err) {
            targetRows.forEach((row) => row.classList.remove('nr-row-removing'));
            if (window.nrToast) window.nrToast('Request failed. Check your connection and try again.', 'error');
            if (typeof opts.onError === 'function') opts.onError(err);
            return false;
        } finally {
            delete form.dataset.psgBusy;
            if (submitter && submitter.isConnected) {
                submitter.classList.remove('is-busy');
                submitter.disabled = origBtnDisabled;
                if (submitter.dataset.busyText && origBtnHtml !== null) {
                    submitter.innerHTML = origBtnHtml;
                }
            }
            setAsyncLoading(false);
        }
    };

    // Global form submit interceptor (POST mutations + same-page GET filters)
    document.addEventListener('submit', async (e) => {
        const form = e.target;
        if (!(form instanceof HTMLFormElement)) return;
        if (e.defaultPrevented) return;
        if (!form.closest('.nr-shell')) return;
        if (form.dataset.noAsync === '1' || form.dataset.asyncManual === '1') return;

        const method = (form.getAttribute('method') || 'GET').toUpperCase();
        if (method === 'DIALOG') return;

        const actionUrl = new URL(form.getAttribute('action') || window.location.href, window.location.href);
        if (actionUrl.origin !== window.location.origin || !actionUrl.pathname.startsWith('/admin/')) return;

        const submitter = e.submitter || null;

        if (method === 'GET') {
            const isFilterForm = form.classList.contains('nr-filter-bar')
                || form.hasAttribute('data-async-get')
                || (form.classList.contains('nr-quick-search') && actionUrl.pathname === window.location.pathname)
                || actionUrl.pathname === window.location.pathname;
            if (!isFilterForm || actionUrl.pathname !== window.location.pathname) return;

            e.preventDefault();
            const params = new URLSearchParams();
            const fd = new FormData(form);
            if (submitter && submitter.name) fd.append(submitter.name, submitter.value || '');
            for (const [k, v] of fd.entries()) {
                const str = String(v);
                if (str !== '') params.append(k, str);
            }
            const qs = params.toString();
            const target = actionUrl.pathname + (qs ? '?' + qs : '');
            await window.psgAdminRefresh(target, { pushState: true, preserveScroll: false });
            return;
        }

        if (method === 'POST') {
            e.preventDefault();
            const confirmMsg = (submitter && submitter.dataset.confirm) || form.dataset.confirm;
            if (confirmMsg) {
                const ok = await window.psgAdminConfirm(confirmMsg, { url: actionUrl.pathname });
                if (!ok) return;
            }
            const anchor = submitter || form;
            const targetRow = anchor.closest('tr, .moderation-item, .nr-media-card, .nr-list-clean > li');
            const isDelete = /\/(delete|revoke)(\/|$)/.test(actionUrl.pathname)
                || Boolean(submitter && submitter.classList.contains('nr-btn--danger') && looksDangerous(confirmMsg || submitter.textContent, actionUrl.pathname));

            await window.psgAdminSubmit(form, {
                submitter,
                targetRow,
                isDelete,
            });
        }
    });

    // Delegated auto-submit for filter & role dropdowns (replaces inline this.form.submit())
    document.addEventListener('change', (e) => {
        const el = e.target;
        if (!el || !el.matches) return;

        if (el.matches('[data-auto-submit]') && el.form) {
            if (typeof el.form.requestSubmit === 'function') {
                el.form.requestSubmit();
            } else {
                el.form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
            }
            return;
        }

        // Delegated portrait preview for profile_form.html (survives DOM swaps)
        if (el.id === 'portrait-file' && el.files && el.files[0]) {
            const file = el.files[0];
            el.setCustomValidity(file.size > 5242880 ? 'Choose a photo under 5 MB.' : '');
            if (!el.reportValidity()) return;
            const preview = document.getElementById('portrait-image');
            if (preview) {
                preview.src = URL.createObjectURL(file);
                preview.hidden = false;
            }
            if (el.form && el.form.elements.remove) el.form.elements.remove.checked = false;
        }
    });

    // Reload-free same-page tab, pagination, and filter-reset links
    document.addEventListener('click', (e) => {
        // Close open modals on backdrop click
        if (e.target && e.target.classList && e.target.classList.contains('nr-modal-backdrop') && e.target.classList.contains('is-open')) {
            e.target.classList.remove('is-open');
            return;
        }

        if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        const link = e.target.closest && e.target.closest('.nr-tabs a, .nr-pagination a, .nr-card-foot a, .delivery-log a, .nr-filter-bar a.nr-btn');
        if (!link) return;
        if (link.target === '_blank' || link.hasAttribute('download') || link.dataset.noAsync === '1') return;

        const targetUrl = new URL(link.href, window.location.href);
        if (targetUrl.origin !== window.location.origin) return;
        if (targetUrl.pathname !== window.location.pathname) return;

        e.preventDefault();
        window.psgAdminRefresh(targetUrl.href, { pushState: true, preserveScroll: false });
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            document.querySelectorAll('.nr-modal-backdrop.is-open').forEach((m) => m.classList.remove('is-open'));
        }
    });

    window.addEventListener('popstate', () => {
        if (window.location.pathname.startsWith('/admin/')) {
            window.psgAdminRefresh(window.location.href, { pushState: false, preserveScroll: false });
        }
    });

    // Delegated comment filter (survives reload-free moderation swaps)
    document.addEventListener('input', (e) => {
        if (e.target && e.target.id === 'filter-comments') {
            const term = e.target.value.trim().toLowerCase();
            document.querySelectorAll('.moderation-item').forEach((item) => {
                item.hidden = !item.textContent.toLowerCase().includes(term);
            });
        }
    });

    rebuildSettingsJump();

    // Only include tools that are present for this role, screen size and page state.
    // A fourth value opens the named Inspector or AI Desk pane during that step.
    const editor = [
        ['.ed-type-switch', 'Choose the story format', 'Use News for a factual report. Choose Feature, Analysis or Opinion when the piece calls for a different treatment.'],
        ['.nr-topbar [onclick*=WirePaste]', 'Bring in existing copy', 'Smart Paste can turn text you already have into editable blocks. Check the formatting and verify the source before using it.'],
        ['#story-title', 'Write the headline', 'Lead with the most important development. Name the person or place and explain what changed.'],
        ['#story-subtitle', 'Add context', 'Give readers one detail that explains why the story matters. Avoid repeating the headline.'],
        ['.ed-block-bar', 'Edit a paragraph', 'Use the toolbar to format selected text. The arrows move the entire block up or down.'],
        ['[title="Insert Link"]', 'Link to a source', 'Select the words to link, then choose Link or press Ctrl or Command + K. Paste the source address and check the link text.'],
        ['.ed-add-dock [onclick*=heading]', 'Break up a long report', 'Add a subheading where the focus changes. Place related paragraphs under it.'],
        ['.ed-add-dock [onclick*=image]', 'Add an image in the story', 'Insert a photo beside the reporting it illustrates. Include a caption, a credit and a description for screen readers.'],
        ['.ed-add-dock [onclick*=quote]', 'Quote a speaker', 'Use Quote for exact words and identify the speaker. A pullquote highlights a line already in the story.'],
        ['.ed-mobile-insp-btn', 'Open the inspector', 'The next steps open the Inspector for you. This is where you prepare the story for publication.'],
        ['#suggest-fields', 'Get writing assistance', 'After 25 words, ask the assistant for suggestions. It only fills empty fields. Check the result or undo the suggestions.', 'insp-publish'],
        ['#category_id', 'Assign a news desk', 'Choose the section readers will visit for this story. Check the desk even if the assistant selected it.', 'insp-publish'],
        ['label:has([name=is_featured])', 'Choose homepage placement', 'Featured stories enter the lead pool. Use the editor’s pick option to highlight a story in Spotlight.', 'insp-publish'],
        ['label:has(#is-breaking-toggle)', 'Set an urgent alert', 'Only enable Breaking for urgent developments. Set a duration so the alert expires when the news is no longer fresh.', 'insp-publish'],
        ['#featured-dropzone', 'Set a cover photo', 'Choose the main image for the story and its homepage card. Check that the subject remains visible in a wide crop.', 'insp-publish'],
        ['#featured-image-alt', 'Describe the image', 'Write what a reader needs to know about the scene. Use the separate caption and credit fields for context and ownership.', 'insp-publish'],
        ['#ai_summary', 'Write the short brief', 'In SEO & Brief, summarise the central fact in plain language. Check names, figures and dates against the report.', 'insp-seo'],
        ['#ai_bullets', 'Prepare At a glance', 'Put each key fact on its own line. Choose distinct details that readers can scan quickly.', 'insp-seo'],
        ['#ai_tags', 'Set topic tags', 'Separate topics with commas. Use consistent spellings for names, locations and organisations.', 'insp-seo'],
        ['[data-insp=insp-revisions]', 'Review previous versions', 'Saved edits appear here. Compare the date and editor before restoring an earlier version. A new draft starts with no history.', 'insp-revisions'],
        ['#readiness-list', 'Run a final check', 'Check which items are still missing. The checklist covers structure, so verify the reporting and permissions separately.', 'insp-publish'],
        ['#publish_at', 'Schedule a release', 'Choose a future date and time in UTC. Lagos is one hour ahead. Use Schedule Story only when the copy is ready.', 'insp-publish'],
        ['.nr-topbar [onclick*=Preview]', 'Preview before release', 'Check the order of blocks, the cover, links and image captions. Close the preview to make corrections.'],
        ['.ed-studio-actions [onclick*=save]', 'Save your work', 'A draft stays private. Check the current status first because saving a published story updates the live page.'],
        ['.ed-studio-actions [onclick*=review]', 'Hand off for review', 'Submit the story to the editorial queue when another editor should check it.'],
        ['.ed-studio-actions [onclick*=publish]:last-child', 'Publish when approved', 'This action makes the story public. Check the final headline, desk and image, then open the live story after publishing.']
    ];
    const guides = {
        dashboard: [
            ['#nr-menu-toggle, .nr-nav', 'Find your way around', 'Use the Studio menu to switch between Editorial, Audience and Settings tools.'],
            ['.nr-topbar a[href*="/articles/new"]', 'Start a story', 'Open a blank draft here. You can add photos, cite sources and send the story for review.'],
            ['.desk-totals a:first-child', 'Check the review queue', 'Open this count to find stories waiting for an editor. The other counts take you to drafts and published stories.'],
            ['.desk-filter', 'Pick up where you left off', 'Type a headline or author to filter recent stories, then open a story to edit it.'],
            [".desk-totals a:nth-child(2)", "Resume a draft", "Open the draft queue to continue unfinished work without publishing it."],
            [".desk-mast a", "Curate the homepage", "Go to the placement desk to choose a lead, pin a spotlight or manage a breaking alert."],
            ["#recent-stories tr:first-child a", "Open a recent story", "Select the headline to check the latest copy and its publication status."],
            [".nr-topbar-right [name=search]", "Search beyond this list", "Search the wider story catalog when the article you need is no longer in the recent list."]
        ],
        articles: [
            ['.nr-tabs', 'Choose a queue', 'Switch between drafts, stories in review and published work. Each count shows how many stories are in that queue.'],
            ['.nr-filter-bar input[name=search]', 'Find a story', 'Search by headline and use the desk filter to narrow the results.'],
            ['#bulk-action-select', 'Update several stories', 'Select rows first, then choose an action. Check the selection carefully before applying it.'],
            [".nr-filter-bar [name=category]", "Narrow by desk", "Choose a single section to focus your review on one news desk."],
            [".nr-filter-bar [name=author]", "Find an author’s work", "Combine an author with a desk or status to check assignments for a colleague."],
            [".nr-content a[href$=\"/edit\"]", "Open the editor", "Follow the story link to update the text, review its history or prepare a correction."],
            [".nr-topbar a[href*=\"/articles/new\"]", "Write a new story", "Open a blank article. The editor has its own guide for writing, images, SEO and publishing."]
        ],
        new_article: editor, edit_article: editor,
        frontpage_curator: [
            ['.nr-card-head', 'Choose the lead', 'The hero pool supplies the main stories on the homepage. Review the current selection before adding another lead.'],
            ['form:has([value=spotlight]) button', 'Highlight a story', 'Use Spotlight to feature a story in the spotlight band. Select it again to remove that placement.'],
            ['form:has([value=breaking]) button', 'Send a breaking alert', 'Reserve this for urgent news. A new alert appears in the breaking strip for six hours. You can end it early.'],
            ['.nr-topbar-right a[target]', 'Check the live layout', 'Open the homepage in another tab to verify the lead story, spotlight and alerts.'],
            ["form:has([value=featured]) button", "Manage featured stories", "Use the placement control on a published story to add or remove it from the hero pool."],
            [".nr-content a[href$=\"/edit\"]", "Correct the source story", "Open the original article to change its headline or cover. The new copy follows it across placements."],
            [".nr-topbar a[href*=\"/articles/new\"]", "Fill a gap in coverage", "Create a story here. Once published, it can be placed on the front page."]
        ],
        ai_newsroom: [
            ['#schedule-clock-card', 'Check automation', 'See whether the schedule is running and when the next batch is due. Check this before starting a manual run.'],
            ['#mission-count', 'Choose the batch size', 'Start with one story so you can check the sources and writing before requesting more.'],
            ['#mission-region', 'Choose your coverage', 'Set the balance between Nigerian and international reporting. Use the source filter for a specific publication.'],
            ['#mission-launch-btn', 'Review before publishing', 'Open the batch options and choose draft mode to check facts, links and images before publication.'],
            ["#mission-source", "Limit the source", "Use a specific publication to narrow a batch. Verify its original reporting and check for updates."],
            ["#mission-placement", "Control placement", "Choose how these stories should be placed. Reserve prominent slots for verified, important news."],
            ["#scout-region", "Explore the wires", "Choose a region before scanning. This lets you review possible stories before generating a draft.", "scout"],
            ["#scout-scan-btn", "Scan headlines", "Run a scan and check the source and date of each result. Select only the reports worth developing.", "scout"],
            ["#direct_url", "Work from a link", "Paste the original report URL to start from one source. Verify rights and corroborate important claims.", "scout"],
            ["[data-tab=sources]", "Check source coverage", "Review the source list to see which outlets are available for upcoming runs.", "sources"],
            ["#ai_training_playbook", "Set editorial guidance", "Describe the tone, attribution rules and reporting standards the assistant should follow.", "playbook"],
            ["#ai_interval_minutes, #ai_interval_preset", "Plan the schedule", "Choose a frequency your team can review. Check the batch size before enabling automatic runs.", "playbook"],
            ["#ai_scheduled_publish_mode", "Choose a safety check", "Use draft mode for human review. Automatic publishing can put stories on the live site without another approval.", "playbook"],
            ["[data-tab=logs]", "Review the results", "Check activity for completed stories and errors. Open a draft to verify facts and sources.", "logs"]
        ],
        comments: [
            ['.nr-tabs', 'Open the review queue', 'Check pending comments for context. Clean comments can appear automatically.'],
            ['#filter-comments', 'Narrow the conversation', 'Type a word or name to filter the comments on this page. Clear it to see the list again.'],
            ['.moderation-actions', 'Make a decision', 'Approve a comment to make it visible. Delete only when you are sure it should be removed.'],
            [".nr-tabs a[href*=\"pending\"]", "Check pending replies", "Review a flagged comment in context. A link or sensitive word alone does not mean a comment is abusive."],
            [".nr-tabs a[href*=\"approved\"]", "See public comments", "Use the approved list to revisit published replies when readers report a problem."],
            [".nr-tabs a:first-child", "Return to all comments", "Open the full queue to compare comments across statuses. The text filter works on the current page."]
        ],
        subscribers: [
            ['.evening-panel [name=hour]', 'Schedule the evening edition', 'Pick a Lagos delivery time, enable evening sending and save. The next scheduled check after that time starts the mailing.'],
            ['.delivery-log summary', 'Review email activity', 'Expand this section to check sends and estimated opens. Some email apps block or preload images.'],
            ['#blast-subject', 'Write a briefing', 'Give the email a clear subject and introduce the leading story.'],
            ['#blast-test-email', 'Send yourself a preview', 'Use your own address for a test. Check mobile spacing and links before sending to subscribers.'],
            ["#blast-intro", "Introduce the lead", "Explain the main development in one short paragraph. Readers see this above the selected stories."],
            ["#blast-count", "Set the edition length", "Choose how many stories to include. A shorter list is easier to scan on a phone."],
            ["[name=mode][value=test]", "Test delivery", "Send a preview to the test address only. Confirm the sender name, story links and unsubscribe link."],
            ["[name=mode][value=blast]", "Send to active readers", "This sends the edition to subscribers. Check the scheduled edition first to avoid sending similar stories twice."],
            [".nr-content [name=q]", "Find a subscription", "Look up an address to check its status before changing it. Respect opt-outs."]
        ],
        site_settings: [
            ['#settings-jump', 'Jump to a section', 'Use these shortcuts to reach branding, contact details and service settings. Scroll the row for more options.'],
            ['#site_name', 'Set the publication name', 'Use the public name readers should see on the site.'],
            ['.nr-topbar [form=site-settings-form], .nr-settings-sticky-save button', 'Save your changes', 'This saves the entire form. Review changes in each section before applying them to the live site.'],
            ['[data-tours-reset]', 'See the tours again', 'This restarts your guides across the Studio. Each guide appears once when you visit its page.'],
            ["#custom_domain", "Check your domain", "Use the public site domain. Review the canonical address before changing it because shared links depend on it."],
            ["#breaking_alert_text", "Set a site alert", "Use a short notice for readers and check its destination link. Clear the notice when it expires."],
            ["#brevo_sender_email", "Check the email sender", "Use a verified address for newsletters and account messages. Send a test after a change."],
            ["#subscribe_popup_headline", "Edit the invitation", "Tell readers what they will receive. Keep the headline short enough for a phone."],
            ["#subscribe_popup_delay_sec", "Give readers time", "Choose how long the site waits before inviting a reader to subscribe. Allow time to read the opening paragraphs."]
        ],
        analytics: [
            ['.nr-kpi', 'Check readership', 'Compare the seven-day and thirty-day totals to understand recent traffic.'],
            ['.audience-panel .nr-card-head', 'See how people read', 'Compare phone, tablet and desktop views to decide which layouts to check first.'],
            ['.nr-topbar-right .nr-btn', 'Export the catalog', 'Download the article catalog as a CSV for your own analysis.'],
            [".nr-kpi:nth-child(3)", "Check output", "Compare the number of published stories with readership to see how much coverage drove those views."],
            [".nr-kpi:nth-child(4)", "Look at engagement", "Use reader actions alongside views to identify stories that prompted a response."],
            [".nr-chart-bars", "Compare publishing days", "Compare busy days and gaps with your publishing schedule."],
            [".nr-content a[href*=\"/article/\"]", "Read a leading story", "Open a top performer to review its headline, placement and reporting before planning follow-up coverage."]
        ],
        manage_ads: [
            ['[data-async-zone="ads-kpi"] .nr-kpi-grid', 'Track live performance', 'Monitor active campaigns, the site-wide ads switch, total impressions, clicks and average CTR. Figures update live after every change.'],
            ['.nr-topbar form[action*="activate"] button', 'Control all campaigns at once', 'Use Activate All to turn on scheduled campaigns together, or Pause All beside it to halt live advertising immediately with confirmation.'],
            ['#flyer-source', 'Start with one flyer', 'Upload any JPG, PNG, WebP or GIF flyer up to 4 MB. Flyer Studio inspects its shape and ranks the best-fitting ad placements automatically.'],
            ['#flyer-layout', 'Choose a design mode', 'Pick Automatic banner for a 1080 × 360 animated strip, Layered remix to animate flyer regions separately, Full artwork to keep it intact, or Add headline for a promo bar.'],
            ['#flyer-size', 'Set size and output', 'Choose any placement dimension from 1080 × 360 down to 320 × 100 mobile banners, and switch between Still WebP and Animated GIF where supported.'],
            ['#story-tools', 'Smart AI reading, styles & palettes', 'Multi-pass OCR and Smart AI turn your flyer into animated scenes with curated editorial colours (zero neon slop). Switch across 6 distinct banner designs, click Shuffle design & palette for a fresh look, or pick a curated swatch under Artwork and colours.'],
            ['#remix-tools', 'Arrange motion layers', 'Detect separate artwork and text regions on your flyer, adjust their bounds, and choose rise, slide, reveal, zoom or still motion for each layer.'],
            ['#flyer-build', 'Generate and refresh preview', 'Build a live preview without saving anything yet. After editing scenes, banner style, colours, layers or headlines, generate again to verify the update.'],
            ['.flyer-proof', 'Inspect, shuffle, download or apply', 'View the proof at Full size, click New design to rotate to another layout instantly, replay animated GIFs, download a copy, or apply directly with Use as main and Use on mobile.'],
            ['#flyer-studio > details > summary', 'Explore all 12 placements', 'Browse every ad space across the homepage, sections, stories, search, podcast page and popup. Each card shows exact dimensions and live counts — click one to target that slot.', 'ads-slots'],
            ['#campaign-create [name=title]', 'Name the campaign', 'Use the advertiser and dates so your team can find this booking later. Automatic banner pre-fills this automatically when left blank.'],
            ['#campaign-create .ed-type-switch', 'Choose the format type', 'Select Image / GIF for static or Flyer Studio banners, Entrance effect to animate the entire banner on view, or HTML / AdSense for custom ad snippets.'],
            ['#ad-image-url', 'Upload or link main artwork', 'Upload directly to Cloudflare R2 or paste an image URL. Uploading here also loads the file into Flyer Studio and recommends the best placement.'],
            ['#ad-mobile-url', 'Add optional mobile artwork', 'Upload or paste a dedicated 320 × 100 or 300 × 250 banner when fine print on a wide desktop banner would be hard to read on phones.'],
            ['#preview-mobile', 'Preview a narrow screen', 'Switch the live preview to a 320 px mobile frame and check that the logo, offer and contact details stay sharp.'],
            ['#ad-link-url', 'Verify the sponsor link', 'Paste the full destination URL. Applying an Automatic banner fills this automatically when a website or WhatsApp number is recognised.'],
            ['#campaign-create .nr-form-row-2:has([name=position])', 'Choose slot and priority', 'Match the placement to your artwork and set its Priority. Shared slots rotate one campaign per page load, favouring higher priority earlier.'],
            ['#campaign-create .nr-form-row-2:has([name=starts_at])', 'Schedule your flight window', 'Set optional Start and End times in UTC (Lagos is one hour ahead) so campaigns go live and stop automatically on schedule.'],
            ['#campaign-create label:has([name=hold])', 'Hold for approval or publish', 'Tick Save paused for approval to stage a campaign before sign-off, or leave it unticked and click Save campaign to publish live without reloading.'],
            ['[data-async-zone="ads-campaigns"] .nr-card-head', 'Manage live campaigns', 'Review clicks, impressions, CTR and delivery state for every campaign below. Edit details in a modal, pause or activate slots, or delete expired ads — all reload-free.']
        ],
        media_library: [
            ['#media-dropzone', 'Upload media', 'Choose files or drop them here. Check you have permission to publish each image.'],
            ['.nr-content [name=search]', 'Reuse an image', 'Search the library before uploading another copy. Use the editor to add a credit and description.'],
            [".nr-filter-bar button", "Run a library search", "Search part of a filename. Reset the filter to see all uploaded files again."],
            [".nr-filter-bar span", "Check the results", "This count reflects the current results. Check the spelling or remove the filter if an asset is missing."],
            [".nr-media-meta", "Check resolution", "Review the dimensions and file type before using a photo as a cover."],
            ["[data-url]", "Copy the asset link", "Copy the URL for use in an image field. Add a description and credit in the story."],
            ["[data-delete-url]", "Protect published images", "Check where the file is used before deleting it. Removing it may break a story or advertisement."]
        ],
        users: [
            ['#invite-generator-card [name=email]', 'Invite a colleague', 'Use their own email address. They will verify it and accept their invitation.'],
            ['#invite-generator-card [name=role]', 'Choose their permissions', 'Give each colleague only the access they need. Check the role and address before sending.'],
            ['.nr-filter-bar [name=search]', 'Find a team member', 'Search existing accounts to review a colleague’s access or profile.'],
            ["#invite-generator-card button[type=submit]", "Send an invitation", "The recipient accepts using their own email. Never send passwords or verification codes."],
            [".nr-filter-bar [name=role]", "Audit access", "Filter by role to see who has elevated access. Review it when someone changes jobs."],
            [".nr-staff-avatar-btn", "Check the profile", "Review the staff photo and byline before assigning stories."]
        ],
        manage_categories: [
            ['#cat-name', 'Name a news desk', 'Choose a short label that readers will recognise in navigation.'],
            ['#cat-slug', 'Check the address', 'The slug forms part of the public desk link. Use lowercase words separated by hyphens.'],
            ['#cat-desc', 'Describe the coverage', 'Explain which stories belong in this desk before saving it.'],
            ["#cat-color", "Choose a desk colour", "Pick a consistent colour so the team can distinguish sections at a glance."],
            [".nr-content form button[type=submit]", "Create the desk", "Check the name and address first. After creating the desk, assign a story and check its public page."],
            [".nr-table button", "Maintain existing desks", "Open an existing desk to adjust its details, order or visibility. Check public navigation after saving."]
        ],
        profile: [
            ['#portrait-file', 'Choose a byline photo', 'Upload a clear portrait that will remain recognisable at small sizes.'],
            ['.nr-content [name=name]', 'Check your public name', 'Use the name readers should see on your stories.'],
            ['.nr-content [name=bio]', 'Introduce yourself', 'Mention your reporting beat and experience, then save your profile.'],
            [".nr-content button[type=submit]", "Save your byline", "Save your changes, then open a published story to verify the name and portrait readers see."]
        ]
    };
    async function mark(key) {
        const response = await fetch('/admin/tours/' + key, {
            method:'POST', keepalive:true, headers:{'X-CSRFToken':document.querySelector('meta[name=studio-csrf]').content}
        });
        if (!response.ok || !(await response.json()).ok) throw new Error();
    }
    function showGuide() {
        if (!guides[page] || document.querySelector('dialog[open]')) return;
        const visible = selector => [...document.querySelectorAll(selector)].find(el => {
            const box = el.getBoundingClientRect();
            return box.width && box.height && el.getClientRects().length && box.right > 0 && box.left < innerWidth &&
                !el.closest('[inert]') && getComputedStyle(el).visibility === 'visible';
        });
        const inspector = document.getElementById('ed-inspector');
        const originalTab = document.querySelector('.ed-insp-tab.is-active,.nr-subtab.is-active');
        const wasOpen = inspector?.classList.contains('is-mobile-open');
        const previousScroll = inspector?.scrollTop;
        const adsSlotsDetails = page === 'manage_ads' ? document.querySelector('#flyer-studio > details') : null;
        const wasAdsSlotsOpen = Boolean(adsSlotsDetails?.open);
        const steps = guides[page].filter(([selector,,,pane]) => pane ? document.querySelector(selector) : visible(selector));
        // Use existing tab handlers. Never trigger a form, source scan or publishing action.
        function reveal(pane) {
            if (inspector) {
                const mobile = matchMedia('(max-width:1119px)').matches;
                inspector.classList.toggle('is-mobile-open', Boolean(pane && mobile));
                if (pane) {
                    const tab = inspector.querySelector('[data-insp="' + pane + '"]');
                    if (tab && !tab.classList.contains('is-active')) tab.click();
                }
            } else if (pane && page === 'ai_newsroom') {
                const tab = document.querySelector('.nr-subtab[data-tab="' + pane + '"]');
                if (tab && !tab.classList.contains('is-active')) tab.click();
            } else if (adsSlotsDetails) {
                adsSlotsDetails.open = pane === 'ads-slots' ? true : wasAdsSlotsOpen;
            }
        }
        if (!steps.length) return;
        const panel = document.createElement('dialog');
        panel.className = 'studio-guide';
        panel.setAttribute('aria-labelledby', 'guide-title');
        panel.setAttribute('aria-describedby', 'guide-copy');
        panel.innerHTML = `
            <div class="tour-light"></div>
            <section class="tour-card">
                <div class="tour-body">
                    <header>
                        <label class="tour-jump">
                            <span>Studio tour</span>
                            <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m3 6 5 5 5-5"/></svg>
                            <select aria-label="Jump to a tour step"></select>
                        </label>
                        <button type="button" data-skip>Skip tour</button></header>
                    <div aria-live="polite" aria-atomic="true">
                        <h2 id="guide-title"></h2>
                        <p id="guide-copy"></p>
                    </div>
                    <footer>
                        <div class="tour-meter"><span></span><i></i></div>
                        <button type="button" data-back>Back</button>
                        <button type="button" data-next autofocus>Next</button>
                    </footer>
                </div>
            </section>`;
        const q = selector => panel.querySelector(selector);
        const card = q('.tour-card'), light = q('.tour-light'), body = q('.tour-body');
        const next = q('[data-next]'), back = q('[data-back]');
        const jumpTo = q('.tour-jump select');
        steps.forEach(([,title], i) => jumpTo.add(new Option((i+1) + '. ' + title, String(i))));
        jumpTo.onchange = () => {
            const to = jumpTo.selectedIndex;
            direction = to < index ? -1 : 1;
            index = to;
            display();
            next.focus({preventScroll:true});
        };
        const original = window.scrollY;
        const reduced = matchMedia('(prefers-reduced-motion:reduce)');
        let index = 0, frame, target, direction = 1, previousIndex = -1;
        const clamp = (v, min, max) => Math.max(min, Math.min(max, v));
        function position() {
            if (!panel.open) return;
            const width = panel.clientWidth, height = panel.clientHeight;
            const r = target.getBoundingClientRect();
            const x = Math.max(5, r.left - 5), y = Math.max(5, r.top - 5);
            const right = Math.min(width - 5, r.right + 5), bottom = Math.min(height - 5, r.bottom + 5);
            Object.assign(light.style, {left:x+'px', top:y+'px', width:right-x+'px', height:bottom-y+'px'});
            const w = card.offsetWidth;
            const side = width - right > w + 32 ? 'right' : x > w + 32 ? 'left' : '';
            const below = height - bottom >= y;
            body.style.maxHeight = (side ? height - 24 : Math.max(height - bottom, y) - 30) + 'px';
            const h = card.offsetHeight;
            const cx = (x + right) / 2, cy = (y + bottom) / 2;
            const left = side ? (side === 'right' ? right + 17 : x - w - 17) : clamp(cx - w/2, 12, width - w - 12);
            const top = side ? clamp(cy - h/2, 12, height - h - 12) : below ? bottom + 17 : y - h - 17;
            card.dataset.side = side || (below ? 'below' : 'above');
            card.style.left = left + 'px';
            card.style.top = top + 'px';
            card.style.setProperty('--tip', (side ? clamp(cy-top, 20, h-20) : clamp(cx-left, 20, w-20)) + 'px');
        }
        function display() {
            // Responsive controls can disappear when a phone rotates.
            while (steps[index]) {
                reveal(steps[index][3]);
                target = visible(steps[index][0]);
                if (target) break;
                index += direction;
            }
            if (!steps[index]) return panel.close();
            const [, title, text] = steps[index];
            jumpTo.selectedIndex = index;
            q('h2').textContent = title;
            q('p').textContent = text;
            q('.tour-meter span').textContent = (index+1) + ' of ' + steps.length;
            q('.tour-meter i').style.setProperty('--progress', (index+1)/steps.length);
            back.hidden = index === 0;
            next.textContent = index === steps.length - 1 ? 'Finish' : 'Next';
            const box = target.getBoundingClientRect();
            const bar = document.querySelector('.nr-topbar');
            if (inspector?.contains(target)) {
                const bounds = inspector.getBoundingClientRect();
                if (box.top < bounds.top+8 || box.bottom > bounds.bottom-8) {
                    inspector.scrollTop += box.top - bounds.top - (bounds.height - box.height)/2;
                }
            } else {
                const toolbar = document.querySelector('.ed-studio-bar');
                const inset = bar.contains(target) || toolbar?.contains(target) ? 0 :
                    Math.max(bar.getBoundingClientRect().bottom, toolbar?.getBoundingClientRect().bottom || 0);
                if (box.top < inset+6 || box.bottom > panel.clientHeight-12) {
                    target.scrollIntoView({block:'center', inline:'nearest', behavior:'instant'});
                }
            }
            body.scrollTop = 0;
            position();
            if (!reduced.matches && index !== previousIndex) {
                const easing = 'cubic-bezier(.2,.8,.25,1)';
                q('[aria-live]').animate([{opacity:.15,transform:'translateX(' + (direction*12) + 'px)'},{opacity:1,transform:'none'}],{duration:280,easing});
                light.animate([{outlineOffset:'6px',outlineColor:'transparent'},{outlineOffset:'2px',outlineColor:'#fff8'},{outlineOffset:'0px',outlineColor:'transparent'}],{duration:540,easing});
            }
            previousIndex = index;
            if (!panel.contains(document.activeElement) || document.activeElement === panel || back.hidden) {
                next.focus({preventScroll:true});
            }
        }
        const resize = () => {
            cancelAnimationFrame(frame);
            frame = requestAnimationFrame(display);
        };
        const observer = new ResizeObserver(position);
        q('[data-skip]').onclick = () => panel.close();
        back.onclick = () => { if (index) { direction = -1; index--; display(); } };
        next.onclick = () => {
            if (index === steps.length - 1) return panel.close();
            direction = 1;
            index++;
            display();
        };
        panel.onkeydown = event => {
            panel.classList.add('tour-keyboard');
            event.stopPropagation();
            if (event.target === jumpTo) return;
            if (event.key === 'ArrowLeft') back.click();
            if (event.key === 'ArrowRight') next.click();
        };
        panel.onpointerdown = () => panel.classList.remove('tour-keyboard');
        panel.onclose = () => {
            window.removeEventListener('resize', resize);
            cancelAnimationFrame(frame);
            observer.disconnect();
            if (originalTab && !originalTab.classList.contains('is-active')) originalTab.click();
            if (adsSlotsDetails) adsSlotsDetails.open = wasAdsSlotsOpen;
            if (inspector) {
                inspector.classList.toggle('is-mobile-open', wasOpen);
                inspector.scrollTop = previousScroll;
            }
            document.documentElement.classList.remove('tour-open');
            panel.remove();
            window.scrollTo({top:original,behavior:'instant'});
            mark(page).catch(() => window.nrToast('Could not save tour progress.'));
        };
        document.body.append(panel);
        document.documentElement.classList.add('tour-open');
        panel.showModal();
        display();
        observer.observe(body);
        observer.observe(document.querySelector('.nr-main'));
        window.addEventListener('resize', resize);
        requestAnimationFrame(() => panel.classList.add('tour-ready'));
    }
    const start = document.querySelector('[data-guide-start]');
    if (start && guides[page]) {
        start.hidden = false;
        start.onclick = showGuide;
    }
    if (document.body.dataset.tour === 'yes') {
        const begin = () => {
            const other = document.querySelector('dialog[open]');
            if (other) other.addEventListener('close', begin, {once:true});
            else showGuide();
        };
        requestAnimationFrame(begin);
    }
    document.addEventListener('click', async (e) => {
        if (!e.target.closest || !e.target.closest('[data-tours-reset]')) return;
        try {
            await mark('reset');
            showGuide();
        } catch {
            window.nrToast('Could not reset page tours.');
        }
    });
})();
