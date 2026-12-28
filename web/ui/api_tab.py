"""Controls and connection details for the local extraction API."""

from datetime import datetime
from html import escape

import gradio as gr

from web.api import control
from web.api.configuration import BASE_URL, Options, get_options, issue_key, model_choices, revoke_key
from web.core.task_records import task_records

from .jobs import book_button


def job_panel(jobs, recent):
    states = {
        "queued": "في الانتظار",
        "reading": "قراءة الصفحات",
        "formatting": "تنسيق النص",
        "saving": "حفظ الكتاب",
        "completed": "اكتمل",
        "failed": "فشل",
        "cancelled": "أُلغي",
    }
    rows = []
    for job in jobs:
        stage = states.get(job["stage"], "تهيئة المحرك")
        count = job["pages"]
        total = job["total"]
        progress = f'<progress value="{count}" max="{total}" aria-label="تقدم القراءة"></progress>' if total else ""
        label = f"{count} / {total}" if total else str(count)
        eta = job["eta_seconds"]
        remaining = f" · المتبقي نحو {eta} ث" if eta is not None else ""
        rows.append(
            f'<div class="api-job"><b>{stage}</b> · <bdi>{job["id"][:8]}</bdi> · '
            f"{escape(job['model'])}<br>{progress} {label} صفحة · {job['elapsed_seconds']:.0f} ث{remaining}</div>"
        )
    if not rows:
        rows.append("<p>لا توجد طلبات جارية أو منتظرة.</p>")
    records = []
    legacy = {}
    if any(j["state"] == "completed" and not j.get("book_id") for j in recent):
        legacy = {r["request"]["id"]: r["book"] for r in task_records() if r["request"] and r.get("complete")}
    for job in recent:
        book = job.get("book_id") or legacy.get(job["id"])
        action = book_button(book) if book else "—"
        stamp = datetime.fromtimestamp(job["stamp"]).strftime("%d/%m %H:%M")
        records.append(
            f"<tr><td>{stamp}</td><td><bdi>{job['id'][:8]}</bdi></td>"
            f"<td>{states.get(job['state'], '—')} {escape(job['error'])}</td>"
            f"<td>{job['pages']}</td><td>{job['seconds']:.1f} ث</td>"
            f"<td>{escape(job['model'])}</td><td>{action}</td></tr>"
        )
    history = (
        (
            '<div class="history-table"><table><thead><tr><th>الوقت</th><th>الطلب</th><th>الحالة</th>'
            "<th>صفحات</th><th>المدة</th><th>النموذج</th><th>الكتاب</th></tr></thead>"
            f"<tbody>{''.join(records)}</tbody></table></div>"
        )
        if records
        else ""
    )
    return "".join(rows), history


