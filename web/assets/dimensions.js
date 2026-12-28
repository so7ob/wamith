() => {
    const root = document.querySelector('#train-dimensions');
    if (!root || root.dataset.bound) return;
    root.dataset.bound = '1';
    const get = name => document.querySelector('.ws-field-' + name + ' input');
    const nearest = (n, step, min) => Math.max(Math.ceil(min / step), Math.round(n / step)) * step;
    let syncing = false;

    function sync(changed) {
        const panel = root.querySelector('.ws-dimensions');
        const width = get('width'), heads = get('heads'), height = get('height'), linked = get('linked');
        if (!panel || !width || !heads || !height || !linked || syncing) return;
        const floor = Number(panel.dataset.floor);
        const read = (input, fallback) => input.value === '' ? fallback : Number(input.value);
        let h = nearest(read(height, 64), 8, 8);
        let n = nearest(read(heads, 6), 1, 1);
        let d = read(width, floor);
        let link = linked.checked;
        let notice = '';
        if (changed) {
            if (link && changed === width) {
                d = nearest(d, h, floor);
                n = d / h;
            } else if (link && h * n >= floor) {
                d = h * n;
            } else {
                if (link) {
                    link = false;
                    notice = 'فُصل الربط للحفاظ على الحد الأدنى للعرض.';
                }
                d = nearest(d, n, floor);
            }
            const values = [[height, h], [heads, n], [width, d]];
            const edited = values.find(([el]) => el === changed);
            if (edited && String(edited[1]) !== changed.value) {
                notice += ' ضُبطت القيمة إلى ' + edited[1] + '.';
            }
            syncing = true;
            try {
                if (link !== linked.checked) linked.click();
                for (const [el, value] of values) {
                    if (el.value === String(value)) continue;
                    el.value = String(value);
                    el.dispatchEvent(new Event('input', {bubbles:true}));
                    el.dispatchEvent(new Event('change', {bubbles:true}));
                }
                panel.querySelector('strong').textContent = notice;
            } finally {
                syncing = false;
            }
        }
        // Browsers align spinner increments to the minimum, not necessarily to zero.
        const step = link ? h : n;
        width.step = String(step);
        width.min = String(Math.ceil(floor / step) * step);
        height.step = '8';
        height.min = '8';
        heads.min = '1';
        const valid = d >= floor && d % n === 0 && (!link || d === h * n);
        const labels = ['ارتفاع السطر ' + h, 'الرؤوس ' + n, 'العرض ' + d,
            'السمات لكل رأس ' + d / n, valid ? '✓ متوافق' : 'تحقّق من الأبعاد'];
        panel.querySelector('.ws-values').replaceChildren(...labels.map(text => {
            const item = document.createElement('span');
            item.textContent = text;
            return item;
        }));
    }

    // Native change commits a spinner step, Enter, or a finished manual edit.
    document.addEventListener('change', event => {
        if (event.target.matches('.ws-field-height input, .ws-field-heads input, .ws-field-width input, .ws-field-linked input')) {
            sync(event.target);
        }
    }, true);
    // Gradio replaces the summary after applying a checkpoint.
    new MutationObserver(records => {
        if (records.some(r => !r.target.closest('.ws-dimensions'))) requestAnimationFrame(() => sync());
    }).observe(root, {childList:true, subtree:true});
    sync();
}
