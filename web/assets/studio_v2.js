() => {
    if (window.waraqaV2) return;
    window.waraqaV2 = true;
    const root = document.documentElement;
    const setTheme = value => {
        root.dataset.waraqaTheme = value;
        localStorage.setItem('waraqa-theme', value);
        const button = document.getElementById('v2-theme');
        if (button) button.textContent = value === 'dark' ? 'الوضع النهاري' : 'الوضع الليلي';
    };
    setTheme(localStorage.getItem('waraqa-theme') || document.querySelector('.studio-header')?.dataset.defaultTheme || 'light');
    const themeBridge=document.getElementById('v2-theme-bridge');
    if(themeBridge) {
        let last=themeBridge.querySelector('[data-theme]')?.outerHTML;
        new MutationObserver(()=>{
            const item=themeBridge.querySelector('[data-theme]');
            if(item && item.outerHTML!==last) {
                last=item.outerHTML;
                if(['light','dark'].includes(item.dataset.theme)) setTheme(item.dataset.theme);
            }
        }).observe(themeBridge,{subtree:true,childList:true,attributes:true});
    }
    function navigate(key) {
        const screen=document.getElementById('screen-'+key);
        if (!screen) return;
        document.querySelectorAll('.v2-screen').forEach(el=>el.classList.toggle('v2-active',el===screen));
        document.querySelectorAll('[data-nav]').forEach(el=>{
            if(el.dataset.nav===key) {
                el.setAttribute('aria-current','page');
                document.getElementById('v2-screen').textContent=el.textContent;
            } else el.removeAttribute('aria-current');
        });
    }
    const bridge=document.getElementById('v2-nav-bridge');
    let lastNav=bridge?.querySelector('[data-screen]')?.outerHTML;
    if(bridge) new MutationObserver(()=>{
        const marker=bridge.querySelector('[data-screen]');
        if(marker && marker.outerHTML!==lastNav) {
            lastNav=marker.outerHTML;
            navigate(marker.dataset.screen);
        }
    }).observe(bridge,{childList:true,subtree:true,attributes:true});
    document.addEventListener('click', event => {
        const navigation=event.target.closest('[data-nav]');
        if(navigation) {
            navigate(navigation.dataset.nav);
            const refreshId={home:'v2-refresh-home'}[navigation.dataset.nav];
            if(refreshId) {
                const refresh=document.getElementById(refreshId);
                (refresh?.matches('button')?refresh:refresh?.querySelector('button'))?.click();
            }
            if(navigation.dataset.goTab) {
                const screen = navigation.dataset.nav;
                const label = navigation.dataset.goTab;
                const selectTab = () => {
                    const panel = document.getElementById('screen-'+screen);
                    if (!panel?.classList.contains('v2-active')) return true;
                    const child = [...panel.querySelectorAll('[role=tab]')].find(el=>el.textContent.trim()===label);
                    if (!child) return false;
                    if (child.getAttribute('aria-selected') === 'true' && label === 'مركز المهام') {
                        const refresh = document.getElementById('v2-refresh-tasks');
                        (refresh?.matches('button') ? refresh : refresh?.querySelector('button'))?.click();
                    } else child.click();
                    return true;
                };
                if (!selectTab()) {
                    const pending = new MutationObserver(() => {
                        if (selectTab()) pending.disconnect();
                    });
                    pending.observe(document.getElementById('screen-'+screen), {childList:true,subtree:true});
                    setTimeout(() => pending.disconnect(), 5000);
                }
            }
        }
        if (event.target.closest('#v2-theme')) {
            setTheme(root.dataset.waraqaTheme === 'dark' ? 'light' : 'dark');
        }
        const selection = event.target.closest('[data-book-key], [data-open-book], [data-job-id]');
        if (selection) {
            const {bookKey, openBook, jobId} = selection.dataset;
            const target = jobId ? 'task' : openBook ? 'open' : 'book';
            const input = document.querySelector('#v2-'+target+'-bridge textarea, #v2-'+target+'-bridge input');
            if (input) {
                input.value = (jobId || openBook || bookKey)+'|'+Date.now();
                input.dispatchEvent(new Event('input', {bubbles: true}));
                input.dispatchEvent(new Event('change', {bubbles: true}));
                if (jobId) document.getElementById('v2-task-result')?.scrollIntoView({block:'start'});
                if (openBook) navigate('library');
            }
        }
        const tab = event.target.closest('#studio-tabs [role="tab"]');
        if (tab && tab.closest('.tab-nav') === document.querySelector('#studio-tabs > .tab-nav')) {
            document.getElementById('v2-screen').textContent = tab.textContent.trim();
        }
    });
    document.addEventListener('change', event => {
        if (event.target.matches('#v2-import-level input[type="radio"]')) {
            document.getElementById('screen-import').dataset.importLevel=event.target.value;
        }
    });
    const refresh = () => {
        const selected = document.querySelector('#studio-tabs > .tab-nav [aria-selected="true"]');
        if (selected) document.getElementById('v2-screen').textContent = selected.textContent.trim();
    };
    document.addEventListener('click', () => requestAnimationFrame(refresh));
    const online = document.getElementById('v2-online');
    async function check() {
        try {
            await fetch('/favicon.ico', {cache:'no-store', signal:AbortSignal.timeout(3500)});
            online.textContent = 'متصل بالخادم المحلي';
        } catch { online.textContent = 'الاتصال بالخادم متعذر'; }
    }
    setInterval(check, 15000);
    const task = new URLSearchParams(location.search).get('task');
    if (task && /^[0-9]+$/.test(task)) {
        const openTask = () => {
            const button = document.querySelector('[data-job-id="'+task+'"]');
            if (!button) return;
            observer.disconnect();
            button.click();
        };
        const observer = new MutationObserver(openTask);
        observer.observe(document.getElementById('v2-task-table'), {childList:true,subtree:true});
        document.querySelector('[data-go-tab="مركز المهام"]')?.click();
        openTask();
        setTimeout(() => observer.disconnect(), 15000);
    }
}
