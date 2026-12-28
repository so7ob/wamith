"""Overview built from the current library and operations."""

import html
import time

import gradio as gr

from web import config
from web.core.history import database
from web.core.library import cards, entries
from web.core.model_catalog import local_models
from web.core.task_records import task_records


def runtime_status():
    try:
        with database() as db:
            counts = dict(db.execute("SELECT status,count(*) FROM operations GROUP BY status").fetchall())
        models_ready = all(
            (config.MODEL_DIR / p).is_file()
            for p in ("models/v1.onnx", "models/v1-int8.onnx", "book/lines.onnx", "book/layout.onnx")
        )
        model_text = "ملفات OCR المحلية موجودة" if models_ready else "تحقق من ملفات القراءة المحلية"
        return (
            f'<div class="v2-runtime"><span>{model_text}</span><span>تعمل {counts.get("جارية", 0)}'
            f" · تنتظر {counts.get('في الانتظار', 0)}</span><span>عمليات فاشلة {counts.get('فشلت', 0)}</span>"
            '<button type="button" data-nav="history" data-go-tab="مركز المهام">المهام</button>'
            '<button type="button" data-nav="history" data-go-tab="واجهة API والتكاملات">طلبات API</button>'
            '<button type="button" data-nav="history" data-go-tab="الإعدادات والتشخيص">الإعدادات</button>'
            "<details><summary>المساعدة</summary><p>ابدأ من المكتبة أو الاستيراد. F2 لتحرير السطر، Ctrl+S للحفظ، "
            "Ctrl+Enter لاعتماد الصفحة بعد حفظها.</p></details></div>"
        )
    except Exception:
        return '<p class="v2-runtime">تعذّر تحديث حالة المحرك والسجل.</p>'


def overview():
    books = entries()
    with database() as db:
        edits = db.execute("SELECT count(*) FROM edits").fetchone()[0]
        samples = db.execute("SELECT count(*) FROM samples").fetchone()[0]
        failed = db.execute("SELECT count(*) FROM operations WHERE status='فشلت'").fetchone()[0]
        active = db.execute("SELECT count(*) FROM operations WHERE status='جارية'").fetchone()[0]
        queued = db.execute("SELECT count(*) FROM operations WHERE status='في الانتظار'").fetchone()[0]
    tasks = task_records(limit=6)
    pages = sum(b["count"] for b in books)
    done = sum(b["progress"] == 100 for b in books)
    size = sum(p.stat().st_size for p in config.OUTPUT_DIR.rglob("*") if p.is_file())
    metrics = [
        ("الكتب", len(books)),
        ("المؤرشفة", sum(b["status"] == "archived" for b in books)),
        ("في السلة", sum(b["status"] == "deleted" for b in books)),
        ("الصفحات", pages),
        ("كتب معتمدة", done),
        ("تحتاج مراجعة", len(books) - done),
        ("التصحيحات", edits),
        ("أسطر التدريب", samples),
        ("النماذج", len(list(local_models()))),
        ("العمليات الفاشلة", failed),
        ("المهام الجارية", active),
        ("في الانتظار", queued),
        ("التخزين", f"{size / 1e6:.1f} MB"),
    ]
    stats = (
        '<div class="v2-metrics">' + "".join(f"<div><b>{v}</b><span>{k}</span></div>" for k, v in metrics) + "</div>"
    )
    recent = (
        '<div class="history-table"><table><thead><tr><th>العملية</th>'
        "<th>الحالة</th><th>التاريخ</th></tr></thead><tbody>"
    )
    recent += (
        "".join(
            f"<tr><td>{html.escape(r['kind'])}</td><td>{html.escape(r['status'])}</td>"
            f'<td dir="ltr">{html.escape(r["started"][:16])}</td></tr>'
            for r in tasks
        )
        + "</tbody></table></div>"
    )
    return stats, cards([b for b in books if b["status"] == "active"][:4]), recent


def build_dashboard(demo, tabs):
    try:
        initial_stats, initial_recent, initial_tasks = overview()
    except Exception:
        initial_stats, initial_recent, initial_tasks = "", "", ""
    with gr.Column(elem_id="screen-home", elem_classes=["v2-screen", "v2-active"]):
        gr.Markdown("## مساحة عملك")
        stats = gr.HTML(initial_stats, js_on_load=None)
        with gr.Row():
            add = gr.Button("إضافة كتاب أو صورة", variant="primary")
            library = gr.Button("فتح مكتبة الكتب")
            resume = gr.Button("متابعة آخر كتاب", elem_classes=["replace-book"])
            corrections = gr.Button("السجلات والتصحيحات")
            evaluate = gr.Button("التقييم والتدريب")
            refresh = gr.Button("تحديث المؤشرات", elem_id="v2-refresh-home")
        gr.Markdown("### الكتب الأخيرة")
        recent = gr.HTML(initial_recent, js_on_load=None)
        gr.Markdown("### العمليات الأخيرة")
        tasks = gr.HTML(initial_tasks, js_on_load=None)
    gr.on([refresh.click], overview, outputs=[stats, recent, tasks], show_progress="hidden")
    for button, tab_id in [(add, "import"), (library, "library"), (corrections, "history"), (evaluate, "train")]:
        button.click(
            lambda key=tab_id: f'<span data-screen="{key}" data-time="{time.monotonic()}"></span>',
            outputs=tabs,
            queue=False,
        )
    return resume
