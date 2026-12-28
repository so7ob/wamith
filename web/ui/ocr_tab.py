"""Book workspace and Gradio event bindings."""

import html
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import BoundedSemaphore, Lock

import gradio as gr

from web.config import EMPTY_BOOK, EMPTY_READER, MAX_WORKERS, STANDARD_MODELS, new_run
from web.core import library as catalog
from web.core.background import submit_ocr, watch_ocr
from web.core.book_manager import apply_edits, page_choices, read_json, write_json
from web.core.drafts import conflict_choices, recover_conflict, restore_all, restore_current, save_payload
from web.core.exporter import downloads, save_revision
from web.core.importer import inspect_upload, page_selection
from web.core.ocr_engine import load_book, open_book
from web.core.runner import ProcessManager, worker_command
from web.core.settings import preferences
from web.core.visual_renderer import file_url, formatted_view, reader_html

from .components import model_picker, terminal_controls

_open_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="saved-book")
_open_slots = BoundedSemaphore(2)
_navigation_lock = Lock()


def build_ocr_tab(demo, tabs, latest_button):
    state = gr.State(None)
    result_key = gr.State(None)
    latest_key = gr.State(None)
    payload = gr.Textbox(visible=False)
    with gr.Column(elem_id="screen-library", elem_classes=["v2-screen"]):
        with gr.Row(elem_id="library-row", equal_height=False):
            library = gr.Dropdown(
                label="مكتبة الكتب",
                choices=catalog.choices(catalog.filtered()),
                value=None,
                interactive=True,
                scale=5,
                elem_id="book-library",
            )
            resume = gr.Button("متابعة القراءة", scale=1, min_width=145, elem_classes=["replace-book"])
            retry_open = gr.Button("إعادة المحاولة", visible=False, scale=1, elem_classes=["replace-book"])
            cancel_open = gr.Button("إلغاء الفتح", scale=1, interactive=False)
            reload_library = gr.Button("تحديث المكتبة", scale=1, min_width=128, elem_id="v2-reload-library")

        open_status = gr.Markdown("اختر كتاباً للمتابعة.")
        with gr.Row():
            search = gr.Textbox(label="بحث في المكتبة", placeholder="عنوان، مؤلف، تصنيف أو معرف", rtl=True)
            scope = gr.Dropdown(
                [("المكتبة", "active"), ("الأرشيف", "archived"), ("سلة المحذوفات", "deleted"), ("الكل", "all")],
                value="active",
                label="المجموعة",
            )
            sort = gr.Dropdown(
                [("الأحدث", "recent"), ("العنوان", "title"), ("عدد الصفحات", "pages")], value="recent", label="الفرز"
            )
            category_filter = gr.Textbox(label="تصفية التصنيف")
            favorites = gr.Checkbox(label="المفضلة فقط", value=False)
            grid = gr.Checkbox(label="عرض البطاقات", value=True)
        cards = gr.HTML(catalog.cards(catalog.filtered()), js_on_load=None, elem_id="v2-library-cards")
        open_bridge = gr.Textbox(elem_id="v2-open-bridge", elem_classes=["v2-bridge"], show_label=False)
        bridge = gr.Textbox(elem_id="v2-book-bridge", elem_classes=["v2-bridge"], show_label=False)
        with gr.Accordion("تفاصيل الكتاب المحدد وإدارته", open=False):
            details = gr.Markdown()
            book_title = gr.Textbox(label="عنوان الكتاب المحفوظ", rtl=True)
            with gr.Row():
                author = gr.Textbox(label="المؤلف")
                category = gr.Textbox(label="التصنيف")
                tags = gr.Textbox(label="الوسوم")
                favorite = gr.Checkbox(label="مفضل")
            with gr.Row():
                save_meta = gr.Button("حفظ البيانات التعريفية")
                archive_book = gr.Button("أرشفة")
                trash_book = gr.Button("نقل إلى السلة")
                restore_book = gr.Button("استعادة إلى المكتبة")
            with gr.Row():
                reprocess_range = gr.Textbox(label="نطاق إعادة القراءة", placeholder="1-5")
                reprocess_btn = gr.Button("إعادة قراءة الصفحات في كتاب جديد", elem_classes=["replace-book"])
    with gr.Column(elem_id="screen-import", elem_classes=["v2-screen"]):
        with gr.Row():
            import_level = gr.Radio(
                [("مبسط", "simple"), ("متقدم", "advanced")],
                value="simple",
                label="طريقة الإعداد",
                elem_id="v2-import-level",
            )
            profile = gr.Dropdown(
                [("النموذج المفضل", "preferred"), ("قارئ v1", "v1"), ("قارئ v1-int8", "v1-int8")],
                value="preferred",
                label="ملف إعدادات القراءة",
                elem_classes=["v2-simple"],
                info="اختبار محلي صغير على سطرين: CER=0% للنموذجين؛ 28.2 و31.1 سطر/ثانية. لا يمثل الكتب كاملة.",
            )
        with gr.Accordion("معالجة ملف جديد", open=True, elem_id="ocr-settings") as settings, gr.Row(equal_height=False):
            with gr.Column(scale=3, min_width=270, elem_classes=["v2-advanced"]):
                default_model = preferences()["model"]
                version = gr.Radio(
                    list(STANDARD_MODELS),
                    value=default_model if default_model in STANDARD_MODELS else "v1",
                    label="نموذج القراءة القياسي",
                    info="v1 أوزان FP16، وv1-int8 نسخة مكممة INT8. الدقة والسرعة تعتمد على المرجع والجهاز.",
                )
                custom = model_picker(
                    "نموذج مخصص له الأولوية", value=default_model if default_model not in STANDARD_MODELS else None
                )
                refresh = gr.Button("تحديث النماذج", size="sm")
            with gr.Column(scale=7, min_width=300), gr.Tabs():
                with gr.Tab("كتاب PDF", render_children=True):
                    with gr.Row():
                        pdf = gr.File(label="ملف الكتاب", file_types=[".pdf"], type="filepath", min_width=205)
                        with gr.Column(scale=2, min_width=245):
                            title = gr.Textbox(label="عنوان الكتاب", placeholder="يُستخدم اسم الملف تلقائياً", rtl=True)
                            with gr.Row():
                                page_range = gr.Textbox(
                                    label="نطاق الصفحات",
                                    placeholder="1-20,25",
                                    info="فارغ لجميع الصفحات. الأرقام تشير إلى مواضع PDF الفعلية.",
                                    elem_classes=["studio-ltr"],
                                    min_width=135,
                                )
                                workers = gr.Slider(
                                    1,
                                    MAX_WORKERS,
                                    value=preferences()["workers"],
                                    step=1,
                                    label="عمليات المعالجة",
                                    info="عمليات CPU متوازية. زيادة العدد ترفع استهلاك RAM.",
                                    elem_classes=["v2-advanced"],
                                    min_width=135,
                                )
                    with gr.Row():
                        preview_page = gr.Number(value=1, minimum=1, precision=0, label="رقم صفحة المعاينة")
                        parity = gr.Radio(
                            [("الكل", "all"), ("فردية", "odd"), ("زوجية", "even")], value="all", label="تصفية الصفحات"
                        )
                        read_mode = gr.Radio(
                            [("OCR من صورة الصفحة", "ocr"), ("استخراج طبقة PDF النصية", "native")],
                            value="ocr",
                            label="طريقة القراءة",
                        )
                    visual_selection = gr.Dropdown(
                        choices=[],
                        multiselect=True,
                        label="اختيار الصفحات من القائمة",
                        info="يمكن البحث برقم الصفحة أو استخدام حقل النطاق مباشرة.",
                    )
                    with gr.Row():
                        pdf_preview = gr.Image(label="معاينة قبل القراءة", interactive=False, height=270)
                        pdf_info = gr.Markdown()
                    with gr.Accordion("ترقيم الصفحات والتصدير", open=False, elem_classes=["v2-advanced"]):
                        breaks = gr.Checkbox(value=True, label="الحفاظ على فواصل الصفحات")
                        separator = gr.Textbox(
                            label="فاصل الصفحات في TXT",
                            value="--- ص {page} | مطبوع {printed_page} ---",
                            info="يدعم {page} و {printed_page}. يمسح الحقل لإلغاء الفاصل.",
                        )
                    read_pdf = gr.Button("تحويل الكتاب", variant="primary", elem_classes=["replace-book"])
                    read_sample = gr.Button("قراءة صفحة المعاينة", elem_classes=["replace-book"])
                with gr.Tab("قراءة صورة", render_children=True):
                    image = gr.File(label="صورة الصفحة أو السطر", file_types=["image"], type="filepath")
                    image_preview = gr.Image(label="معاينة الصورة", interactive=False, height=220)
                    image_info = gr.Markdown()
                    with gr.Row():
                        whole = gr.Checkbox(
                            value=True, label="صفحة كاملة", info="حلل التخطيط أو اقرأ السطر والصورة الجزئية."
                        )
                        no_crop = gr.Checkbox(
                            value=False, label="تعطيل القص التلقائي", interactive=False, elem_classes=["v2-advanced"]
                        )
                        no_split = gr.Checkbox(
                            value=False, label="تعطيل تقسيم الأسطر", interactive=False, elem_classes=["v2-advanced"]
                        )
                    read_image = gr.Button("قراءة الصورة", variant="primary", elem_classes=["replace-book"])
        import_status = gr.Markdown("اختر ملفاً للمعالجة.")
        open_result = gr.Button(
            "فتح نتيجة المعالجة", variant="primary", interactive=False, elem_classes=["replace-book"]
        )
        log = terminal_controls("سجل القراءة والتصدير", lines=4)
    with gr.Column(elem_id="screen-editor", elem_classes=["v2-screen"]):
        draft_bridge = gr.Textbox(elem_id="v2-draft-bridge", elem_classes=["v2-bridge"], show_label=False)
        page_bridge = gr.Textbox(elem_id="v2-page-bridge", elem_classes=["v2-bridge"], show_label=False)
        draft_status = gr.Markdown(elem_id="v2-draft-status")
        status = gr.Textbox(
            label="حالة التحرير",
            interactive=False,
            elem_id="reader-status",
            show_label=False,
            value="ارفع ملفاً جديداً أو اختر كتاباً محفوظاً من المكتبة.",
        )
        # Keep controls mounted so the first Gradio update reaches every child.
        with gr.Column(elem_id="book-workspace"):
            with gr.Row(elem_classes=["reader-nav"]):
                prev = gr.Button("السابق", scale=1, min_width=90)
                page_select = gr.Dropdown(
                    choices=[], value=None, label="الصفحة", show_label=False, interactive=True, scale=3
                )
                following = gr.Button("التالي", scale=1, min_width=90)
                save = gr.Button("حفظ التعديلات وتصديرها", variant="primary", scale=2, min_width=195, elem_id="v2-save")
                cancel_save = gr.Button("إيقاف الحفظ", elem_id="v2-cancel-save")
                approve = gr.Button("اعتماد الصفحة", elem_id="v2-approve")
            review_status = gr.Markdown()
            with gr.Row():
                page_state_choice = gr.Dropdown(
                    list(catalog.PAGE_STATES), value="تمت القراءة الآلية", label="حالة الصفحة"
                )
                save_page_state = gr.Button("حفظ حالة المراجعة")
            with gr.Tabs():
                with gr.Tab("المعاينة والتحرير", render_children=True):
                    view = gr.HTML(EMPTY_READER, elem_id="reader-view", js_on_load=None)
                with gr.Tab("الكتاب بالتنسيق الكامل", render_children=True) as format_tab:
                    load_format = gr.Button("تحميل التنسيق الكامل")
                    formatted = gr.HTML(EMPTY_BOOK, js_on_load=None)
            files = gr.HTML(elem_id="book-downloads", js_on_load=None)
            with gr.Accordion("إصدارات النص والمقارنة", open=False):
                revision_pick = gr.Dropdown(choices=[], label="المراجعة")
                compare_btn = gr.Button("مقارنة الصفحة بالمراجعة المختارة")
                comparison = gr.Textbox(label="الفروق", lines=8, interactive=False)
                restore_confirm = gr.Checkbox(label="أوافق على إنشاء مراجعة جديدة من النسخة المختارة")
                restore_revision = gr.Button("استعادة كمراجعة جديدة")
                draft_pick = gr.Dropdown(choices=[], label="مسودات الصفحة السابقة والمتعارضة")
                retrieve_confirm = gr.Checkbox(label="أريد تطبيق المسودة المختارة على النص الحالي")
                retrieve_draft = gr.Button("استرجاع المسودة المختارة")
            with gr.Accordion("تصدير نسخة أو نطاق صفحات", open=False):
                export_mode = gr.Radio(
                    [("آخر نسخة محفوظة", "corrected"), ("النسخة الأولى", "original"), ("الصفحات المعتمدة", "approved")],
                    value="corrected",
                    label="نوع النص",
                )
                export_range = gr.Textbox(label="النطاق الاختياري", placeholder="1-10,12")
                export_breaks = gr.Checkbox(value=True, label="فواصل الصفحات")
                include_images = gr.Checkbox(
                    value=True,
                    label="تضمين الصور والأشكال في صيغ الكتاب",
                    info="يظل PDF القابل للبحث محتفظاً بصورة الصفحة.",
                )
                with gr.Row():
                    customize = gr.Checkbox(label="تخصيص تنسيق HTML وEPUB وDOCX", value=False)
                    from web.core.export_format import FONT_FILES

                    export_font = gr.Dropdown(list(FONT_FILES), value="Amiri", label="الخط")
                    export_size = gr.Number(value=16, minimum=8, maximum=30, label="الحجم (نقطة)")
                    export_margin = gr.Number(value=20, minimum=5, maximum=35, label="الهوامش (مم)")
                preview_export = gr.Button("معاينة أول صفحة من التصدير")
                export_preview = gr.HTML(js_on_load=None)
                export_selected = gr.Button("تجهيز ملفات التصدير")
                extra_downloads = gr.HTML(js_on_load=None)
                export_status = gr.Textbox(label="حالة التصدير", interactive=False)
            with gr.Accordion("المخرجات الأصلية قبل التصحيح", open=False, elem_id="original-files"):
                originals = gr.HTML(js_on_load=None)

    filters = [search, scope, sort, category_filter, favorites, grid]

    def library_update(query, group, order, cat, starred, grid_view, selected=None):
        items = catalog.filtered(query or "", group, order, cat or "", starred)
        keys = [r["id"] for r in items]
        dropdown = gr.update(choices=catalog.choices(items))
        if selected is not None and selected not in keys:
            dropdown["value"] = None
        return dropdown, catalog.cards(items, grid_view)

    def refresh_cards(query, group, order, cat, starred, grid_view):
        items = catalog.filtered(query or "", group, order, cat or "", starred)
        return gr.update(choices=catalog.choices(items)), catalog.cards(items, grid_view)

    # Every new browser session needs a current catalogue even when the app
    # has been running for days. Refresh without setting the selected ID.
    demo.load(refresh_cards, filters, [library, cards], queue=False, show_progress="hidden")
    gr.on(
        [reload_library.click, *[f.change for f in filters]],
        library_update,
        [*filters, library],
        [library, cards],
        show_progress="hidden",
        trigger_mode="always_last",
    )

    def chosen_details(key):
        row = next((r for r in catalog.entries() if r["id"] == key), None)
        if not row:
            return "اختر كتاباً.", "", "", "", "", False
        text = "\n".join(
            [
                f"**{html.escape(row['title'])}**",
                f"- المعرف {row['id']}",
                f"- الملف {html.escape(row['source'])} · {row['type']} · {row['size'] / 1e6:.2f} MB",
                f"- الصفحات {row['count']} · آخر موضع {row['current'] + 1}",
                f"- المراجعات {row['revisions']} · التصحيحات {row['corrections']} · الاعتماد {row['progress']}%",
                f"- النموذج {html.escape(row['model'] or 'غير مسجل')} · آخر تعديل {row['modified']}",
            ]
        )
        return text, row["title"], row["author"], row["category"], row["tags"], row["favorite"]

    library.change(
        chosen_details, library, [details, book_title, author, category, tags, favorite], show_progress="hidden"
    )

    def select_card(key):
        key = key.split("|", 1)[0]
        catalog.book_directory(key)
        return gr.update(
            choices=catalog.choices(catalog.entries()), value=key
        ), f'<span data-screen="library" data-time="{time.monotonic()}"></span>'

    bridge.change(select_card, bridge, [library, tabs], queue=False)

    def edit_metadata(key, title, author, category, tags, favorite):
        if not title.strip():
            return "أدخل عنواناً."
        catalog.modify(key, title=title.strip(), author=author, category=category, tags=tags, favorite=favorite)
        return "حُفظت البيانات التعريفية."

    save_meta.click(edit_metadata, [library, book_title, author, category, tags, favorite], open_status).then(
        library_update, [*filters, library], [library, cards], show_progress="hidden"
    )

    def change_status(key, status):
        catalog.modify(key, status=status)
        return "تم تحديث حالة الكتاب."

    for btn, mode in [(archive_book, "archived"), (trash_book, "deleted"), (restore_book, "active")]:
        btn.click(lambda key, mode=mode: change_status(key, mode), library, open_status).then(
            library_update, [*filters, library], [library, cards], show_progress="hidden"
        )

    def latest():
        rows = [r for r in catalog.entries() if r["status"] == "active"]
        key = rows[0]["id"] if rows else None
        return (
            gr.update(choices=catalog.choices(rows), value=key),
            f'<span data-screen="library" data-time="{time.monotonic()}"></span>',
            key,
        )

    whole.change(lambda enabled: [gr.update(interactive=not enabled)] * 2, whole, [no_crop, no_split], queue=False)

    def apply_profile(value):
        model = preferences()["model"] if value == "preferred" else value
        return (model, None) if model in STANDARD_MODELS else ("v1", model)

    profile.change(apply_profile, profile, [version, custom], queue=False)

    def import_mode(level, selected):
        if level == "advanced":
            return [gr.skip()] * 5
        return [preferences()["workers"], False, False, *apply_profile(selected)]

    import_level.change(
        import_mode,
        [import_level, profile],
        [workers, no_crop, no_split, version, custom],
        queue=False,
    )

    def store_draft(data):
        try:
            if not preferences()["autosave"]:
                return "الحفظ التلقائي معطل من الإعدادات."
            return save_payload(data)
        except Exception as exc:
            return f"تعذّر حفظ المسودة. {exc}"

    draft_bridge.change(store_draft, draft_bridge, draft_status, queue=False, show_progress="hidden")

    def approval(book, changes):
        if book is None:
            return "افتح كتاباً أولاً."
        if changes:
            apply_edits(book, changes)
        if book.dirty:
            return "احفظ التعديلات وصدّر المراجعة أولاً."
        page = book.pages[book.current].name
        catalog.set_page_state(book.directory.name, page, "معتمدة", book.revision)
        return f"الصفحة {book.current + 1} معتمدة."

    def approve_current(book, changes):
        if not book:
            return "افتح كتاباً أولاً.", gr.skip()
        return approval(book, changes), catalog.page_status(
            catalog.metadata(book.directory.name), book.pages[book.current].name
        )

    approve.click(
        approve_current,
        [state, payload],
        [review_status, page_state_choice],
        js="(state)=>[state,window.waraqaCapture()]",
        queue=False,
    )

    def stop_save(book):
        active = ProcessManager._active
        if book is None or not active or not active.record or active.record.kind != "حفظ مراجعة":
            return "لا توجد عملية حفظ جارية لهذا الكتاب."
        if not Path(active.record.output).is_relative_to(book.directory):
            return "عملية الحفظ الجارية تخص كتاباً آخر."
        return ProcessManager.stop(operation=active.record.id)

    cancel_save.click(stop_save, state, status, queue=False)

    def change_page_state(book, status, changes):
        if not book:
            return "افتح كتاباً.", gr.skip()
        if status == "معتمدة":
            message = approval(book, changes)
        else:
            apply_edits(book, changes)
            if book.dirty and status == "تمت المراجعة":
                return "احفظ النص الحالي قبل إعلان المراجعة مكتملة.", gr.skip()
            catalog.set_page_state(book.directory.name, book.pages[book.current].name, status, book.revision)
            message = "حُفظت حالة الصفحة."
        value = catalog.page_status(catalog.metadata(book.directory.name), book.pages[book.current].name)
        return message, value

    save_page_state.click(
        change_page_state,
        [state, page_state_choice, payload],
        [review_status, page_state_choice],
        js="(state,status)=>[state,status,window.waraqaCapture()]",
        queue=False,
    )

    def export_options(book, mode, spec, breaks, images, customize, font, size, margin):
        if not book:
            raise ValueError("افتح كتاباً من المكتبة أولاً.")
        options = None
        if customize:
            from web.core.export_format import validate_format

            font, size, margin = validate_format(font, size, margin)
            options = {"font": font, "size": size, "margin": margin}
        return {
            "book": book.directory.name,
            "mode": mode,
            "pages": spec or "",
            "breaks": breaks,
            "images": images,
            "format": options,
        }

    def export_subset(book, mode, spec, breaks, images, customize, font, size, margin):
        try:
            data = export_options(book, mode, spec, breaks, images, customize, font, size, margin)
            with ProcessManager("تصدير صفحات", book.title) as job:
                dest = new_run("export")
                job.record.output = dest
                snapshot = dest / "request.json"
                write_json(snapshot, data)
                for output in job.run(worker_command("--export-selection", snapshot)):
                    yield "", output
                names = [
                    "book.txt",
                    "book.docx",
                    "book.epub",
                    "book.md",
                    "book.html",
                    "book.jsonl",
                    "book.json",
                    "book.csv",
                    "book.alto.xml",
                    "book.hocr",
                    "searchable.pdf",
                ]
                links = "".join(
                    f'<a download href="{html.escape(file_url(dest / name), quote=True)}">{name}</a>'
                    for name in names
                    if (dest / name).is_file()
                )
                yield '<div class="ws-downloads">' + links + "</div>", "تم التصدير."
        except Exception as exc:
            yield "", f"تعذّر التصدير. {exc}"

    def preview_subset(*args):
        try:
            from web.core.selection_export import preview_selection

            return preview_selection(export_options(*args))
        except Exception as exc:
            return "<p>" + html.escape(str(exc)) + "</p>"

    export_inputs = [
        state,
        export_mode,
        export_range,
        export_breaks,
        include_images,
        customize,
        export_font,
        export_size,
        export_margin,
    ]
    preview_export.click(preview_subset, export_inputs, export_preview, show_progress="minimal")
    export_selected.click(
        export_subset,
        export_inputs,
        [extra_downloads, export_status],
        concurrency_limit=None,
    )

    def page_result(book, message, *, load_choices=False):
        mark = catalog.metadata(book.directory.name)
        page_state = catalog.page_status(mark, book.pages[book.current].name)
        selection = gr.update(value=book.current)
        if load_choices:
            selection["choices"] = page_choices(book)
        return {
            state: book,
            view: reader_html(book),
            status: message,
            page_select: selection,
            prev: gr.update(interactive=book.current > 0),
            following: gr.update(interactive=book.current + 1 < len(book.pages)),
            review_status: f"حالة الصفحة · {page_state}",
            page_state_choice: page_state,
            draft_pick: gr.update(choices=conflict_choices(book), value=None),
        }

    def display(book, message):
        def links(directory):
            return (
                '<div class="ws-downloads">'
                + "".join(
                    f'<a href="{html.escape(file_url(path), quote=True)}" download>{html.escape(Path(path).name)}</a>'
                    for path in downloads(directory)
                )
                + "</div>"
            )

        return {
            **page_result(book, message, load_choices=True),
            formatted: EMPTY_BOOK,
            files: links(book.output),
            originals: links(book.directory / "exports") if book.revision != "exports" else "",
            revision_pick: gr.update(
                choices=["exports"]
                + [
                    p.name
                    for p in sorted(book.directory.glob("revision-*"))
                    if (p / "book.html").is_file() and (p / "pages").is_dir()
                ],
                value=book.revision,
            ),
            settings: gr.update(open=False),
            tabs: f'<span data-screen="editor" data-time="{time.monotonic()}"></span>',
        }

    def process(*args):
        try:
            yield {import_status: "جارٍ تسجيل طلب المعالجة…"}
            operation = submit_ocr(*args)
        except Exception as exc:
            yield {import_status: f"تعذّر تسجيل المهمة. {exc}"}
            return
        for text, book in watch_ocr(operation):
            if book is not None:
                message = f"تمت قراءة {len(book.pages)} صفحة. افتح نتيجة المعالجة أو تابع من المكتبة."
                yield {
                    import_status: message,
                    open_status: message,
                    log: text,
                    result_key: book.directory.name,
                    open_result: gr.update(interactive=True),
                }
            else:
                last = text.strip().splitlines()[-1]
                current = text.splitlines()[0]
                yield {
                    log: text,
                    status: last if last.startswith("⚠") else current,
                    import_status: last if last.startswith("⚠") else current,
                }

    def process_image(upload, whole_page, crop, split, model, custom_path):
        try:
            inspect_upload(upload, duplicates=False)
        except Exception as exc:
            yield {import_status: f"تعذّر فحص الصورة. {exc}"}
            return
        yield from process(upload, "", 1, model, custom_path, True, "", "", whole_page, crop, split)

    def preview_upload(upload, number=1):
        try:
            pic, total, message = inspect_upload(upload, number)
            return pic, message
        except Exception as exc:
            return None, f"تعذّرت المعاينة. {exc}"

    def prepare_pdf(upload):
        try:
            pic, total, message = inspect_upload(upload, 1)
            return (
                pic,
                message,
                gr.update(maximum=total, value=1),
                gr.update(choices=list(range(1, total + 1)), value=[]),
            )
        except Exception as exc:
            return None, f"تعذّرت المعاينة. {exc}", gr.update(value=1, maximum=None), gr.update(choices=[], value=[])

    pdf.change(prepare_pdf, pdf, [pdf_preview, pdf_info, preview_page, visual_selection], show_progress="hidden")
    visual_selection.change(
        lambda items: ",".join(str(i) for i in sorted(items or [])), visual_selection, page_range, queue=False
    )
    gr.on(
        [preview_page.change],
        preview_upload,
        [pdf, preview_page],
        [pdf_preview, pdf_info],
        show_progress="hidden",
    )
    image.change(preview_upload, image, [image_preview, image_info], show_progress="hidden")

    def pdf_process(
        upload, spec, workers, version, custom, breaks, title, separator, parity, number, read_mode, sample=False
    ):
        try:
            _, total, _ = inspect_upload(upload, number, duplicates=False)
            selected = page_selection(str(int(number)) if sample else spec, total, "all" if sample else parity)
        except Exception as exc:
            yield {import_status: f"تعذّر بدء القراءة. {exc}"}
            return
        yield from process(
            upload,
            ",".join(map(str, selected)),
            workers,
            version,
            custom,
            breaks,
            title,
            separator,
            False,
            False,
            False,
            read_mode,
        )

    def sample_process(*args):
        yield from pdf_process(*args, sample=True)

    def reprocess(key, spec):
        try:
            info = next(r for r in catalog.entries() if r["id"] == key)
            src = catalog.book_directory(key) / Path(info["source"]).name
            if src.suffix.lower() == ".pdf":
                yield from pdf_process(
                    str(src),
                    spec,
                    preferences()["workers"],
                    "v1",
                    None,
                    True,
                    info["title"] + " — إعادة قراءة",
                    info["separator"],
                    "all",
                    1,
                    "ocr",
                )
            else:
                yield from process_image(str(src), True, False, False, "v1", None)
        except Exception as exc:
            yield {open_status: f"تعذرت إعادة القراءة. {exc}"}

    def resume_reading(key):
        started = time.monotonic()
        try:
            directory = catalog.book_directory(key)
            title = catalog.metadata(key).get("title") or read_json(directory / "studio.json")["title"]
        except (ValueError, OSError, KeyError):
            title = str(key or "")
        yield {
            status: "جارٍ فتح الكتاب المحفوظ…",
            open_status: "جارٍ فتح " + html.escape(title) + "…",
            resume: gr.update(interactive=False),
            retry_open: gr.update(visible=False),
            cancel_open: gr.update(interactive=True),
        }
        try:
            if not _open_slots.acquire(blocking=False):
                raise TimeoutError("طلبات فتح الكتب السابقة لم تنته بعد.")

            def prepare():
                book = open_book(key)
                message = "تم فتح آخر نسخة محفوظة."
                if book.dirty:
                    message = "توجد تعديلات مسترجعة أو إصلاح لترتيب الأسطر. راجعها ثم احفظ لتحديث ملفات التنزيل."
                return display(book, message)

            future = _open_pool.submit(prepare)
            future.add_done_callback(lambda _: _open_slots.release())
            result = future.result(timeout=20)
            logging.getLogger("waraqa.reader").info("opened %s in %.3fs", key, time.monotonic() - started)
            catalog.mark_open(key)
            yield {
                **result,
                open_status: "تم فتح الكتاب.",
                resume: gr.update(interactive=True),
                cancel_open: gr.update(interactive=False),
            }
        except Exception:
            logging.getLogger("waraqa.reader").exception("open failed: %s", key)
            yield {
                status: "تعذّر فتح الكتاب. تحقق من ملفات المراجعة والمصدر ثم أعد المحاولة.",
                open_status: "تعذّر فتح الكتاب. اختر إعادة المحاولة.",
                retry_open: gr.update(visible=True),
                resume: gr.update(interactive=True),
                cancel_open: gr.update(interactive=False),
            }

    def load_formatted(book):
        if book is None:
            return EMPTY_BOOK
        try:
            return formatted_view(book.output / "book.html")
        except Exception:
            logging.getLogger("waraqa.reader").exception("formatted view failed")
            return "تعذّر تحميل النسخة المنسقة."

    def navigate(book, changes, selected, offset=0):
        # A direct request avoids a queue round trip. Serialize state changes from rapid clicks.
        with _navigation_lock:
            return navigate_page(book, changes, selected, offset)

    def navigate_page(book, changes, selected, offset):
        previous = book.current if book else None
        try:
            apply_edits(book, changes)
            save_payload(changes)
            target = book.current + offset if offset else int(selected)
            target = max(0, min(target, len(book.pages) - 1))
            book.pages[target]  # Validate before changing the current position.
            book.current = target
            restore_current(book)
            result = page_result(book, "تعديلات غير مصدّرة · اضغط حفظ وتصدير." if book.dirty else "جاهز للقراءة.")
            book.remember_position()
            return result
        except Exception as exc:
            if book is not None:
                book.current = previous
            return {status: f"⚠ {exc}", page_select: gr.update(value=book.current if book else None)}

    def export(book, changes):
        try:
            apply_edits(book, changes)
            save_payload(changes)
            restore_all(book)
            for text in save_revision(book):
                yield {status: "جارٍ تصدير النسخة المصححة…", log: text}
            result = text.strip().splitlines()[-1]
            yield display(book, f"تم حفظ المراجعة وتصدير الملفات. {result}")
        except Exception as exc:
            yield {status: f"⚠ {exc}"}

    def old_revision(book, revision):
        if (
            not book
            or not revision
            or Path(revision).name != revision
            or not (revision == "exports" or revision.startswith("revision-"))
        ):
            raise ValueError("اختر مراجعة من الكتاب.")
        return load_book(book.directory, book.title, book.page_breaks, book.separator, book.source, revision)

    def compare(book, revision, changes):
        import difflib

        try:
            apply_edits(book, changes)
            old = old_revision(book, revision)
            before = [line.text for line in old.pages[book.current].lines]
            after = [line.text for line in book.pages[book.current].lines]
            return (
                "\n".join(difflib.unified_diff(before, after, fromfile=revision, tofile="الحالية", lineterm=""))
                or "لا فروق نصية."
            )
        except Exception as exc:
            return str(exc)

    def restore(book, revision, confirmed, changes):
        try:
            if not confirmed:
                raise ValueError("أكد إنشاء المراجعة الجديدة أولاً.")
            if book.dirty or (changes and json.loads(changes).get("edits")):
                raise ValueError("احفظ المسودة الحالية قبل استعادة مراجعة.")
            prior = old_revision(book, revision)
            prior.revision = book.revision
            prior.current = min(book.current, len(prior.pages) - 1)
            prior.edited_pages = set(range(len(prior.pages)))
            prior.dirty_pages = set(prior.edited_pages)
            prior.dirty = True
            for _ in save_revision(prior):
                yield {status: "جارٍ إنشاء مراجعة مستعادة…"}
            yield display(prior, "حُفظت مراجعة جديدة من الإصدار المختار.")
        except Exception as exc:
            yield {status: str(exc)}

    def retrieve(book, key, confirmed, changes):
        try:
            if not confirmed:
                raise ValueError("أكد استرجاع المسودة أولاً.")
            if changes:
                save_payload(changes)
                apply_edits(book, changes)
            recover_conflict(book, key)
            return page_result(book, "استُعيدت المسودة. راجع النص واحفظ التعديلات عند الانتهاء.")
        except Exception as exc:
            return {status: f"⚠ {exc}"}

    page_outputs = [state, view, status, page_select, prev, following, review_status, page_state_choice, draft_pick]
    outputs = [
        *page_outputs,
        formatted,
        files,
        originals,
        library,
        settings,
        log,
        tabs,
        import_status,
        open_status,
        revision_pick,
        result_key,
        open_result,
    ]
    options = dict(concurrency_id="reader", concurrency_limit=1, show_progress="hidden")
    pdf_inputs = [pdf, page_range, workers, version, custom, breaks, title, separator, parity, preview_page, read_mode]
    submit_options = dict(
        concurrency_id="ocr-submit", concurrency_limit=None, show_progress="hidden", trigger_mode="once"
    )
    for event in [
        read_pdf.click(pdf_process, pdf_inputs, outputs, **submit_options),
        read_sample.click(sample_process, pdf_inputs, outputs, **submit_options),
        reprocess_btn.click(reprocess, [library, reprocess_range], outputs, **submit_options),
        read_image.click(process_image, [image, whole, no_crop, no_split, version, custom], outputs, **submit_options),
    ]:
        event.then(refresh_cards, filters, [library, cards], show_progress="hidden")
    latest_event = latest_button.click(latest, outputs=[library, tabs, latest_key], queue=False).then(
        resume_reading,
        latest_key,
        [*outputs, resume, retry_open, cancel_open],
        concurrency_id="book-open",
        show_progress="hidden",
    )
    open_event = gr.on(
        [resume.click, retry_open.click],
        resume_reading,
        library,
        [*outputs, resume, retry_open, cancel_open],
        concurrency_id="book-open",
        concurrency_limit=2,
        trigger_mode="once",
        show_progress="hidden",
    )
    result_event = open_result.click(
        lambda key: (
            gr.update(choices=catalog.choices(catalog.entries()), value=key),
            f'<span data-screen="library" data-time="{time.monotonic()}"></span>',
        ),
        result_key,
        [library, tabs],
        queue=False,
    ).then(
        resume_reading,
        result_key,
        [*outputs, resume, retry_open, cancel_open],
        concurrency_id="book-open",
        show_progress="hidden",
    )
    def open_task_book(value):
        key = value.split("|", 1)[0]
        for update in resume_reading(key):
            update[library] = gr.update(choices=catalog.choices(catalog.entries()), value=key)
            yield update

    task_open_event = open_bridge.change(
        open_task_book,
        open_bridge,
        [*outputs, resume, retry_open, cancel_open],
        concurrency_id="book-open",
        concurrency_limit=2,
        trigger_mode="once",
        show_progress="hidden",
    )
    cancel_open.click(
        lambda: (
            "أُلغي طلب الفتح.",
            "أُلغي طلب الفتح.",
            gr.update(interactive=True),
            gr.update(visible=True),
            gr.update(interactive=False),
        ),
        outputs=[status, open_status, resume, retry_open, cancel_open],
        cancels=[open_event, latest_event, result_event, task_open_event],
        queue=False,
    )
    gr.on(
        [format_tab.select, load_format.click],
        load_formatted,
        state,
        formatted,
        show_progress="minimal",
        concurrency_id="format",
        concurrency_limit=1,
    )
    nav_inputs = [state, payload, page_select]
    nav_js = "(state, unused, selected) => [state, window.waraqaCapture(), selected]"
    navigation = dict(queue=False, show_progress="hidden", trigger_mode="once")
    page_select.input(navigate, nav_inputs, page_outputs, js=nav_js, **navigation)
    page_bridge.change(
        lambda book, changes, key: navigate(book, changes, key.split("|", 1)[0]),
        [state, payload, page_bridge],
        page_outputs,
        js=nav_js,
        **navigation,
    )
    prev.click(lambda b, p, i: navigate(b, p, i, -1), nav_inputs, page_outputs, js=nav_js, **navigation)
    following.click(lambda b, p, i: navigate(b, p, i, 1), nav_inputs, page_outputs, js=nav_js, **navigation)
    save.click(export, [state, payload], outputs, js="(state) => [state, window.waraqaBeginSave()]", **options)
    compare_btn.click(
        compare,
        [state, revision_pick, payload],
        comparison,
        js="(state,revision)=>[state,revision,window.waraqaCapture()]",
        show_progress="minimal",
    )
    restore_revision.click(
        restore,
        [state, revision_pick, restore_confirm, payload],
        outputs,
        js="(state,revision,confirmed)=>[state,revision,confirmed,window.waraqaCapture()]",
        **options,
    )
    retrieve_draft.click(
        retrieve,
        [state, draft_pick, retrieve_confirm, payload],
        page_outputs,
        js="(state,key,confirmed)=>[state,key,confirmed,window.waraqaCapture()]",
        **options,
    )
    return custom, refresh, version, workers
