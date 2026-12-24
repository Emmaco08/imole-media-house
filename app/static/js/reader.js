(() => {
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const flash = document.querySelector('.newsflash');
    if (flash) {
        const viewport = flash.querySelector('.flash-window');
        const links = [...viewport.children];
        const toggle = flash.querySelector('.flash-motion');
        const next = flash.querySelector('.flash-next');
        let paused = false;
        let current = 0;
        let panAnim = null;
        let slideAnims = [];
        let timer = null;
        let lastWidth = 0;
        let isTransitioning = false;

        function cancelActive() {
            panAnim?.cancel();
            panAnim = null;
            clearTimeout(timer);
            timer = null;
        }

        function finishSlides() {
            slideAnims.forEach(a => a.cancel());
            slideAnims = [];
            isTransitioning = false;
            links.forEach((lnk, idx) => {
                lnk.hidden = idx !== current;
                lnk.style.transform = '';
                lnk.style.opacity = '';
                if (idx !== current && lnk.firstElementChild) {
                    lnk.firstElementChild.style.transform = '';
                }
            });
        }

        function render() {
            cancelActive();
            const activeLink = links[current];
            const span = activeLink && activeLink.firstElementChild;
            if (!span) return;
            span.style.transform = '';
            lastWidth = viewport.clientWidth;
            const still = reduced.matches || paused || viewport.matches(':focus-within');
            flash.classList.toggle('rolling', !still);
            const overflowPx = Math.ceil(span.scrollWidth - viewport.clientWidth);
            viewport.classList.toggle('is-overflowing', overflowPx > 2);
            if (toggle) {
                toggle.hidden = reduced.matches || (!next && (still ? false : overflowPx <= 2));
            }
            if (still || document.hidden) return;
            if (overflowPx > 2) {
                const startHold = 1500;
                const endHold = 1200;
                const panMs = Math.max(2400, Math.round(overflowPx * 24));
                const totalMs = startHold + panMs + endHold;
                panAnim = span.animate([
                    {transform: 'translate3d(0,0,0)', offset: 0},
                    {transform: 'translate3d(0,0,0)', offset: startHold / totalMs},
                    {transform: `translate3d(-${overflowPx}px,0,0)`, offset: (startHold + panMs) / totalMs},
                    {transform: `translate3d(-${overflowPx}px,0,0)`, offset: 1}
                ], {duration: totalMs, easing: 'linear', fill: 'forwards'});
                panAnim.onfinish = () => {
                    if (links.length > 1) {
                        advance();
                    } else {
                        timer = setTimeout(render, 800);
                    }
                };
            } else if (links.length > 1) {
                timer = setTimeout(advance, 5600);
            }
        }

        function advance() {
            if (links.length <= 1) {
                render();
                return;
            }
            cancelActive();
            if (isTransitioning) finishSlides();

            const prevIdx = current;
            const nextIdx = (current + 1) % links.length;
            const outLink = links[prevIdx];
            const inLink = links[nextIdx];
            current = nextIdx;

            if (reduced.matches || document.hidden || !outLink.animate) {
                finishSlides();
                render();
                return;
            }

            isTransitioning = true;
            inLink.hidden = false;
            if (inLink.firstElementChild) inLink.firstElementChild.style.transform = '';
            const outAnim = outLink.animate([
                {transform: 'translate3d(0,0,0)', opacity: 1},
                {transform: 'translate3d(0,-100%,0)', opacity: 0}
            ], {duration: 280, easing: 'cubic-bezier(0.4, 0, 0.2, 1)', fill: 'forwards'});
            const inAnim = inLink.animate([
                {transform: 'translate3d(0,100%,0)', opacity: 0},
                {transform: 'translate3d(0,0,0)', opacity: 1}
            ], {duration: 340, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'forwards'});
            slideAnims = [outAnim, inAnim];

            inAnim.onfinish = () => {
                outAnim.cancel();
                inAnim.cancel();
                slideAnims = [];
                isTransitioning = false;
                outLink.hidden = true;
                if (outLink.firstElementChild) outLink.firstElementChild.style.transform = '';
                render();
            };
        }

        if (next) {
            next.hidden = false;
            next.onclick = advance;
        }
        if (toggle) {
            toggle.onclick = () => {
                paused = !paused;
                toggle.setAttribute('aria-label', paused ? 'Resume headlines' : 'Pause headlines');
                toggle.querySelector('path').setAttribute('d', paused ? 'M3 1l11 7L3 15Z' : 'M3 2h3v12H3zm7 0h3v12h-3z');
                render();
            };
        }
        viewport.addEventListener('focusin', render);
        viewport.addEventListener('focusout', () => requestAnimationFrame(render));
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) render();
        });
        reduced.addEventListener('change', render);
        window.addEventListener('resize', () => {
            if (viewport.clientWidth !== lastWidth) render();
        });
        document.fonts?.ready?.then(render);
        render();
    }

    if (!reduced.matches && 'IntersectionObserver' in window) {
        const enter = new IntersectionObserver(entries => {
            for (const entry of entries) {
                if (!entry.isIntersecting) continue;
                enter.unobserve(entry.target);
                entry.target.animate([{opacity:.55, transform:'translateY(9px)'}, {opacity:1, transform:'none'}],
                    {duration:340, easing:'ease-out'});
            }
        });
        document.querySelectorAll('.bbc-highlights,.bbc-quote,.ed-band-head,.briefing-preview,.audio-ep-card,.company-section')
            .forEach(node => { if (node.getBoundingClientRect().top > innerHeight) enter.observe(node); });
    }
})();

const section = document.body.dataset.readerPage;
if (section && navigator.doNotTrack !== '1' && navigator.sendBeacon) {
    const key = ['index', 'article', 'category', 'audio'].includes(section) ? section : 'other';
    navigator.sendBeacon('/api/audience/' + key);
}
