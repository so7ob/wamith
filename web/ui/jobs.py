"""Persistent job monitor and explicit retries using the saved local source."""

import json
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import gradio as gr

from web.core.background import cancel_job, submit_ocr, watch_ocr
from web.core.exporter import downloads
from web.core.history import database, operation_log
from web.core.runner import stop_current_process
from web.core.task_records import task_records
from web.core.visual_renderer import file_url

from .history_tab import _table


def _elapsed(row):
    if row["request"]:
        return row["request"]["seconds"]
    if row["started"] == row["finished"] and row["book"]:
        return None
    end = datetime.fromisoformat(row["finished"]) if row["finished"] else datetime.now(timezone.utc)
    return max(0, (end - datetime.fromisoformat(row["started"])).total_seconds())


def book_button(key):
    return f'<button type="button" class="replace-book" data-open-book="{escape(key)}">فتح الكتاب</button>'


def jobs():
    records = task_records()
    rows = []
    picks = []
    by_id = {row["id"]: row for row in records}
    for r in records:
        status = r["status"]
        done, total = r["completed"], r["total"]
        elapsed = _elapsed(r)
        rate = done / elapsed if done and elapsed else None
        pct = f"{100 * done / total:.0f}%" if total and done is not None else "—"
        eta = f"{max(0, (total - done) / rate):.0f} ث" if status == "جارية" and total and rate else "—"
        rows.append(
            (
                r["id"],
                r["kind"],
                r["title"][:80],
                status,
                r["model"],
                f"{done}/{total}" if total else "—",
                pct,
                f"{elapsed:.1f} ث" if elapsed is not None else "—",
                f"{rate * 60:.1f}" if rate else "—",
                eta,
            )
        )
        picks.append((f"#{r['id']} · {r['title'][:45]} · {status}", r["id"]))

    def actions(operation):
        r = by_id[operation]
        buttons = f'<button type="button" data-job-id="{operation}">التفاصيل</button>'
        if r.get("complete") and r["source"].is_file():
            buttons += book_button(r["book"])
        return buttons

    return _table(
        [
            "الإجراءات",
            "المهمة",
            "النوع",
            "الكتاب / الوصف",
            "الحالة",
            "النموذج",
            "صفحات",
            "الإنجاز",
            "الوقت",
            "صفحة/دقيقة",
            "المتبقي",
        ],
        rows,
        actions=actions,
    ), gr.update(choices=picks)


def _details(row):
    info = [f"المهمة {row['id']} · {row['kind']} · {row['status']}", row["detail"]]
    if row.get("output_dir"):
        info.append(f"الكتاب {row['book']} · الإصدار {row['revision']}")
        info.append(f"الصفحات المحفوظة {row['completed']} من {row['total']} · النموذج {row['model'] or 'غير مسجل'}")
        info.append(f"المصدر {row['source'].name}" if row["source"].is_file() else "ملف المصدر غير موجود.")
    if row["request"]:
        request = row["request"]
        stamp = datetime.fromtimestamp(request["stamp"]).strftime("%Y-%m-%d %H:%M:%S")
        info.append(f"طلب API {request['id']} · HTTP {request['code']} · {stamp} · {request['seconds']:.2f} ث")
        info.append("مطابقة بالسجل حسب التوقيت والصفحات والنموذج." if row["inferred"] else "مرتبط بمعرّف الكتاب.")
        if row["status"] == "اكتملت":
            info.append("اكتملت القراءة. اعتماد الصفحات يتم في المحرر.")
    elif row["status"] == "مستوردة":
        info.append("النتيجة مستوردة من ملفات محفوظة. لا تتوفر مدة معالجة موثقة أو مطابقة فريدة لطلب API.")
    if row.get("complete") is False:
        info.append("راجع ملفات الصفحات والمخرجات. توجد ملفات مفقودة أو بيانات غير صالحة.")
    if row["output"]:
        info.append(row["output"])
    if row["error"]:
        info.append(row["error"])
    if not row["request"] and row["started"] != row["finished"]:
        info.append(operation_log(row["id"]))
    return "\n".join(info)