def build_api_tab(tab):
    options = get_options()
    with gr.Row():
        gr.Textbox(
            value=BASE_URL,
            label="Document Loader URL",
            interactive=False,
            buttons=["copy"],
            elem_classes=["studio-ltr"],
        )
        gr.Textbox(
            value="image/png, image/jpeg, image/webp, image/tiff",
            label="Supported Media MIME Types",
            interactive=False,
            buttons=["copy"],
            elem_classes=["studio-ltr"],
        )
    gr.Markdown("في Open WebUI اختر **External**، ثم انسخ العنوان والمفتاح. اترك Headers بقيمة {}.")
    with gr.Row():
        start = gr.Button("تشغيل الخدمة", variant="primary")
        stop = gr.Button("إيقاف الخدمة")
        restart = gr.Button("إعادة التشغيل")
        refresh = gr.Button("تحديث الحالة")
    summary = gr.Textbox(label="حالة الخدمة والموارد", interactive=False, lines=4)
    active = gr.HTML(js_on_load=None, elem_id="api-live-jobs")
    with gr.Row():
        selected = gr.Dropdown(choices=[], label="الطلب الجاري أو المنتظر", interactive=True)
        cancel = gr.Button("إلغاء طلب API المحدد", variant="stop", interactive=False)
        live = gr.Checkbox(value=True, label="تحديث تلقائي كل 3 ثوانٍ")
    with gr.Row():
        key = gr.Textbox(label="مفتاح API · انسخه عند الإصدار", buttons=["copy"], elem_classes=["studio-ltr"])
        issue = gr.Button("توليد أو تجديد المفتاح")
        revoke = gr.Button("إلغاء المفتاح")
        test = gr.Button("اختبار الاتصال")
    gr.Markdown("تجديد المفتاح يبطل المفتاح السابق فوراً. يُحفظ ملخص التحقق فقط.")
    feedback = gr.Textbox(label="نتيجة الإجراء", interactive=False)
    with gr.Accordion("إعدادات الاستخراج", open=True):
        with gr.Row():
            model = gr.Dropdown(
                [("المفضّل في الاستوديو", ""), *model_choices()[1:]],
                value=options.model,
                label="نموذج القراءة",
                interactive=True,
            )
            profile = gr.Radio(
                [("جودة عالية", "quality"), ("متوازن", "balanced"), ("سريع", "fast")],
                value=options.profile,
                label="دقة التحجيم",
            )
            mode = gr.Radio(
                [("تلقائي", "auto"), ("OCR", "ocr"), ("طبقة PDF", "native")], value=options.mode, label="طريقة القراءة"
            )
            output = gr.Radio([("Markdown", "markdown"), ("نص", "text")], value=options.output, label="الإخراج")
        with gr.Row():
            size = gr.Number(value=options.max_mb, minimum=1, maximum=512, precision=0, label="الحجم الأقصى MB")
            pages = gr.Number(value=options.max_pages, minimum=1, maximum=2000, precision=0, label="الصفحات القصوى")
            slots = gr.Radio([("واحدة", 1), ("اثنتان", 2)], value=options.concurrency, label="مهام متزامنة")
            keep = gr.Checkbox(
                value=options.save_books,
                label="حفظ PDF والصور في المكتبة",
                info="للمراجعة اليدوية. المعالجة المؤقتة هي الافتراضية.",
            )
        save = gr.Button("حفظ إعدادات API", variant="primary")
        reload_models = gr.Button("تحديث قائمة النماذج")
    gr.Markdown("### آخر طلبات API")
    recent = gr.HTML(js_on_load=None, elem_id="api-recent")
    timer = gr.Timer(3, active=False)

    def run(action):
        try:
            return action()
        except Exception as exc:
            return str(exc) if isinstance(exc, ValueError) else "تعذّر تنفيذ الإجراء. تحقق من حالة الخدمة."

    def update(selection):
        try:
            text, jobs, history = control.status()
            current, records = job_panel(jobs, history)
            choices = [(job["id"][:8], job["id"]) for job in jobs]
            ids = [job["id"] for job in jobs]
            value = selection if selection in ids else ids[0] if len(ids) == 1 else None
            return text, current, records, gr.update(choices=choices, value=value), gr.update(interactive=bool(ids))
        except Exception:
            return (
                "تعذر استرجاع الحالة. حدّثها بعد بدء الخدمة.",
                "",
                "",
                gr.update(choices=[], value=None),
                gr.update(interactive=False),
            )

    def change_key(create):
        try:
            if create:
                return issue_key(), "انسخ المفتاح الآن إلى Open WebUI."
            revoke_key()
            return "", "أُلغي المفتاح."
        except Exception:
            return gr.skip(), "تعذر تحديث المفتاح."

    def save_settings(model, profile, mode, output, keep, size, pages, slots):
        from web.api.configuration import save_options

        def apply():
            save_options(Options(model, profile, mode, output, keep, int(size), int(pages), int(slots)))
            return "حُفظت الإعدادات وستُطبّق على الطلب التالي."

        return run(apply)

    outputs = [summary, active, recent, selected, cancel]
    for button, action in [(start, control.start), (stop, control.stop), (restart, control.restart)]:
        button.click(lambda action=action: run(action), outputs=feedback).then(update, selected, outputs)
    cancel.click(lambda key: run(lambda: control.cancel_job(key)), selected, feedback, queue=False).then(
        update, selected, outputs
    )
    tab.select(lambda enabled: gr.update(active=enabled), live, timer, queue=False)
    live.change(lambda enabled: gr.update(active=enabled), live, timer, queue=False)
    gr.on(
        [tab.select, refresh.click, timer.tick],
        update,
        selected,
        outputs,
        queue=False,
        show_progress="hidden",
        trigger_mode="always_last",
    )
    issue.click(lambda: change_key(True), outputs=[key, feedback], api_visibility="private")
    revoke.click(lambda: change_key(False), outputs=[key, feedback], api_visibility="private")
    test.click(lambda key: run(lambda: control.probe(key)), inputs=key, outputs=feedback, api_visibility="private")
    save.click(save_settings, [model, profile, mode, output, keep, size, pages, slots], feedback)
    reload_models.click(lambda: gr.update(choices=[("المفضّل في الاستوديو", ""), *model_choices()[1:]]), outputs=model)
