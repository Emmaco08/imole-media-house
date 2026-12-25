// Fetch current campaigns independently of the cached news page. Only selected
// creatives enter the document, so hidden banners never run scripts or count views.
(() => {
    const slots = [...document.querySelectorAll('[data-placement]')];
    if (!slots.length) return;
    const url = '/api/placements?slots=' + slots.map(s => s.dataset.placement).join(',');
    const dialog = document.getElementById('sponsor-dialog');
    const seen = new Set();
    const impressions = 'IntersectionObserver' in window && new IntersectionObserver(entries => {
        for (const entry of entries) {
            const id = entry.target.dataset.adId;
            if (!entry.isIntersecting || entry.intersectionRatio < .35 || !id || seen.has(id)) continue;
            seen.add(id);
            const key = 'psg-imp-' + id;
            try {
                if (sessionStorage.getItem(key)) continue;
                sessionStorage.setItem(key, '1');
            } catch {}
            const path = '/api/ads/' + encodeURIComponent(id) + '/impression';
            if (!navigator.sendBeacon?.(path)) fetch(path, {method:'POST',keepalive:true}).catch(() => {});
        }
    }, {threshold:.35});

    // Keep a tab-local history of campaign IDs only. Give every campaign a turn
    // before repeating one, using weighted random order within a fresh round.
    function historyFor(position) {
        try {
            const ids = JSON.parse(sessionStorage.getItem('psg-turns-' + position));
            return Array.isArray(ids) ? ids : [];
        } catch { return []; }
    }
    function remember(position, ids) {
        try { sessionStorage.setItem('psg-turns-' + position, JSON.stringify(ids)); } catch {}
    }
    function alreadyShown(id) {
        try { return !!sessionStorage.getItem('psg-sponsored-' + id); } catch { return false; }
    }
    function select(position, pool, count, previous) {
        const recent = historyFor(position).filter(id => pool.some(ad => ad.id === id));
        const keep = previous.map(id => pool.find(ad => ad.id === id)).filter(Boolean).slice(0,count);
        const options = pool.filter(ad => !keep.includes(ad));
        for (const ad of options) {
            const weight = 1 + Math.min(10, Math.max(0,ad.priority)/10);
            ad.rank = -Math.log(1-Math.random()) / weight;
            // A new shuffled round must not open with the previous round's last ad.
            ad.round = !recent.includes(ad.id) ? 0 : ad.id === recent.at(-1) ? 2 : 1;
        }
        options.sort((a,b) => a.round-b.round || a.rank-b.rank);
        const next = options.slice(0, count-keep.length);
        if (next.length && position !== 'popup') {
            const history = recent.slice();
            for (const ad of next) {
                if (history.includes(ad.id)) history.length = 0;
                history.push(ad.id);
            }
            remember(position, history);
        }
        return keep.concat(next);
    }

    // Choose real paragraph boundaries. Don't split headings, lists, quotes or
    // the highlights box, or stack a placement against a related-story promo.
    function storyBreaks(anchor) {
        const body = anchor.closest('.bbc-article-body');
        if (!body) return [];
        const paragraphs = [...body.querySelectorAll(':scope > p.bbc-p')].filter(p => p.textContent.trim());
        const breaks = [];
        for (const [i, p] of paragraphs.slice(0,-1).entries()) {
            let next = p.nextElementSibling;
            if (next === anchor) next = next.nextElementSibling;
            if (next?.matches('.bbc-inline-related,.bbc-ad-band,.bbc-inline-figure')) continue;
            if (p.previousElementSibling?.matches('.bbc-ad-band--embedded')) continue;
            breaks.push({p, index:i+1, total:paragraphs.length});
        }
        return breaks;
    }
    function distribute(breaks, count) {
        if (!breaks.length || !count) return [];
        const n = breaks[0].total;
        // At least two paragraphs between ads. Work backwards to reserve space
        // for later breaks, then choose the closest one to each even division.
        const latest = [];
        for (let i=breaks.length-1; i>=0 && latest.length<count; i--) {
            if (!latest.length || latest[0]-breaks[i].index >= 2) latest.unshift(breaks[i].index);
        }
        const result = [];
        for (const [i, end] of latest.entries()) {
            const target = latest.length===1 ? Math.min(2,end) : n*(i+1)/(latest.length+1);
            const start = result.length ? result.at(-1).index+2 : 1;
            const choices = breaks.filter(b => b.index>=start && b.index<=end);
            result.push(choices.reduce((a,b) => Math.abs(b.index-target) <= Math.abs(a.index-target) ? b : a));
        }
        return result.map(b => b.p);
    }

    let states = [];
    let currentUrl = url;
    let lastData = null;

    function buildStates() {
        const freshSlots = [...document.querySelectorAll('[data-placement]')];
        if (!freshSlots.length) {
            states = [];
            return;
        }
        currentUrl = '/api/placements?slots=' + freshSlots.map(s => s.dataset.placement).join(',');
        states = freshSlots.map(slot => ({
            slot, position:slot.dataset.placement, selected:[], nodes:new Map(), failed:new Set(),
            breaks:slot.dataset.placement === 'article_inline' ? storyBreaks(slot) : null
        }));
    }
    buildStates();

    function remove(node) {
        const adEl = node.querySelector('[data-ad-id]');
        if (impressions && adEl) impressions.unobserve(adEl);
        node.remove();
    }
    function render(state, html) {
        if (state.html === html) return;
        const {slot,position,nodes,breaks} = state;
        const popup = position === 'popup';
        const source = document.createElement('template');
        source.innerHTML = html;
        const shell = source.content.querySelector('.bbc-ad-band');
        const pool = [];
        const images = new Set();
        if (shell) {
            const container = shell.querySelector('.bbc-ad-slides');
            for (const creative of [...container.children]) {
                const id = creative.dataset.adId;
                if (popup && dialog && !dialog.open && alreadyShown(id)) continue;
                const mobile = matchMedia('(max-width:719px)').matches && creative.querySelector('source')?.getAttribute('srcset');
                const desktop = creative.querySelector('img')?.getAttribute('src');
                if (state.failed.has(desktop)) continue;
                const img = mobile || desktop;
                if (img && images.has(img)) continue;
                if (img) images.add(img);
                creative.classList.add('active');
                pool.push({id, priority:Number(creative.dataset.priority)||0, creative});
            }
            container.replaceChildren();
        }
        const targets = breaks ? distribute(breaks,pool.length) : [slot];
        const chosen = select(position,pool,targets.length,state.selected);
        if (popup && dialog && dialog.open && chosen[0]?.id !== state.selected[0]) dialog.close();
        state.selected = chosen.map(ad => ad.id);
        state.html = html;
        for (const [id,node] of nodes) {
            if (state.selected.includes(id)) continue;
            remove(node);
            nodes.delete(id);
        }
        slot.querySelector(':scope > noscript')?.remove();
        chosen.forEach(({id,creative},i) => {
            const target = targets[i];
            let node = nodes.get(id);
            const signature = creative.outerHTML;
            if (node && node.campaignMarkup === signature) {
                if (breaks && target.nextElementSibling !== node) target.after(node);
                return;
            }
            if (node) remove(node);
            node = shell.cloneNode(true);
            node.campaignMarkup = signature;
            node.querySelector('.ad-wrapper').id = 'campaign-' + position + '-' + id;
            node.querySelector('.bbc-ad-slides').append(creative);
            nodes.set(id,node);
            if (breaks) target.after(node);
            else slot.append(node);
            // Only execute the selected, admin-authored HTML campaign.
            creative.querySelectorAll('.bbc-ad-slide--html script').forEach(old => {
                const script = document.createElement('script');
                for (const attr of old.attributes) script.setAttribute(attr.name,attr.value);
                script.text = old.text;
                old.replaceWith(script);
            });
            const image = creative.matches('a') && creative.querySelector('img');
            if (!image) {
                if (impressions) impressions.observe(creative);
                return;
            }
            const fit = () => {
                const vertical = image.naturalHeight > image.naturalWidth;
                creative.classList.toggle('story-banner',image.naturalWidth===1080 && image.naturalHeight===360);
                creative.classList.toggle('portrait-creative', vertical);
                if (vertical && !popup) creative.style.setProperty('--creative','url(' + JSON.stringify(image.currentSrc) + ')');
            };
            image.addEventListener('error', () => {
                if (!creative.isConnected) return;
                const mobile = creative.querySelector('source');
                if (mobile && mobile.media && matchMedia(mobile.media).matches) {
                    mobile.remove();
                    return;
                }
                state.failed.add(image.getAttribute('src'));
                state.html = null;
                render(state, html);
            });
            image.addEventListener('load', fit);
            if (image.complete) fit();
        });
    }

    let pending;
    let lastFetchedAt = 0;
    const MIN_REFETCH_MS = 300000; // 5 min minimum between visibility refreshes

    function refresh(force = false) {
        if (!states.length) return Promise.resolve(false);
        if (pending) return pending;
        if (!force && lastFetchedAt && (Date.now() - lastFetchedAt) < MIN_REFETCH_MS) {
            return Promise.resolve(true);
        }
        pending = fetch(currentUrl,{cache:'no-store'}).then(r => {
            if (!r.ok) throw Error();
            return r.json();
        }).then(data => {
            lastFetchedAt = Date.now();
            lastData = data || {};
            states.forEach(state => render(state, lastData[state.position] || ''));
            return true;
        }).catch(() => false).finally(() => { pending = null; });
        return pending;
    }

    window.imoleInitPlacements = function () {
        // Re-mount placements inside freshly swapped #content (zero extra network calls when already fetched)
        const prevMap = new Map(states.map(s => [s.slot, s]));
        const freshSlots = [...document.querySelectorAll('[data-placement]')];
        if (!freshSlots.length) {
            states = [];
            return;
        }
        currentUrl = '/api/placements?slots=' + freshSlots.map(s => s.dataset.placement).join(',');
        states = freshSlots.map(slot => {
            const existing = prevMap.get(slot);
            if (existing && slot.isConnected) return existing;
            return {
                slot, position: slot.dataset.placement, selected: [], nodes: new Map(), failed: new Set(),
                breaks: slot.dataset.placement === 'article_inline' ? storyBreaks(slot) : null,
            };
        });
        if (lastData) {
            states.forEach(state => {
                if (!state.html && Object.prototype.hasOwnProperty.call(lastData, state.position)) {
                    render(state, lastData[state.position] || '');
                }
            });
            const missing = states.some(s => !Object.prototype.hasOwnProperty.call(lastData, s.position));
            if (missing) refresh(true);
        } else {
            refresh(true);
        }
    };

    refresh(true);
    window.addEventListener('storage', e => {
        if (e.key === 'psg-campaign-refresh') {
            if (pending) pending.then(() => refresh(true));
            else refresh(true);
        }
    });
    window.addEventListener('pageshow', event => { if (event.persisted) refresh(false); });
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(false); });

    if (!dialog) return;
    dialog.addEventListener('close', () => { window.newsletterResumeAt = Date.now() + 10000; });
    dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); });
    setTimeout(async () => {
        const state = states.find(s => s.position === 'popup');
        if (pending) await pending;
        if (!state?.selected.length || document.hidden || window.newsletterShown || document.body.classList.contains('reading') ||
            document.querySelector('dialog[open], .bbc-drawer.is-open, .bbc-cmd-overlay.is-open, :focus:is(input,textarea), .is-playing')) return;
        const id = state?.selected[0];
        if (!id || alreadyShown(id)) return;
        dialog.showModal();
        try { sessionStorage.setItem('psg-sponsored-' + id, '1'); } catch {}
    }, 12000);
})();