def task_log(operation):
    rows = task_records(operation=operation) if str(operation).isdigit() else []
    return _details(rows[0]) if rows else ""


def inspect_task(operation):
    rows = task_records(operation=operation) if str(operation).isdigit() else []
    if not rows:
        return "", ""
    row = rows[0]
    if not row.get("output_dir"):
        return "", _details(row)
    output = row["output_dir"]
    links = []
    for item in downloads(output):
        path = Path(item)
        url = escape(file_url(path))
        links.append(f'<a href="{url}" download>{escape(path.name)}</a>')
    text = output / "book.txt"
    preview = ""
    if text.is_file():
        with text.open(encoding="utf-8", errors="replace") as stream:
            excerpt = stream.read(850)
        preview = f'<details><summary>معاينة بداية النص</summary><pre dir="auto">{escape(excerpt)}</pre></details>'
    action = book_button(row["book"]) if row.get("complete") and row["source"].is_file() else ""
    return (
        f'<section class="task-result"><b>نتيجة المهمة {row["id"]}</b> {action}'
        f'<div class="ws-downloads">{"".join(links)}</div>{preview}</section>',
        _details(row),
    )


def retry(job_id):
    try:
        with database() as db:
            row = db.execute(
                "SELECT o.status,j.arguments FROM operations o JOIN job_progress j ON o.id=j.operation WHERE o.id=?",
                (int(job_id),),
            ).fetchone()
        if not row or row["status"] not in ("فشلت", "أُوقفت", "انقطعت"):
            raise ValueError("اختر عملية OCR متوقفة أو فاشلة لها إعدادات استرجاع.")
        args = json.loads(row["arguments"])
        for log, book in watch_ocr(submit_ocr(*args)):
            yield log + (f"\nالنتيجة في المكتبة: {book.directory.name}" if book else "")
    except Exception as exc:
        yield str(exc)


def build_jobs(tab):
    gr.Markdown(
        "طلبات OCR المنتظرة محفوظة وتُنفّذ بالترتيب حتى عند إغلاق المتصفح. "
        "إعادة المحاولة تبدأ معالجة مستقلة. الاستئناف الجزئي غير مدعوم."
    )
    table = gr.HTML(js_on_load=None, elem_id="v2-task-table")
    bridge = gr.Textbox(elem_id="v2-task-bridge", elem_classes=["v2-bridge"], show_label=False)
    result = gr.HTML(js_on_load=None, elem_id="v2-task-result")
    with gr.Row():
        refresh = gr.Button("تحديث المهام", elem_id="v2-refresh-tasks")
        job = gr.Dropdown(choices=[], label="المهمة", allow_custom_value=True, interactive=True)
        cancel = gr.Button("إلغاء العملية الجارية", variant="stop")
        cancel_selected = gr.Button("إلغاء المهمة المحددة")
        rerun = gr.Button("إعادة محاولة المهمة المحددة")
    details = gr.Textbox(label="تفاصيل المهمة والسجل الفني", lines=8, interactive=False)
    timer = gr.Timer(3, active=False)
    gr.on([tab.select, refresh.click], lambda: gr.update(active=True), outputs=timer, queue=False)
    gr.on(
        [tab.select, refresh.click, timer.tick],
        jobs,
        outputs=[table, job],
        show_progress="hidden",
        trigger_mode="always_last",
    )
    bridge.change(lambda value: int(value.split("|")[0]), bridge, job, queue=False, show_progress="hidden")
    job.change(inspect_task, job, [result, details], show_progress="hidden", trigger_mode="always_last")
    cancel.click(stop_current_process, outputs=details, queue=False)
    cancel_selected.click(cancel_job, job, details, queue=False)
    rerun.click(retry, job, details, concurrency_limit=None, show_progress="minimal")
