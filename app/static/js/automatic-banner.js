// Smart Multi-Pass OCR + AI Flyer Director for Automatic Banner (1080 x 360).
window.automaticBanner = function (send, invalidate, onRebuild) {
    const get = id => document.getElementById(id);
    const editor = get('story-editor'), progress = get('story-progress');
    const badge = get('story-mode-badge'), aiToggle = get('story-ai-toggle');
    const rescanBtn = get('story-rescan'), designSelect = get('story-design'), focusSelect = get('story-focus');
    const swatchesEl = get('story-swatches');
    const list = get('story-scenes'), colors = [...editor.querySelectorAll('[type=color]')];
    const edges = [...editor.querySelectorAll('[type=number]')];
    const single = ['brand', 'action', 'site'];
    const DESIGN_IDS = [
        'editorial_split',
        'mirror_stage',
        'cinematic_spotlight',
        'swiss_magazine',
        'angled_editorial',
        'bento_cards',
    ];
    const DESIGN_LABELS = {
        editorial_split: 'Editorial',
        mirror_stage: 'Mirror Asymmetric',
        cinematic_spotlight: 'Cinematic Spotlight',
        swiss_magazine: 'Swiss Grid Magazine',
        angled_editorial: 'Diagonal Kinetic',
        bento_cards: 'Modern Studio Bento',
    };
    const quick = get('story-quick'), options = get('story-options'), photo = get('story-photo');
    let suggestedDesign, alternateBox, photoUrl;
    function selectVisual(mode) {
        focusSelect.value = mode;
        focusSelect.dispatchEvent(new Event('input', {bubbles:true}));
    }
    function updateButtons() {
        for (const btn of options.children)
            btn.setAttribute('aria-pressed', String(btn.dataset.mode === focusSelect.value));
    }
    function artworkOptions() {
        options.replaceChildren();
        for (const [mode,name,box] of [
            ['subject','Focus',detectedSubjectBox], ['alternate','Alternative',alternateBox],
            ['logo','Logo',detectedLogoBox], ['full','Original',[0,0,1,1]],
            ['photo',photoUrl ? 'Replace' : 'Add photo',[0,0,1,1]]
        ]) {
            if (!box) continue;
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.dataset.mode = mode;
            const thumb = document.createElement('canvas');
            thumb.width = 160;
            thumb.height = 100;
            const ctx = thumb.getContext('2d');
            if (mode === 'photo' && !photoUrl) {
                ctx.font = '46px sans-serif';
                ctx.fillText('+',66,65);
            } else {
                const img = new Image();
                img.onload = () => {
                    const [x,y,r,b] = box;
                    const w = img.width*(r-x), h = img.height*(b-y);
                    const k = Math.min(160/w,100/h);
                    ctx.drawImage(img,x*img.width,y*img.height,w,h,(160-w*k)/2,(100-h*k)/2,w*k,h*k);
                };
                img.src = mode === 'photo' ? photoUrl : original;
            }
            btn.append(thumb,name);
            btn.onclick = () => {
                if (mode === 'photo' && (!photoUrl || focusSelect.value === mode)) photo.click();
                else selectVisual(mode);
            };
            options.append(btn);
        }
        updateButtons();
    }
    photo.onchange = () => {
        const file = photo.files[0];
        if (!file) return;
        if (photoUrl) URL.revokeObjectURL(photoUrl);
        photoUrl = URL.createObjectURL(file);
        focusSelect.querySelector('[value=photo]').disabled = false;
        artworkOptions();
        selectVisual('photo');
    };
    function reveal(id) {
        const target = get(id);
        target.closest('details').open = true;
        target.scrollIntoView({block:'center'});
    }
    get('story-edit-crop').onclick = () => reveal('story-original');
    get('story-edit-inks').onclick = () => reveal('story-palette');
    let token = 0, worker, loading, original, ready, lastMeta = {};
    let currentDesign = 'editorial_split', variationCounter = 0;
    let detectedSubjectBox = [0.05, 0.05, 0.95, 0.62], detectedLogoBox = null, visualMode = 'subject';

    const byLine = text => text.split('\n').map(line => line.trim()).filter(Boolean);
    function addScene(title = '', items = []) {
        const row = document.createElement('section');
        row.innerHTML = '<label>Heading<input class="nr-input" maxlength="80"></label>' +
            '<label>Details<textarea class="nr-input" rows="4"></textarea></label>' +
            '<button type="button">Remove scene</button>';
        row.querySelector('input').value = title;
        row.querySelector('textarea').value = items.join('\n');
        row.querySelector('button').onclick = () => { row.remove(); invalidate(); };
        list.append(row);
    }

    get('story-add').onclick = () => {
        addScene();
        list.lastChild.querySelector('input').focus();
        invalidate();
    };

    function setCropBox(box) {
        if (!Array.isArray(box) || box.length !== 4) return;
        edges.forEach((input, i) => {
            if (box[i] != null) input.value = (Number(box[i]) * 100).toFixed(1);
        });
        drawCrop();
    }

    function drawCrop() {
        updateButtons();
        const [x, y, r, b] = edges.map(el => Number(el.value));
        Object.assign(get('story-original').querySelector('span').style,
            { left: x + '%', top: y + '%', width: Math.max(0, r - x) + '%', height: Math.max(0, b - y) + '%' });
    }

    // Keep the percentage fields as the accessible equivalent of drawing a crop.
    const surface = get('story-original');
    let origin;
    function point(event) {
        const rect = surface.getBoundingClientRect();
        return [(event.clientX-rect.left)/rect.width,(event.clientY-rect.top)/rect.height]
            .map(value => Math.min(1,Math.max(0,value)));
    }
    surface.onpointerdown = e => {
        if (!e.isPrimary || e.button !== 0) return;
        origin = point(e);
        surface.setPointerCapture(e.pointerId);
    };
    surface.onpointermove = e => {
        if (!origin || !surface.hasPointerCapture(e.pointerId)) return;
        const [x,y] = point(e);
        const [ox,oy] = origin;
        const box = [Math.min(ox,x), Math.min(oy,y), Math.max(ox,x), Math.max(oy,y)];
        if (box[2]-box[0]<.025 || box[3]-box[1]<.025) return;
        setCropBox(box);
        visualMode = 'subject';
        focusSelect.value = 'custom';
        invalidate();
    };
    surface.onlostpointercapture = () => {
        if (origin && ready && focusSelect.value === 'custom') onRebuild();
        origin = null;
    };
    get('story-reset-crop').onclick = () => {
        selectVisual('subject');
    };

    function applyPalette(pal, triggerRebuild = false) {
        if (!Array.isArray(pal) || pal.length !== 3) return;
        colors.forEach((input, i) => { if (pal[i]) input.value = pal[i]; });
        syncActiveSwatch();
        invalidate();
        if (triggerRebuild && onRebuild) onRebuild();
    }

    function syncActiveSwatch() {
        if (!swatchesEl) return;
        const activeKey = colors.map(i => (i.value || '').toLowerCase()).join(',');
        document.querySelectorAll('#story-swatches [data-palette], #story-inks [data-palette]').forEach(btn => {
            btn.setAttribute('aria-pressed', String(btn.dataset.palette === activeKey));
        });
    }

    function renderSwatches(brandPalette, presets) {
        if (!swatchesEl) return;
        const listItems = [];
        const seen = new Set();
        const pushUnique = (item, isFlyer) => {
            if (!item || !Array.isArray(item.palette) || item.palette.length !== 3) return;
            const key = item.palette.map(c => c.toLowerCase()).join(',');
            if (seen.has(key)) return;
            seen.add(key);
            listItems.push({ ...item, isFlyer: Boolean(isFlyer) });
        };
        (presets || []).forEach(p => {
            const isFlyer = Boolean(p && typeof p.id === 'string' && p.id.startsWith('flyer_'));
            if (isFlyer) pushUnique(p, true);
        });
        if (Array.isArray(brandPalette) && brandPalette.length === 3) {
            pushUnique({ id: 'flyer_match', name: 'Flyer Multi-Color', palette: brandPalette }, true);
        }
        (presets || []).forEach(p => {
            const isFlyer = Boolean(p && typeof p.id === 'string' && p.id.startsWith('flyer_'));
            if (!isFlyer) pushUnique(p, false);
        });
        swatchesEl.replaceChildren();
        const inks = get('story-inks');
        inks.replaceChildren();
        listItems.forEach(item => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = item.isFlyer ? 'story-swatch story-swatch--flyer' : 'story-swatch';
            btn.dataset.palette = item.palette.map(c => c.toLowerCase()).join(',');
            btn.title = item.name;
            const dots = item.palette.map(c => `<i style="background:${c}"></i>`).join('');
            btn.innerHTML = `<span class="story-swatch-dots">${dots}</span><span>${item.name}</span>`;
            btn.onclick = () => applyPalette(item.palette, true);
            swatchesEl.append(btn);
            if (item.isFlyer && inks.children.length < 4) {
                const option = btn.cloneNode(true);
                option.setAttribute('aria-label',item.name);
                option.lastChild.remove();
                option.onclick = btn.onclick;
                inks.append(option);
            }
        });
        syncActiveSwatch();
    }

    editor.addEventListener('input', e => {
        if (['story-motion','story-timing'].includes(e.target.id)) {
            invalidate();
            if (ready && onRebuild) onRebuild();
            return;
        }
        if (e.target === designSelect) {
            if (badge) badge.textContent = badge.textContent.split(' · ')[0];
            if (designSelect.value !== 'auto') {
                currentDesign = designSelect.value;
            }
            invalidate();
            if (ready && onRebuild) onRebuild();
            return;
        }
        if (e.target === focusSelect) {
            const mode = focusSelect.value;
            if (mode === 'alternate') {
                visualMode = 'subject';
                setCropBox(alternateBox);
            } else if (mode === 'photo') {
                visualMode = 'subject';
                setCropBox([0,0,1,1]);
            } else if (mode === 'logo') {
                visualMode = 'logo';
                setCropBox(detectedLogoBox);
            } else if (mode === 'full') {
                visualMode = 'subject';
                setCropBox([0, 0, 1, 1]);
            } else {
                visualMode = 'subject';
                setCropBox(detectedSubjectBox);
            }
            invalidate();
            if (ready && onRebuild) onRebuild();
            return;
        }
        if (e.target && e.target.type === 'color') syncActiveSwatch();
        if (edges.includes(e.target) && focusSelect) {
            visualMode = 'subject';
            focusSelect.value = 'custom';
        }
        drawCrop();
        invalidate();
    });

    function populate(data) {
        single.forEach(key => { get('story-' + key).value = data[key] || ''; });
        get('story-phones').value = (data.phones || []).join('\n');
        const uncertain = data.uncertain || [];
        const check = get('story-check');
        const questionable = uncertain.filter(line => /\d{4}|www\.|\S+@\S+\.\w+|website|contact number/i.test(line));
        check.hidden = !questionable.length;
        check.querySelector('p').textContent = questionable.join(' · ');
        get('story-review').onclick = () => {
            get('story-contacts').open = true;
            get('story-site').focus();
        };
        get('story-uncertain').textContent = uncertain.length
            ? 'Check these uncertain fragments against the original — ' + uncertain.join(' · ')
            : '';
        get('story-raw').textContent = (data.original || []).join('\n') || 'No text found.';
        list.replaceChildren();
        (data.pages || []).forEach(scene => addScene(scene.title, scene.items));
        colors.forEach((input, i) => { if (data.palette && data.palette[i]) input.value = data.palette[i]; });

        detectedSubjectBox = (Array.isArray(data.hero) && data.hero.length === 4) ? data.hero : [0.05, 0.05, 0.95, 0.62];
        detectedLogoBox = (Array.isArray(data.logo_box) && data.logo_box.length === 4) ? data.logo_box : null;
        visualMode = data.visual_mode === 'logo' ? 'logo' : 'subject';
        if (focusSelect) focusSelect.value = visualMode === 'logo' ? 'logo' : 'subject';
        focusSelect.querySelector('[value=logo]').disabled = !detectedLogoBox;
        setCropBox(visualMode === 'logo' && detectedLogoBox ? detectedLogoBox : detectedSubjectBox);

        alternateBox = data.alternate_box || null;
        focusSelect.querySelector('[value=alternate]').disabled = !alternateBox;
        artworkOptions();
        quick.hidden = false;
        suggestedDesign = DESIGN_IDS.includes(data.design) ? data.design : DESIGN_IDS[0];
        currentDesign = suggestedDesign;
        if (designSelect) designSelect.value = currentDesign;

        renderSwatches(data.brand_palette || data.palette, data.palette_presets || []);

        lastMeta = {
            brand: data.brand || '',
            site: data.site || '',
            phones: data.phones || [],
            design: currentDesign,
            visual_mode: visualMode,
            campaign_title: data.campaign_title || '',
            campaign_url: data.campaign_url || '',
            reader_mode: data.reader_mode || 'ocr_smart',
            reader_note: data.reader_note || '',
        };
        if (badge) {
            const labels = {
                vision_ai: 'AI Vision + OCR',
                ai_director: 'Smart AI + Multi-Pass OCR',
                ocr_smart: 'Multi-Pass OCR',
            };
            badge.textContent = labels[lastMeta.reader_mode] || 'Smart Read';
            badge.hidden = false;
        }
        editor.hidden = false;
    }

    function shuffle() {
        if (!ready) return;
        const currIdx = Math.max(0, DESIGN_IDS.indexOf(currentDesign));
        const nextDesign = DESIGN_IDS[(currIdx + 1) % DESIGN_IDS.length];
        currentDesign = nextDesign;
        variationCounter++;
        if (designSelect) designSelect.value = currentDesign;
        lastMeta.design = currentDesign;

        if (badge) {
            const modeLabel = badge.textContent.split(' · ')[0] || 'Smart Read';
            badge.textContent = modeLabel;
            badge.hidden = false;
        }
        invalidate();
        if (onRebuild) onRebuild();
    }

    function read() {
        let design = designSelect ? designSelect.value : currentDesign;
        currentDesign = design === 'auto' ? suggestedDesign : design;
        return {
            ...Object.fromEntries(single.map(key => [key, get('story-' + key).value])),
            phones: byLine(get('story-phones').value),
            palette: colors.map(input => input.value),
            hero: edges.map(input => Number(input.value) / 100),
            visual_mode: visualMode,
            logo_box: focusSelect.value === 'photo' ? null : detectedLogoBox,
            design: currentDesign,
            transition: get('story-motion').value,
            timing: get('story-timing').value,
            variation: variationCounter,
            pages: [...list.children].map(row => ({
                title: row.querySelector('input').value,
                items: byLine(row.querySelector('textarea').value),
            })),
        };
    }

    function meta() {
        const site = get('story-site').value.trim();
        const phones = byLine(get('story-phones').value);
        const brand = get('story-brand').value.trim();
        let url = '';
        if (/^(?:https?:\/\/)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?:[/?#][^\s]*)?$/i.test(site)) {
            url = /^https?:\/\//i.test(site) ? site : 'https://' + site;
        } else if (!site && phones.length) {
            const digits = phones[0].replace(/\D/g,'').replace(/^0(?=[789]\d{9}$)/,'234');
            if (/^\d{10,15}$/.test(digits)) url = 'https://wa.me/' + digits;
        }
        const title = brand !== lastMeta.brand ? brand : lastMeta.campaign_title;
        return { ...lastMeta, campaign_url:url, campaign_title:title, brand, site, phones, design: currentDesign, design_label: DESIGN_LABELS[currentDesign] || 'Editorial Luxe' };
    }

    // --- Multi-Pass Canvas Preprocessing for Flyers ---
    function computeLuminance(rgba, w, h) {
        const n = w * h;
        const lum = new Uint8Array(n);
        const hist = new Uint32Array(256);
        let darkCount = 0;
        let saturatedCount = 0;
        for (let i = 0, p = 0; i < n; i++, p += 4) {
            const r = rgba[p], g = rgba[p + 1], b = rgba[p + 2];
            const y = (77 * r + 150 * g + 29 * b) >> 8;
            lum[i] = y;
            hist[y]++;
            if (y < 120) darkCount++;
            const hi = r > g ? (r > b ? r : b) : (g > b ? g : b);
            const lo = r < g ? (r < b ? r : b) : (g < b ? g : b);
            if (hi - lo > 65) saturatedCount++;
        }
        // 2nd and 98th percentiles for robust contrast normalization
        let acc = 0, p2 = 0, p98 = 255;
        const loTarget = n * 0.02, hiTarget = n * 0.98;
        for (let v = 0; v < 256; v++) {
            acc += hist[v];
            if (acc >= loTarget && p2 === 0) p2 = v;
            if (acc >= hiTarget) { p98 = v; break; }
        }
        if (p98 <= p2 + 12) { p2 = 0; p98 = 255; }
        return { lum, p2, p98, darkRatio: darkCount / n, satRatio: saturatedCount / n };
    }

    function buildPolarityCanvas(lum, w, h, p2, p98, invert) {
        const out = document.createElement('canvas');
        out.width = w;
        out.height = h;
        const ctx = out.getContext('2d');
        const imgData = ctx.createImageData(w, h);
        const dst = imgData.data;
        const n = w * h;
        const span = Math.max(16, p98 - p2);
        const norm = new Uint8Array(n);

        for (let i = 0; i < n; i++) {
            let v = ((lum[i] - p2) * 255) / span;
            if (v < 0) v = 0;
            else if (v > 255) v = 255;
            if (invert) {
                v = 255 - v;
                // Tone curve lifts mid-tone colored panels (red/blue/green CTA buttons) toward clean white
                // while keeping white/gold/yellow text razor-dark for Tesseract LSTM.
                if (v > 118) v = Math.min(255, 118 + (v - 118) * 1.75);
                else v = v * 0.82;
            } else {
                // Mild S-curve for dark-on-light text crispness
                v = 128 + (v - 128) * 1.24;
            }
            norm[i] = v < 0 ? 0 : (v > 255 ? 255 : v);
        }

        // Fast 3x3 unsharp enhancement to sharpen small phone digits and fine print
        for (let y = 0; y < h; y++) {
            const row = y * w;
            const up = y > 0 ? row - w : row;
            const dn = y < h - 1 ? row + w : row;
            for (let x = 0; x < w; x++) {
                const idx = row + x;
                const lt = x > 0 ? idx - 1 : idx;
                const rt = x < w - 1 ? idx + 1 : idx;
                const c = norm[idx];
                const avg = (norm[up + x] + norm[dn + x] + norm[lt] + norm[rt]) * 0.25;
                let s = c + (c - avg) * 0.6;
                if (s < 0) s = 0;
                else if (s > 255) s = 255;
                const p = idx << 2;
                dst[p] = dst[p + 1] = dst[p + 2] = s;
                dst[p + 3] = 255;
            }
        }
        ctx.putImageData(imgData, 0, 0);
        return out;
    }

    function buildAdaptiveCanvas(lum, w, h, invert) {
        // Fast integral-image local adaptive contrast for text over gradients/photos
        const out = document.createElement('canvas');
        out.width = w;
        out.height = h;
        const ctx = out.getContext('2d');
        const imgData = ctx.createImageData(w, h);
        const dst = imgData.data;
        const integ = new Uint32Array((w + 1) * (h + 1));
        const stride = w + 1;
        for (let y = 0; y < h; y++) {
            let rowSum = 0;
            const srcRow = y * w;
            const dstRow = (y + 1) * stride;
            const prevRow = y * stride;
            for (let x = 0; x < w; x++) {
                const val = invert ? 255 - lum[srcRow + x] : lum[srcRow + x];
                rowSum += val;
                integ[dstRow + x + 1] = integ[prevRow + x + 1] + rowSum;
            }
        }
        const rad = Math.max(22, Math.min(44, Math.round(Math.min(w, h) * 0.032)));
        for (let y = 0; y < h; y++) {
            const y0 = Math.max(0, y - rad), y1 = Math.min(h, y + rad + 1);
            const r0 = y0 * stride, r1 = y1 * stride;
            const srcRow = y * w;
            for (let x = 0; x < w; x++) {
                const x0 = Math.max(0, x - rad), x1 = Math.min(w, x + rad + 1);
                const area = (y1 - y0) * (x1 - x0);
                const sum = integ[r1 + x1] - integ[r0 + x1] - integ[r1 + x0] + integ[r0 + x0];
                const localMean = sum / area;
                const val = invert ? 255 - lum[srcRow + x] : lum[srcRow + x];
                const diff = val - localMean;
                // Push strokes darker than local neighborhood to crisp black, background to white
                let px = 232 + diff * 3.2;
                if (px < 0) px = 0;
                else if (px > 255) px = 255;
                const p = (srcRow + x) << 2;
                dst[p] = dst[p + 1] = dst[p + 2] = px;
                dst[p + 3] = 255;
            }
        }
        ctx.putImageData(imgData, 0, 0);
        return out;
    }

    function textQuality(text, conf) {
        const cleaned = (text || '').replace(/\s+/g, '');
        if (cleaned.length < 2) return 0;
        const good = (cleaned.match(/[A-Za-z0-9₦$£€@.+:/%-]/g) || []).length;
        const ratio = good / cleaned.length;
        if (ratio < 0.35) return 0;
        const hasToken = /[A-Za-z]{2,}|\d{4,}|[₦$£€]\d/.test(cleaned) ? 1.18 : 0.72;
        const lenBoost = Math.min(1.15, 0.85 + cleaned.length * 0.02);
        return conf * (0.3 + 0.7 * ratio) * hasToken * lenBoost;
    }

    function boxesOverlap(a, b) {
        const ix0 = Math.max(a[0], b[0]), iy0 = Math.max(a[1], b[1]);
        const ix1 = Math.min(a[2], b[2]), iy1 = Math.min(a[3], b[3]);
        const iw = Math.max(0, ix1 - ix0), ih = Math.max(0, iy1 - iy0);
        const inter = iw * ih;
        if (inter <= 0) return false;
        const areaA = Math.max(1e-6, (a[2] - a[0]) * (a[3] - a[1]));
        const areaB = Math.max(1e-6, (b[2] - b[0]) * (b[3] - b[1]));
        const iou = inter / (areaA + areaB - inter);
        if (iou >= 0.28) return true;
        const minH = Math.max(1e-6, Math.min(a[3] - a[1], b[3] - b[1]));
        const minW = Math.max(1e-6, Math.min(a[2] - a[0], b[2] - b[0]));
        return (ih / minH >= 0.58) && (iw / minW >= 0.45);
    }

    function mergeLines(candidates) {
        const scored = candidates
            .map(item => ({ ...item, score: textQuality(item.text, item.confidence) }))
            .filter(item => item.score >= 16)
            .sort((a, b) => b.score - a.score);
        const kept = [];
        for (const cand of scored) {
            let duplicate = false;
            for (const existing of kept) {
                if (boxesOverlap(cand.box, existing.box)) {
                    // Prefer longer cleaner text when confidence scores are very close
                    if (cand.score >= existing.score - 6 && cand.text.length > existing.text.length + 2) {
                        existing.text = cand.text;
                        existing.box = cand.box;
                        existing.confidence = cand.confidence;
                        existing.score = cand.score;
                    }
                    duplicate = true;
                    break;
                }
            }
            if (!duplicate) kept.push(cand);
        }
        return kept
            .sort((a, b) => (a.box[1] - b.box[1]) || (a.box[0] - b.box[0]))
            .slice(0, 240)
            .map(({ box, confidence, text }) => ({ box, confidence, text }));
    }

    async function extractLinesFromCanvas(engine, canvas, w, h, psm) {
        await engine.setParameters({
            tessedit_pageseg_mode: psm,
            preserve_interword_spaces: '1',
        });
        const { data } = await engine.recognize(canvas, {}, { blocks: true, text: true });
        return (data.blocks || []).flatMap(block =>
            block.paragraphs.flatMap(p =>
                p.lines.map(line => {
                    const { x0, y0, x1, y1 } = line.bbox;
                    const text = (line.text || '').replace(/\s+/g, ' ').trim();
                    const bx0 = Math.max(0, Math.min(0.999, x0 / w));
                    const by0 = Math.max(0, Math.min(0.999, y0 / h));
                    const bx1 = Math.max(bx0 + 0.001, Math.min(1, x1 / w));
                    const by1 = Math.max(by0 + 0.001, Math.min(1, y1 / h));
                    return { box: [bx0, by0, bx1, by1], confidence: line.confidence, text };
                })
            )
        );
    }

    // Re-read small contact lines at native line height, independently from
    // neighbouring columns and artwork. Never pad a short number with guesses.
    async function refineContacts(engine, canvas, lines, id) {
        const compact = text => text.replace(/[^\d]/g, '');
        const validMobile = text => /^(?:0[789]\d{9}|234[789]\d{9})$/.test(compact(text));
        const web = text => /(?:www\.|https?:\/\/)[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}(?:[/?]|$)/i.test(text.trim());
        const jobs = lines.filter(line => {
            const n = compact(line.text).length;
            return (n >= 7 && n < 15 && (!validMobile(line.text) || line.confidence < 68))
                || (/www\.|https?:\/\//i.test(line.text) && !web(line.text));
        }).slice(0, 6);
        for (const line of jobs) {
            if (token !== id) return;
            const [x,y,r,b] = line.box;
            const height = (b-y)*canvas.height;
            if (height < 3 || b-y > .12) continue;
            const sx = Math.max(0,x*canvas.width-height*.42);
            const sy = Math.max(0,y*canvas.height-height*.13);
            const sw = Math.min(canvas.width-sx,(r-x)*canvas.width+height*3.2);
            const sh = Math.min(canvas.height-sy,height*1.26);
            const scale = Math.min(5,66/sh,1900/sw);
            const strip = document.createElement('canvas');
            strip.width = Math.round(sw*scale)+28;
            strip.height = Math.round(sh*scale)+28;
            const ctx = strip.getContext('2d');
            ctx.fillStyle = 'white';
            ctx.fillRect(0,0,strip.width,strip.height);
            ctx.imageSmoothingQuality = 'high';
            ctx.drawImage(canvas,sx,sy,sw,sh,14,14,strip.width-28,strip.height-28);
            const region = ctx.getImageData(14,14,strip.width-28,strip.height-28);
            const {lum,p2,p98,darkRatio} = computeLuminance(region.data,region.width,region.height);
            const cleaned = buildPolarityCanvas(lum,region.width,region.height,p2,p98,darkRatio>.48);
            ctx.drawImage(cleaned,14,14);
            const phone = compact(line.text).length >= 7 && !/www\.|https?:/i.test(line.text);
            await engine.setParameters({tessedit_pageseg_mode:'7',tessedit_char_whitelist:phone ? '0123456789+' : ''});
            const {data} = await engine.recognize(strip);
            const corrected = data.text.trim();
            if (phone && !validMobile(line.text) && validMobile(corrected) &&
                    compact(corrected).startsWith(compact(line.text).slice(0,5))) {
                line.text = corrected;
            } else if (!phone && web(corrected) &&
                    corrected.toLowerCase().replace(/\W/g,'') === line.text.toLowerCase().replace(/\W/g,'')) {
                line.text = corrected;
            } else continue;
            line.confidence = data.confidence;
        }
    }

    async function recognise(file, id) {
        if (!window.Tesseract) {
            if (!loading) loading = new Promise((resolve, reject) => {
                const el = document.createElement('script');
                el.src = '/static/ocr/tesseract.min.js';
                el.onload = resolve;
                el.onerror = () => { loading = null; reject(Error('Text reader unavailable.')); };
                document.head.append(el);
            });
            await loading;
        }
        if (id !== token) return [];

        let passLabel = 'Scanning light text';
        let passIndex = 0;
        let totalPasses = 2;
        const base = location.origin + '/static/ocr/';
        const engine = await Tesseract.createWorker('eng', 1, {
            workerPath: base + 'worker.min.js',
            corePath: base + 'tesseract-core-lstm.wasm.js',
            langPath: base,
            workerBlobURL: false,
            cacheMethod: 'none',
            logger: msg => {
                if (id === token && msg.status === 'recognizing text') {
                    const pct = Math.round(((passIndex + msg.progress) / totalPasses) * 100);
                    progress.textContent = passLabel + ' · ' + Math.min(99, pct) + '%';
                }
            },
        });
        try {
            if (id !== token) return [];
            worker = engine;
            const bitmap = await createImageBitmap(file);
            const canvas = document.createElement('canvas');
            const factor = Math.min(1680 / bitmap.width, 2240 / bitmap.height, 3);
            const w = canvas.width = Math.max(1, Math.round(bitmap.width * factor));
            const h = canvas.height = Math.max(1, Math.round(bitmap.height * factor));
            const ctx = canvas.getContext('2d', { willReadFrequently: true });
            ctx.fillStyle = 'white';
            ctx.fillRect(0, 0, w, h);
            ctx.imageSmoothingQuality = 'high';
            ctx.drawImage(bitmap, 0, 0, w, h);
            bitmap.close();

            const rawPixels = ctx.getImageData(0, 0, w, h).data;
            const { lum, p2, p98, darkRatio, satRatio } = computeLuminance(rawPixels, w, h);
            const needsDarkPass = darkRatio > 0.08 || satRatio > 0.08;
            totalPasses = needsDarkPass ? 2 : 1;

            const allCandidates = [];

            // Pass 1: Light-polarity sharpened contrast (dark text on light/gold/white surfaces)
            passIndex = 0;
            passLabel = 'Reading light areas';
            const lightCanvas = buildPolarityCanvas(lum, w, h, p2, p98, false);
            allCandidates.push(...await extractLinesFromCanvas(engine, lightCanvas, w, h, '11'));
            if (id !== token) return [];

            // Pass 2: Local adaptive inverted pass (white/gold text on dark panels AND red/blue CTA pills
            // on light pages — keeps surrounding white background light instead of creating a dark ocean!)
            const goodAfterP1 = mergeLines(allCandidates).filter(l => l.confidence >= 60).length;
            if (needsDarkPass || goodAfterP1 < 8) {
                totalPasses = Math.max(totalPasses, 2);
                passIndex = 1;
                passLabel = 'Reading dark & coloured panels';
                const darkAdaptive = buildAdaptiveCanvas(lum, w, h, true);
                allCandidates.push(...await extractLinesFromCanvas(engine, darkAdaptive, w, h, '11'));
                if (id !== token) return [];
            }

            // Pass 3 (conditional): Global inverted polarity + PSM 3 for very dense/low-yield dark flyers
            const mergedSoFar = mergeLines(allCandidates);
            const solidCount = mergedSoFar.filter(l => l.confidence >= 55 && l.text.length >= 4).length;
            if (solidCount < 6) {
                totalPasses = 3;
                passIndex = 2;
                passLabel = 'Deep-scanning gradients & fine print';
                const globalInv = buildPolarityCanvas(lum, w, h, p2, p98, darkRatio > 0.35);
                allCandidates.push(...await extractLinesFromCanvas(engine, globalInv, w, h, '3'));
                if (id !== token) return [];
            }

            const merged = mergeLines(allCandidates);
            passLabel = 'Verifying small contact lines';
            await refineContacts(engine, canvas, merged, id).catch(() => {});
            return merged;
        } finally {
            if (worker === engine) worker = null;
            await engine.terminate();
        }
    }

    function reset() {
        token++;
        if (worker) worker.terminate();
        worker = null;
        ready = null;
        get('story-check').hidden = true;
        lastMeta = {};
        detectedSubjectBox = [0.05, 0.05, 0.95, 0.62];
        detectedLogoBox = null;
        visualMode = 'subject';
        if (focusSelect) focusSelect.value = 'subject';
        if (original) URL.revokeObjectURL(original);
        original = null;
        quick.hidden = true;
        if (photoUrl) URL.revokeObjectURL(photoUrl);
        photoUrl = null;
        photo.value = '';
        focusSelect.querySelector('[value=photo]').disabled = true;
        editor.hidden = true;
        if (badge) badge.hidden = true;
        if (rescanBtn) rescanBtn.hidden = true;
        if (swatchesEl) swatchesEl.replaceChildren();
        list.replaceChildren();
    }

    async function scan(file, force = false) {
        if (!force && ready === file) {
            get('story-check').hidden = !get('story-check').querySelector('p').textContent;
            return true;
        }
        reset();
        const id = token;
        original = URL.createObjectURL(file);
        get('story-original').querySelector('img').src = original;
        if (rescanBtn) rescanBtn.hidden = false;
        progress.textContent = 'Starting smart multi-pass text reader…';
        try {
            const lines = await recognise(file, id).catch(() => []);
            if (id !== token) return false;
            const useAi = !aiToggle || aiToggle.checked;
            progress.textContent = useAi
                ? 'Smart AI organising copy, contacts & scenes…'
                : 'Matching colours and arranging scenes…';
            const form = new FormData();
            form.append('layout', 'story');
            form.append('output', 'analyse');
            form.append('file', file);
            form.append('lines', JSON.stringify(lines));
            if (useAi) form.append('ai_assist', '1');
            const data = await (await send(get('flyer-studio').dataset.render, form)).json();
            if (id !== token) return false;
            populate(data);
            ready = file;
            const hasContent = Boolean(
                (data.pages && data.pages.some(p => (p.items || []).length && p.items[0] !== 'Review and enter your flyer highlights'))
                || data.brand || data.site || (data.phones && data.phones.length)
            );
            const detectedCount = (data.original || lines).length;
            if (hasContent) {
                const modePrefix = data.reader_mode === 'vision_ai'
                    ? 'AI Vision read · '
                    : (data.reader_mode === 'ai_director' ? 'Smart AI · ' : 'Multi-Pass OCR · ');
                progress.textContent = modePrefix + data.pages.length + ' scenes · ' + detectedCount + ' lines captured. Review below.';
            } else {
                progress.textContent = 'No reliable text detected. Fill in the details below or use Full artwork.';
            }
            return hasContent;
        } catch (error) {
            if (id === token) progress.textContent = error.message;
            return false;
        }
    }

    function artwork() {
        return focusSelect.value === 'photo' ? photo.files[0] : null;
    }
    return { read, scan, reset, meta, shuffle, artwork };
};
