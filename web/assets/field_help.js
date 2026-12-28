() => {
    if (document.getElementById('ws-field-tip')) return;
    const help = __FIELD_HELP__;
    const tip = document.createElement('div');
    tip.id = 'ws-field-tip';
    tip.dir = 'rtl';
    tip.setAttribute('role', 'tooltip');
    tip.hidden = true;
    const flag = document.createElement('bdi');
    flag.dir = 'ltr';
    const explanation = document.createElement('div');
    tip.append(flag, explanation);
    document.body.append(tip);

    let current = null, pinned = false, timer;
    function close() {
        clearTimeout(timer);
        current?.removeAttribute('aria-describedby');
        current = null;
        pinned = false;
        tip.hidden = true;
    }
    function place() {
        if (!current) return;
        const rect = current.getBoundingClientRect();
        const width = document.documentElement.clientWidth;
        const height = window.innerHeight;
        if (!rect.width || rect.bottom < 0 || rect.top > height) return close();
        const x = rect.left + (rect.width - tip.offsetWidth) / 2;
        const below = rect.bottom + 8;
        const y = below + tip.offsetHeight <= height - 10 ? below : rect.top - tip.offsetHeight - 8;
        tip.style.left = Math.max(10, Math.min(x, width - tip.offsetWidth - 10)) + 'px';
        tip.style.top = Math.max(10, y) + 'px';
    }
    function show(button) {
        clearTimeout(timer);
        if (current === button) return;
        close();
        current = button;
        const [option, text] = help[button.dataset.help];
        flag.textContent = option;
        explanation.textContent = text;
        tip.hidden = false;
        button.setAttribute('aria-describedby', tip.id);
        place();
    }
    function leave() {
        clearTimeout(timer);
        timer = setTimeout(() => {
            if (!pinned && !tip.matches(':hover') && !current?.matches(':focus-visible, :hover')) close();
        }, 160);
    }
    function install(field) {
        const label = field.querySelector('[data-testid="block-info"], .label-text, [data-testid="block-label"]');
        if (!label || label.querySelector('.ws-help')) return;
        const key = [...field.classList].find(c => c.startsWith('ws-field-'))?.slice(9);
        if (!help[key]) return;
        const button = document.createElement('button');
        button.className = 'ws-help';
        button.type = 'button';
        button.textContent = '؟';
        button.dataset.help = key;
        button.setAttribute('aria-label', 'شرح ' + label.textContent.trim());
        button.addEventListener('pointerenter', e => { if (e.pointerType !== 'touch') show(button); });
        button.addEventListener('pointerleave', leave);
        button.addEventListener('focus', () => show(button));
        button.addEventListener('blur', () => { if (current === button) close(); });
        button.addEventListener('click', e => {
            // Prevent clicks on the help icon from changing a checkbox or opening a file picker.
            e.preventDefault();
            e.stopPropagation();
            if (current === button && pinned) return close();
            show(button);
            pinned = true;
        });
        label.dir = 'rtl';
        // Isolate Latin flags inside Arabic labels so both hyphens stay on the left.
        for (const node of label.childNodes) {
            if (node.nodeType === Node.TEXT_NODE && node.data.includes('(--')) {
                node.data = node.data.replace(/\((--[\w-]+)\)/g, '(\u2066$1\u2069)');
            }
        }
        label.append(button);
    }
    const mount = () => document.querySelectorAll('#studio-development .ws-guided').forEach(install);
    mount();
    // Gradio remounts labels when accordions open or a model list is refreshed.
    const observer = new MutationObserver(records => {
        if (current && !current.isConnected) close();
        if (records.some(r => [...r.addedNodes].some(n => n.nodeType === 1 && !n.matches('.ws-help')))) mount();
    });
    observer.observe(document.getElementById('studio-development') || document.body, {childList:true, subtree:true});
    tip.addEventListener('pointerenter', () => clearTimeout(timer));
    tip.addEventListener('pointerleave', leave);
    document.addEventListener('pointerdown', e => {
        if (current && !current.contains(e.target) && !tip.contains(e.target)) close();
    }, true);
    document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
    document.addEventListener('scroll', place, true);
    window.addEventListener('resize', place);
}
