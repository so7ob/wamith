() => {
    if (window.waraqaStudioInitialized) return;
    window.waraqaStudioInitialized = true;
    document.documentElement.lang = 'ar';
    document.documentElement.dir = 'rtl';
    const editor = () => document.querySelector('#reader-view .ws-editor');
    const editorId=sessionStorage.getItem('waraqa-editor-id') || (crypto.randomUUID?.() || Date.now().toString(36));
    sessionStorage.setItem('waraqa-editor-id',editorId);
    const dirty = () => document.querySelector('#reader-view [data-dirty="1"], #reader-view [data-changed]');
    let saving=null;
    window.waraqaBeginSave=()=>{
        const payload=window.waraqaCapture();
        const root=editor();
        if(root) {
            saving=root;
            root.dataset.saving='1';
            root.querySelectorAll('.ws-edit[contenteditable]').forEach(el=>{
                el.dataset.wasEditable=el.getAttribute('contenteditable');
                el.removeAttribute('contenteditable');
            });
            let seenProgress=false;
            const requested=Date.now();
            const timer=setInterval(()=>{
                const status=document.querySelector('#reader-status textarea')?.value || '';
                if(status.includes('جارٍ تصدير'))seenProgress=true;
                if(editor()!==root || status.startsWith('⚠') || (seenProgress && !status.includes('جارٍ تصدير')) || (!seenProgress && Date.now()-requested>30000)) {
                    clearInterval(timer);
                    delete root.dataset.saving;
                    root.querySelectorAll('[data-was-editable]').forEach(el=>{
                        if(el.matches('td'))el.setAttribute('contenteditable',el.dataset.wasEditable);
                        delete el.dataset.wasEditable;
                    });
                    if(saving===root)saving=null;
                }
            },250);
        }
        return payload;
    };
    let draftTimer;
    function flushDraft() {
        const input = document.querySelector('#v2-draft-bridge textarea, #v2-draft-bridge input');
        const value = window.waraqaCapture?.();
        if (!input || !value) return;
        const captured=JSON.parse(value);
        if(!Object.keys(captured.edits||{}).length && !captured.cursor)return;
        input.value = value;
        input.dispatchEvent(new Event('input', {bubbles: true}));
        input.dispatchEvent(new Event('change', {bubbles: true}));
    }
    function scheduleDraft() {
        clearTimeout(draftTimer);
        draftTimer = setTimeout(flushDraft, 500);
    }
    const undo = [], redo = [];
    let lastValue = new WeakMap();
    function remember(el) {
        if (!lastValue.has(el)) lastValue.set(el, el.innerText);
    }
    function changeText(el,text) {
        remember(el);
        const before = lastValue.get(el);
        if (before !== text) {
            undo.push({el,before,after:text}); redo.length=0;
            if (undo.length > 100) undo.shift();
        }
        lastValue.set(el,text);
        el.innerText=text; el.dataset.changed='true'; scheduleDraft();
    }
    window.addEventListener('beforeunload', event => {
        if (!dirty()) return;
        event.preventDefault();
        event.returnValue = true;
    });
    document.addEventListener('click', event => {
        if(saving && (event.target.closest?.('.replace-book,.reader-nav button,.ws-editor [data-editor-action],[data-page-index]')) &&
           !event.target.closest('#v2-cancel-save')) {
            event.preventDefault();event.stopImmediatePropagation();return;
        }
        if (event.target.closest?.('[data-book-key], [data-nav], .replace-book')) flushDraft();
        if (event.target.closest?.('.replace-book') && dirty() &&
                !window.confirm('لديك تعديلات غير محفوظة. هل تريد فتح ملف آخر وتجاهلها؟')) {
            event.preventDefault();
            event.stopImmediatePropagation();
        }
    }, true);
    const activate = (root, keys, target) => {
        for (const el of root.querySelectorAll('[data-link]')) {
            el.classList.toggle('ws-active', keys.has(el.dataset.link));
        }
        if (target) {
            const el = [...root.querySelectorAll(target)].find(el => keys.has(el.dataset.link));
            const pane=el?.closest('.ws-scroll');
            if(pane) {
                const bounds=pane.getBoundingClientRect(), rect=el.getBoundingClientRect();
                if(rect.top<bounds.top || rect.bottom>bounds.bottom)
                    pane.scrollTop += (rect.top+rect.bottom-bounds.top-bounds.bottom)/2;
                if(rect.left<bounds.left || rect.right>bounds.right)
                    pane.scrollLeft += (rect.left+rect.right-bounds.left-bounds.right)/2;
            }
        }
        const box=[...root.querySelectorAll('.ws-box')].find(el=>keys.has(el.dataset.link));
        const canvas=root.querySelector('.v2-line-crop'), image=root.querySelector('.ws-image img');
        if(canvas && box && image?.naturalWidth) {
            const x=parseFloat(box.style.left)*image.naturalWidth/100,y=parseFloat(box.style.top)*image.naturalHeight/100;
            const w=parseFloat(box.style.width)*image.naturalWidth/100,h=parseFloat(box.style.height)*image.naturalHeight/100;
            if(w>0&&h>0) {
                canvas.width=Math.min(1100,Math.round(w));canvas.height=Math.max(1,Math.round(h*canvas.width/w));
                canvas.getContext('2d').drawImage(image,x,y,w,h,0,0,canvas.width,canvas.height);
                canvas.hidden=false;
            }
        }
    };
    document.addEventListener('click', event => {
        const el = event.target.closest?.('[data-link]');
        const root = editor();
        if (!root || !el || !root.contains(el)) return;
        const selected = document.getSelection();
        if (el.classList.contains('ws-line') && selected && !selected.isCollapsed) return;
        activate(root, new Set([el.dataset.link]),
            el.classList.contains('ws-box') || el.closest('.v2-quality') ? '.ws-line' : '.ws-box');
    });
    document.addEventListener('selectionchange', () => {
        const root = editor(), selection = document.getSelection();
        if (!root || !selection || !selection.rangeCount) return;
        const anchor=selection.anchorNode?.parentElement?.closest('.ws-edit');
        if(anchor&&root.contains(anchor)) {
            root.dataset.cursorLine=anchor.dataset.edit;
            root.dataset.cursorOffset=String(selection.anchorOffset);
            scheduleDraft();
        }
        if (selection.isCollapsed) return;
        const range = selection.getRangeAt(0);
        const pane = root.querySelector('.ws-text');
        if (!pane.contains(range.startContainer) || !pane.contains(range.endContainer)) return;
        const keys = new Set();
        root.querySelectorAll('.ws-line').forEach(line => {
            if (range.intersectsNode(line)) keys.add(line.dataset.link);
        });
        if (keys.size) activate(root, keys, '.ws-box');
    });
    function editLine(line) {
        if(saving)return;
        remember(line);
        line.contentEditable = 'plaintext-only';
        line.focus();
        const root=editor();
        if(root?.dataset.cursorLine===line.dataset.edit && line.firstChild?.nodeType===Node.TEXT_NODE) {
            const selection=document.getSelection(),range=document.createRange();
            range.setStart(line.firstChild,Math.min(line.firstChild.length,Number(root.dataset.cursorOffset||0)));
            range.collapse(true);selection.removeAllRanges();selection.addRange(range);
        } else document.getSelection().selectAllChildren(line);
    }
    document.addEventListener('dblclick', event => {
        const line = event.target.closest?.('.ws-editor .ws-line');
        if (line) editLine(line);
    });
    document.addEventListener('keydown', event => {
        const line = event.target.closest?.('.ws-editor .ws-line');
        if (!line) return;
        if (event.key === 'Enter' || event.key === 'F2') {
            event.preventDefault();
            if (line.isContentEditable) { line.removeAttribute('contenteditable'); line.focus(); }
            else editLine(line);
        }
    });
    document.addEventListener('focusin', event => {
        if (event.target.matches?.('.ws-editor .ws-edit')) remember(event.target);
    });
    document.addEventListener('keydown', event => {
        const root = editor();
        if (!root || !root.getClientRects().length) return;
        if (event.ctrlKey && event.key.toLowerCase()==='s') {
            event.preventDefault(); document.querySelector('#v2-save button, button#v2-save')?.click();
        } else if (event.ctrlKey && event.key==='Enter' && root.contains(event.target)) {
            event.preventDefault();event.stopImmediatePropagation();
            if(confirm('اعتماد الصفحة الحالية بعد مراجعتها؟')) document.querySelector('#v2-approve button, button#v2-approve')?.click();
        } else if (root.contains(event.target) && event.ctrlKey && ['z','y'].includes(event.key.toLowerCase()) && !event.target.isContentEditable) {
            event.preventDefault();
            root.querySelector('[data-editor-action="'+(event.key.toLowerCase()==='z'?'undo':'redo')+'"]')?.click();
        } else if (root.contains(event.target) && event.ctrlKey && (event.key==='f' || event.key==='h')) {
            event.preventDefault(); root.querySelector('[data-find]')?.focus();
        }
    }, true);
    document.addEventListener('focusout', event => {
        if (event.target.matches?.('.ws-editor .ws-line')) event.target.removeAttribute('contenteditable');
    });
    const options = {boxes:true, zoom:100, opacity:85, split:50, sync:false};
    function renderControls(root) {
        root.classList.toggle('ws-no-boxes', !options.boxes);
        root.style.setProperty('--ws-zoom', options.zoom + '%');
        root.style.setProperty('--ws-tint', (100 - options.opacity) + '%');
        root.style.setProperty('--ws-split', options.split + '%');
        root.querySelectorAll('[data-control]').forEach(input => {
            const value = options[input.dataset.control];
            if (input.type === 'checkbox') input.checked = value;
            else input.value = value;
        });
        const output = root.querySelector('output');
        if (output && output.textContent !== options.zoom + '%') output.textContent = options.zoom + '%';
        updateConfidence(root);
    }
    const observer = new MutationObserver(() => {
        const root = editor();
        if (root && (root.style.getPropertyValue('--ws-zoom') !== options.zoom + '%' ||
            root.querySelector('output')?.textContent !== options.zoom + '%')) renderControls(root);
    });
    observer.observe(document.body, {subtree:true, childList:true, attributes:true, attributeFilter:['data-page','data-revision']});
    document.addEventListener('input', event => {
        const input = event.target;
        if (input.matches?.('[data-confidence-limit]')) {
            updateConfidence(editor());
        }
        if (input.matches?.('.ws-editor [data-control]')) {
            options[input.dataset.control] = input.type === 'checkbox' ? input.checked : Number(input.value);
            renderControls(editor());
        }
        if (input.closest?.('.ws-editor .ws-edit')) {
            const el=input.closest('.ws-edit');
            const previous=lastValue.get(el);
            if (previous!==undefined && previous!==el.innerText) {
                undo.push({el,before:previous,after:el.innerText});redo.length=0;
                if (undo.length>100) undo.shift();
            }
            lastValue.set(el,el.innerText);
            el.dataset.changed = 'true';
            scheduleDraft();
            const status = document.querySelector('#reader-status textarea');
            if (status) status.value = 'تعديلات غير مصدّرة · اضغط حفظ وتصدير.';
        }
    });
    document.addEventListener('click', event => {
        const pageButton=event.target.closest?.('[data-page-index]');
        if(pageButton) {
            const bridge=document.querySelector('#v2-page-bridge textarea');
            if(bridge) {bridge.value=pageButton.dataset.pageIndex+'|'+Date.now();bridge.dispatchEvent(new Event('input',{bubbles:true}));bridge.dispatchEvent(new Event('change',{bubbles:true}));}
        }
        const button=event.target.closest?.('[data-editor-action]'),root=editor();
        if (!button || !root || !root.contains(button)) return;
        const action=button.dataset.editorAction;
        if (action==='undo'||action==='redo') {
            const from=action==='undo'?undo:redo, to=action==='undo'?redo:undo;
            while(from.length) {
                const change=from.pop();
                if (!root.contains(change.el)) continue;
                const text=action==='undo'?change.before:change.after;
                change.el.innerText=text;change.el.dataset.changed='true';lastValue.set(change.el,text);
                to.push(change);scheduleDraft();break;
            }
        }
        if (['image','text','both'].includes(action)) root.dataset.pane=action;
        if (action==='fullscreen') {
            if (document.fullscreenElement) document.exitFullscreen(); else root.requestFullscreen().catch(()=>{});
        }
        if (action==='fit') {options.zoom=100;renderControls(root);}
        if (action==='crop') {
            const crop=root.querySelector('.v2-line-crop');
            if(crop && crop.width) crop.hidden=!crop.hidden;
        }
        if (action==='next-issue') {
            const hits=[...root.querySelectorAll('.ws-line.ws-issue, .ws-line[data-low-confidence="1"]')];
            if(hits.length) {
                const current=hits.findIndex(el=>el.classList.contains('ws-active'));
                activate(root,new Set([hits[(current+1)%hits.length].dataset.link]),'.ws-line');
            }
        }
        if (action==='rotate') {
            const picture=root.querySelector('.ws-image');
            const angle=(Number(picture.dataset.angle||0)+90)%360;
            picture.dataset.angle=angle;picture.style.transform='rotate('+angle+'deg)';
        }
        if (action==='find'||action==='replace') {
            const search=root.querySelector('[data-find]').value;
            if (!search) return;
            const hits=[...root.querySelectorAll('.ws-edit')].filter(el=>el.innerText.includes(search));
            root.querySelector('[data-find-result]').textContent=hits.length+' موضع';
            if (action==='replace' && hits.length && confirm('استبدال '+hits.length+' موضع في الصفحة؟')) {
                const replacement=root.querySelector('[data-replace]').value;
                hits.forEach(el=>changeText(el,el.innerText.split(search).join(replacement)));
            } else if(hits.length) {
                hits[0].scrollIntoView({block:'center'});
                activate(root,new Set([hits[0].dataset.link]),'.ws-box');
            }
        }
    });
    function updateConfidence(root) {
        const limit=root?.querySelector('[data-confidence-limit]');
        if(!limit)return;
        const value=Number(limit.value), output=root.querySelector('[data-confidence-output]');
        const list=root.querySelector('[data-low-confidence-count]');
        const items=root.querySelector('[data-low-confidence-list]');
        const buttons=[];
        let count=0;
        for(const line of root.querySelectorAll('[data-confidence]')) {
            const low=Number(line.dataset.confidence)*100<value;
            line.dataset.lowConfidence=low?'1':'0';
            if(low) {
                count++;
                const button=document.createElement('button');
                button.type='button';button.dataset.link=line.dataset.link;
                button.textContent=(Number(line.dataset.confidence)*100).toFixed(1)+'% · '+line.innerText.slice(0,55);
                buttons.push(button);
            }
        }
        output.textContent=value+'%';
        list.textContent=' · '+count+' سطر دون الحد';
        items?.replaceChildren(...buttons);
    }
    let scrolling=false;
    document.addEventListener('scroll',event=>{
        const root=editor(),pane=event.target;
        if(!options.sync||scrolling||!root||!pane.matches?.('.ws-scroll')||!root.contains(pane))return;
        const other=[...root.querySelectorAll('.ws-scroll')].find(el=>el!==pane);
        if(!other)return;
        scrolling=true;
        other.scrollTop=(pane.scrollTop/Math.max(1,pane.scrollHeight-pane.clientHeight))*Math.max(0,other.scrollHeight-other.clientHeight);
        requestAnimationFrame(()=>scrolling=false);
    },true);
    window.waraqaCapture = () => {
        const root = editor(), edits = {};
        if (!root) return '';
        root.querySelectorAll('[data-edit][data-changed]').forEach(el => {
            edits[el.dataset.edit] = el.innerText;
        });
        const cursor=root.dataset.cursorLine?{line:root.dataset.cursorLine,offset:Number(root.dataset.cursorOffset||0)}:null;
        return JSON.stringify({page: root.dataset.page, revision: root.dataset.revision, session: root.dataset.session,
            editor:editorId,edits,cursor});
    };
}
