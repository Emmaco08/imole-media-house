(() => {
    const get = id => document.getElementById(id);
    const studio = get('flyer-studio'), form = get('campaign-create');
    const getSlots = () => [...studio.querySelectorAll('#flyer-slots [data-slot]')];
    const matches = get('flyer-matches'), size = get('flyer-size'), layout = get('flyer-layout');
    const preview = get('flyer-result'), status = get('flyer-status'), actions = get('flyer-actions');
    const build = get('flyer-build'), save = get('flyer-save'), output = get('flyer-output');
    const position = form.elements.position;
    // Campaign forms redirect here after a write. Ask other open tabs to recheck.
    try { localStorage.setItem('psg-campaign-refresh', String(Date.now())); } catch {}
    let placementChosen = false, scanId = 0;
    let source, result, objectURL, revision = 0;

    function clearPreview() {
        revision++;
        actions.hidden = true;
        result = null;
        build.disabled = false;
        if (objectURL) URL.revokeObjectURL(objectURL);
        preview.hidden = true;
        get('flyer-empty').hidden = false;
        status.textContent = 'Generate a preview to see the new design.';
    }
    function show(blob) {
        if (objectURL) URL.revokeObjectURL(objectURL);
        objectURL = URL.createObjectURL(blob);
        preview.src = objectURL;
        preview.hidden = false;
        get('flyer-empty').hidden = true;
    }
    const layers = window.flyerLayers(send, () => {
        clearPreview();
        if (source) show(source);
    });
    const story = window.automaticBanner(send, clearPreview, () => {
        if (source && layout.value === 'story' && !build.disabled) build.click();
    });
    function syncLayout() {
        const automatic = layout.value === 'story';
        get('story-tools').hidden = !automatic;
        get('story-quick').hidden = !automatic || get('story-editor').hidden;
        get('remix-tools').hidden = layout.value !== 'layers';
        get('flyer-copy').hidden = layout.value !== 'poster';
        output.disabled = automatic;
        if (automatic) {
            size.value = '1080x360';
            output.value = 'gif';
        }
    }
    syncLayout();
    function recommend(image, updateList = true) {
        const wide = layout.value === 'story';
        const ratio = wide ? 3 : image.naturalWidth / image.naturalHeight;
        const score = button => {
            const [w,h] = button.dataset.size.split('x').map(Number);
            // Prefer less crowded rotations.
            const live = Number(button.dataset.count);
            return Math.abs(Math.log(ratio*h/w)) + Math.min(1, live*.05);
        };
        const best = getSlots().sort((a,b) => score(a)-score(b)).slice(0,3);
        if (!updateList) return best[0];
        matches.querySelector('p').textContent = (wide ? '1080 × 360' : image.naturalWidth + ' × ' + image.naturalHeight) +
            (wide ? ' · Ranked by banner shape and current campaigns.' :
                ' · Ranked by shape and live campaigns. Choose a placement to set the ad size.');
        matches.querySelector('div').replaceChildren(...best.map(node => node.cloneNode(true)));
        matches.hidden = false;
        return best[0];
    }
    function choose(button, automatic = false) {
        if (!button) return;
        if (!automatic) placementChosen = true;
        position.value = button.dataset.slot;
        if (layout.value !== 'story') size.value = button.dataset.size;
        studio.querySelectorAll('[data-slot]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.slot === position.value)));
        if (layout.value === 'story' && (result || build.disabled)) return;
        clearPreview();
        if (source) show(source);
        status.textContent = 'Selected ' + button.querySelector('b').textContent + '. Generate a preview, then apply it below.';
    }
    studio.addEventListener('click', e => choose(e.target.closest('[data-slot]')));
    position.onchange = () => choose(getSlots().find(b => b.dataset.slot === position.value));
    window.prepareFlyer = file => {
        if (!file) return;
        clearPreview();
        scanId++;
        studio.classList.remove('scanning');
        story.reset();
        source = file;
        get('flyer-compare').hidden = true;
        matches.hidden = true;
        if (file.size > 4000000) {
            status.textContent = 'Choose a file smaller than 4 MB.';
            source = null;
            return;
        }
        get('flyer-compare').hidden = false;
        if (layout.value === 'layers') layers.detect(file);
        preview.onload = () => {
            preview.onload = null;
            const best = recommend(preview);
            const selected = placementChosen || layout.value === 'story' ? getSlots().find(b => b.dataset.slot === position.value) : best;
            choose(selected, true);
            if (layout.value === 'story') createAutomaticBanner();
        };
        preview.onerror = () => { status.textContent = 'This file could not be displayed.'; };
        show(file);
    };
    get('flyer-source').onchange = e => window.prepareFlyer(e.target.files[0]);
    const full = get('story-full');
    get('flyer-enlarge').onclick = () => {
        full.querySelector('img').src = objectURL;
        full.showModal();
    };
    let compareUrl;
    get('flyer-compare').onclick = () => {
        if (!source) return;
        compareUrl = URL.createObjectURL(source);
        full.querySelector('img').src = compareUrl;
        full.showModal();
    };
    full.onclose = () => {
        if (compareUrl) URL.revokeObjectURL(compareUrl);
        compareUrl = null;
        full.querySelector('img').removeAttribute('src');
    };
    full.querySelector('button').onclick = () => full.close();
    const raw = get('ad-live-preview-img'), pick = get('recommend-slot');
    raw.onload = () => {
        const best = recommend(raw, !source);
        pick.textContent = 'Use recommended placement · ' + best.querySelector('b').textContent;
        pick.hidden = false;
        pick.onclick = () => choose(best);
    };
    raw.onerror = () => pick.hidden = true;
    studio.querySelectorAll('.flyer-settings > label select, .flyer-pair select, #flyer-copy input').forEach(el => el.addEventListener('input', () => {
        if (el === size && layout.value === 'story' && size.value !== '1080x360') layout.value = 'fit';
        if (el === layout && layout.value === 'layers' && source) layers.detect(source);
        if (layout.value !== 'story') {
            studio.classList.remove('scanning');
            get('story-check').hidden = true;
        }
        syncLayout();
        clearPreview();
        if (source) {
            preview.onload = () => { preview.onload=null; recommend(preview); };
            show(source);
        }
        if (source && layout.value === 'story') createAutomaticBanner();
        const [w,h] = size.value.split('x').map(Number);
        if (layout.value === 'fit' && w/h > 2) {
            status.textContent = 'For a tall flyer, choose “Add headline” to make the offer readable in a wide banner.';
        }
    }));
    async function send(url, data) {
        data.append('csrf_token', form.elements.csrf_token.value);
        const response = await fetch(url, {method:'POST',body:data});
        if (!response.ok) {
            const body = await response.json().catch(() => ({}));
            throw Error(body.error || 'Could not process this flyer. Check its size and try again.');
        }
        return response;
    }
    async function createAutomaticBanner(force = false) {
        const file = source;
        if (!file) return;
        status.textContent = 'Reading the original flyer…';
        const id = ++scanId;
        if (force) clearPreview();
        build.disabled = true;
        studio.classList.add('scanning');
        const ok = await story.scan(file, force);
        if (id !== scanId) return;
        studio.classList.remove('scanning');
        if (file !== source || layout.value !== 'story') return;
        build.disabled = false;
        if (ok) build.click();
        else status.textContent = 'Review the details before generating your banner.';
    }
    const rescanBtn = get('story-rescan');
    if (rescanBtn) rescanBtn.onclick = () => createAutomaticBanner(true);
    const shuffleBtn = get('story-shuffle'), previewShuffleBtn = get('flyer-shuffle');
    if (shuffleBtn) shuffleBtn.onclick = () => story.shuffle && story.shuffle();
    if (previewShuffleBtn) previewShuffleBtn.onclick = () => story.shuffle && story.shuffle();
    build.onclick = async () => {
        if (!source) {
            status.textContent = 'Choose an original flyer first.';
            get('flyer-source').focus();
            return;
        }
        clearPreview();
        const token = revision;
        build.disabled = true;
        status.textContent = 'Preparing artwork…';
        const data = new FormData();
        if (layout.value === 'story') {
            data.append('story', JSON.stringify(story.read()));
        }
        if (layout.value === 'layers') {
            const regions = layers.read();
            if (regions.length < 2 || (output.value === 'gif' && regions.every(r => r.effect === 'still'))) {
                build.disabled = false;
                status.textContent = 'Select at least two regions and choose motion for an animated GIF.';
                get('remix-tools').scrollIntoView({block:'center'});
                return;
            }
            data.append('layers', JSON.stringify(regions));
        }
        data.append('file', (layout.value === 'story' && story.artwork()) || source);
        for (const key of ['size','layout','headline','cta','output']) data.append(key,get('flyer-'+key).value);
        try {
            const response = await send(studio.dataset.render, data);
            const blob = await response.blob();
            if (token !== revision) return;
            if (!blob.type.startsWith('image/')) throw Error('Sign in again to create artwork.');
            result = blob;
            show(result);
            actions.hidden = false;
            get('flyer-replay').hidden = output.value !== 'gif';
            if (previewShuffleBtn) previewShuffleBtn.hidden = layout.value !== 'story';
            save.href = objectURL;
            save.download = 'campaign-' + size.value + '.' + output.value;
            const styleSuffix = (layout.value === 'story' && story.meta && story.meta().design_label)
                ? ' · ' + story.meta().design_label : '';
            status.textContent = size.value.replace('x',' × ') + ' · ' + output.value.toUpperCase() + styleSuffix +
                ' · ' + Math.ceil(blob.size/1024) + ' KB. Download or add to your campaign.';
        } catch (err) {
            if (token === revision) status.textContent = err.message;
        } finally {
            if (token === revision) build.disabled = false;
        }
    };
    get('flyer-replay').onclick = () => { show(result); save.href = objectURL; };
    actions.querySelectorAll('[data-apply]').forEach(btn => btn.onclick = async () => {
        const token = revision;
        const mobile = btn.dataset.apply === 'mobile';
        const data = new FormData();
        data.append('file',result,save.download);
        data.append('purpose','advertisement');
        status.textContent = 'Saving artwork…';
        actions.querySelectorAll('button').forEach(b => b.disabled = true);
        try {
            const saved = await (await send(studio.dataset.upload,data)).json();
            if (token !== revision) return;
            if (!saved.success || !saved.media?.url) throw Error(saved.error || 'Could not save the artwork.');
            get(mobile ? 'ad-mobile-url' : 'ad-image-url').value = saved.media.url;
            if (form.elements.ad_type.value === 'html' || (!mobile && result.type === 'image/gif')) form.querySelector('[value=image]').click();
            if (!mobile) window.previewAdImg(saved.media.url);
            const filled = [];
            if (!mobile && layout.value === 'story' && story.meta) {
                const info = story.meta();
                if (form.elements.title && !form.elements.title.value.trim() && info.campaign_title) {
                    form.elements.title.value = info.campaign_title;
                    filled.push('title');
                }
                if (form.elements.link_url && !form.elements.link_url.value.trim() && info.campaign_url && /^https?:\/\//i.test(info.campaign_url)) {
                    form.elements.link_url.value = info.campaign_url;
                    filled.push('link');
                }
            }
            const extra = filled.length ? ' Campaign ' + filled.join(' & ') + ' auto-filled.' : '';
            status.textContent = (mobile ? 'Mobile' : 'Main') + ' artwork applied.' + extra + ' Complete the campaign below to publish.';
        } catch (err) {
            status.textContent = err.message;
        } finally {
            actions.querySelectorAll('button').forEach(b => b.disabled = false);
        }
    });
})();
