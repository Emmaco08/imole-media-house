window.flyerLayers = function (send, changed) {
    const get = id => document.getElementById(id);
    const map = get('layer-map'), list = get('layer-list'), note = get('layer-note');
    const edges = [...get('layer-edges').querySelectorAll('input')];
    let sourceURL, original, regions = [], selected = 0;
    function position() {
        regions.forEach(({box:[x,y,r,b]}, i) => {
            const rect = map.querySelectorAll('button')[i];
            Object.assign(rect.style,{left:x*100+'%',top:y*100+'%',width:(r-x)*100+'%',height:(b-y)*100+'%'});
            rect.setAttribute('aria-pressed',String(selected === i));
            list.children[i].firstChild.setAttribute('aria-pressed',String(selected === i));
        });
        edges.forEach((edge,i) => { edge.value = +(regions[selected].box[i]*100).toFixed(1); });
        get('layer-up').disabled = !selected;
        get('layer-down').disabled = selected === regions.length-1;
        get('layer-remove').disabled = regions.length < 2;
        document.querySelectorAll('[data-cut]').forEach(b => b.disabled = regions.length >= 6);
    }
    function select(i) {
        selected = i;
        position();
    }
    function resize(i, n) {
        const box = regions[selected].box;
        box[i] = i<2 ? Math.max(0,Math.min(n,box[i+2]-.015)) : Math.min(1,Math.max(n,box[i-2]+.015));
    }
    function render() {
        list.replaceChildren();
        map.querySelectorAll('button').forEach(b => b.remove());
        regions.forEach(({name,effect},i) => {
            const label = (i+1)+' · '+name;
            const rect = document.createElement('button');
            const pick = document.createElement('button');
            rect.type = pick.type = 'button';
            pick.textContent = label;
            rect.setAttribute('aria-label',label);
            rect.textContent = i+1;
            rect.onclick = pick.onclick = () => select(i);
            for (const corner of [0,2]) {
                const handle = document.createElement('i');
                rect.append(handle);
                handle.onpointerdown = event => {
                    event.preventDefault();
                    const bounds = map.getBoundingClientRect();
                    handle.setPointerCapture(event.pointerId);
                    handle.onpointermove = e => {
                        resize(corner, (e.clientX-bounds.left)/bounds.width);
                        resize(corner+1, (e.clientY-bounds.top)/bounds.height);
                        position();
                    };
                    handle.onlostpointercapture = () => { handle.onpointermove = null; changed(); };
                };
            }
            map.append(rect);
            const motion = document.createElement('select');
            motion.className = 'nr-select';
            motion.setAttribute('aria-label', 'Motion for '+label);
            for (const key of ['rise','slide','zoom','reveal','still']) {
                motion.add(new Option(key[0].toUpperCase()+key.slice(1), key));
            }
            motion.value = effect;
            motion.onchange = () => { regions[i].effect = motion.value; select(i); changed(); };
            const row = document.createElement('div');
            row.append(pick,motion);
            list.append(row);
        });
        position();
        note.textContent = regions.length === 1 ? 'No clear separation. Use Adjust selected region to split the flyer before generating.' :
            'Check the numbered regions before export. The layout adapts to your size in this order.';
    }
    edges.forEach((edge,i) => edge.onchange = () => {
        resize(i,Number(edge.value)/100);
        position();
        changed();
    });
    document.querySelectorAll('[data-cut]').forEach(btn => btn.onclick = () => {
        const axis = Number(btn.dataset.cut), part = regions[selected];
        const box = part.box.slice();
        if (box[axis+2]-box[axis] < .03) return;
        part.box[axis+2] = box[axis] = (box[axis]+box[axis+2])/2;
        regions.splice(selected+1,0,{name:'Detail',effect:'rise',box});
        render();
        changed();
    });
    function move(delta) {
        const row = regions.splice(selected,1)[0];
        selected += delta;
        regions.splice(selected,0,row);
        render();
        changed();
    }
    get('layer-up').onclick = () => move(-1);
    get('layer-down').onclick = () => move(1);
    get('layer-remove').onclick = () => {
        regions.splice(selected,1);
        selected = Math.max(0,selected-1);
        render();
        changed();
    };
    function reset() {
        regions = structuredClone(original);
        selected = 0;
        render();
    }
    get('layer-reset').onclick = () => { reset(); changed(); };
    return {
        read: () => regions,
        async detect(file) {
            if (sourceURL) URL.revokeObjectURL(sourceURL);
            const token = sourceURL = URL.createObjectURL(file);
            map.querySelector('img').src = sourceURL;
            regions = [];
            get('layer-controls').hidden = true;
            note.textContent = 'Finding visual groups…';
            const data = new FormData();
            data.append('file',file);
            data.append('output','detect');
            try {
                const response = await (await send(get('flyer-studio').dataset.render,data)).json();
                if (sourceURL !== token) return;
                original = response.layers;
                reset();
                get('layer-controls').hidden = false;
            } catch (error) {
                if (sourceURL === token) note.textContent = error.message;
            }
        }
    };
};
