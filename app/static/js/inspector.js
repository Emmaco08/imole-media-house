// The editor holds its own copy of each block. Keep it in sync with every link operation.
(() => {
    const dialog = document.getElementById('link-editor');
    const form = dialog.querySelector('form');
    const label = form.elements.label;
    const address = form.elements.address;
    const remove = document.getElementById('remove-link');
    let selection, field, anchor, index;
    window.openLinkEditor = button => {
        const block = button.closest('.ed-block');
        field = block.querySelector('.ed-rich-text');
        index = Number(block.dataset.index);
        const current = getSelection();
        selection = current.rangeCount && field.contains(current.getRangeAt(0).commonAncestorContainer)
            ? current.getRangeAt(0).cloneRange() : null;
        if (!selection) {
            selection = document.createRange();
            selection.selectNodeContents(field);
            selection.collapse(false);
        }
        const node = selection.startContainer;
        anchor = (node.nodeType === 1 ? node : node.parentElement).closest('a');
        if (anchor) selection.selectNode(anchor);
        label.value = selection.toString();
        address.value = anchor?.getAttribute('href') || '';
        address.setCustomValidity('');
        remove.hidden = !anchor;
        dialog.showModal();
        (label.value ? address : label).focus();
    };
    document.getElementById('cancel-link').onclick = () => dialog.close();
    function apply(node) {
        selection.deleteContents();
        selection.insertNode(node);
        selection.setStartAfter(node);
        selection.collapse(true);
        updateParagraph(index, field);
        dialog.close();
        field.focus();
        const current = getSelection();
        current.removeAllRanges();
        current.addRange(selection);
    }
    remove.onclick = () => apply(document.createTextNode(anchor.textContent));
    address.oninput = () => address.setCustomValidity('');
    form.onsubmit = event => {
        event.preventDefault();
        const raw = address.value.trim();
        try {
            const url = new URL(raw.startsWith('/') ? raw : raw.includes(':') ? raw : 'https://' + raw, location.origin);
            if (!['https:', 'http:'].includes(url.protocol) || /\s/.test(raw) || !label.value.trim() ||
                !raw || (url.hostname !== location.hostname && !url.hostname.includes('.'))) throw new Error();
            const link = document.createElement('a');
            link.href = url.href;
            link.textContent = label.value.trim();
            apply(link);
        } catch {
            address.setCustomValidity('Enter a valid web address or a path starting with /.');
            address.reportValidity();
        }
    };
    document.getElementById('blocks-container').addEventListener('keydown', event => {
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k' && event.target.isContentEditable) {
            event.preventDefault();
            window.openLinkEditor(event.target);
        }
    });

    const suggest = document.getElementById('suggest-fields');
    const undo = document.getElementById('undo-fields');
    const status = document.getElementById('assistant-response');
    const applied = new Map();
    const draft = () => [...document.querySelectorAll('.ed-rich-text')].map(el => el.innerText.trim()).join('\n');
    suggest.onclick = async () => {
        const text = draft();
        suggest.disabled = true;
        status.textContent = 'Reading your draft…';
        try {
            const response = await fetch('/admin/articles/assist', {
                method: 'POST',
                headers: {'Content-Type':'application/json', 'X-CSRFToken':document.querySelector('meta[name=studio-csrf]').content},
                body: JSON.stringify({text})
            });
            const result = await response.json();
            if (!response.ok) {
                status.textContent = result.error;
                return;
            }
            if (text !== draft()) {
                status.textContent = 'Your draft changed. Request fresh suggestions.';
                return;
            }
            let count = 0;
            for (const [id, value] of Object.entries(result.fields)) {
                const input = document.getElementById(id);
                if (!input || input.value.trim() || !value) continue;
                input.value = value;
                applied.set(input, input.value);
                count++;
            }
            updateMetrics();
            status.textContent = count ? 'Filled ' + count + ' fields. Review the suggestions before publishing.' : 'All suggested fields already have values.';
            undo.hidden = !applied.size;
        } catch {
            status.textContent = 'Could not load suggestions. Try again.';
        } finally {
            suggest.disabled = false;
        }
    };
    undo.onclick = () => {
        applied.forEach((value, input) => { if (input.value === value) input.value = ''; });
        applied.clear();
        undo.hidden = true;
        status.textContent = 'Suggestions removed. Your edits are saved in the form.';
        updateMetrics();
    };
})();
