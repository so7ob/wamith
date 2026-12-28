"""Local operation history, correction audit and training download."""

import json
from datetime import datetime
from html import escape
from pathlib import Path

import gradio as gr

from web import config
from web.core.corrections import review_samples, training_zip
from web.core.history import database
from web.core.model_catalog import local_models
from web.core.releases import release_history
from web.core.settings import backup, diagnostics, preferences, reset_preferences, restore_backup, save_preferences
from web.core.task_records import task_records

_LIMIT = 50


def _table(headers, rows, *, actions=None):
    headings = "".join(f"<th>{h}</th>" for h in headers)
    content = []
    for row in rows:
        cells = "".join(f'<td dir="auto">{escape(str("—" if value in (None, "") else value))}</td>' for value in row)
        if actions:
            cells = f"<td>{actions(row[0])}</td>" + cells
        content.append(f"<tr>{cells}</tr>")
    if not content:
        return '<div class="studio-empty">لا توجد نتائج مطابقة.</div>'
    return (
        f'<div class="history-table" dir="rtl"><table><thead><tr>{headings}</tr></thead>'
        f"<tbody>{''.join(content)}</tbody></table></div>"
    )


def _size(n):
    if n is None:
        return "—"
    return f"{n:,} B" if n < 1000 else f"{n / 1000:.1f} KB" if n < 1_000_000 else f"{n / 1e6:.2f} MB"


def _source(record):
    source = record["source"]["path"]
    return "من الصفر" if source == "scratch" else record["parent"] or Path(source).name


def _release_details(name):
    record = next((r for r in release_history() if r["name"] == name), None)
    if not record:
        return ""
    rows = [
        ("رقم العملية", record["operation"]),
        ("المصدر المباشر", "من الصفر" if record["source"]["path"] == "scratch" else record["source"]["path"]),
        ("حجم المصدر", _size(record["source"].get("bytes"))),
        ("تسلسل الإصدارات", " ← ".join([*record["lineage"], name])),
    ]
    if record["parent"] and record.get("origin"):
        origin = record["origin"]["path"]
        rows.insert(1, ("بداية السلسلة", "من الصفر" if origin == "scratch" else origin))
    rows.extend((_size(f["bytes"]), f["path"]) for f in record["files"])
    stats = record["training"]
    if stats:
        if record["mode"] != "training":
            rows.append(("مصدر القياسات", "تدريب النموذج الأب قبل الضغط"))
        if "parameters" in stats:
            rows.append(("عدد معاملات النموذج", f"{stats['parameters']:,}"))
        rows.extend(
            [
                ("أسطر حقيقية متاحة بعد فصل التحقق", stats["real_available"]),
                ("أسطر حقيقية طوال التجربة دون احتساب التكرار", stats["real_used"]),
                ("حجم صور الأسطر المستخدمة", _size(stats["real_bytes"])),
                ("مرات استخدام العينات الحقيقية", stats["real_presentations"]),
                ("أمثلة صناعية استُخدمت", stats["synthetic_presentations"]),
                ("حجم المدونة الصناعية", f"{stats['corpus_lines']:,} سطر · {_size(stats['corpus_bytes'])}"),
                ("أسطر التحقق", stats["validation"]),
                ("الدورات المكتملة", stats["epochs"]),
                ("خطوات تحديث الأوزان", stats["steps"]),
                ("الدورة المختارة للتصدير", stats["selected_epoch"] or "الأوزان الأولية"),
            ]
        )
        selected = stats.get("through_selected_epoch")
        if selected and stats["selected_epoch"] != stats["epochs"]:
            rows.extend(
                [
                    ("الأسطر الحقيقية حتى الدورة المختارة", selected["real_used"]),
                    ("حجم صورها", _size(selected["real_bytes"])),
                    ("الأمثلة الصناعية حتى الدورة المختارة", selected["synthetic_presentations"]),
                ]
            )
        if stats["cer_before"] is not None:
            rows.extend(
                [
                    ("خطأ الأحرف قبل التدريب", f"{stats['cer_before']:.2%}"),
                    ("خطأ الأحرف للنسخة المختارة", f"{stats['cer_exported']:.2%}"),
                ]
            )
        rows.extend((f"بيانات حقيقية · {d['accepted']:,} سطر مقبول", d["path"]) for d in stats["datasets"])
        if stats.get("corpus"):
            rows.append(("ملف المدونة", stats["corpus"]))
    else:
        rows.append(("بيانات التدريب", "لا توجد إحصاءات تدريب محفوظة للمصدر."))
    return _table(["البيان", "التفاصيل"], rows)


def _release_rows(term, offset):
    records = [
        r
        for r in release_history()
        if term.casefold()
        in " ".join(
            [r["name"], r["source"]["path"], r["mode"], r.get("origin", {}).get("path", ""), *r["lineage"]]
        ).casefold()
    ]
    records = records[offset : offset + _LIMIT]
    rows = []
    for r in records:
        stats = r["training"] or {}
        rows.append(
            (
                r["name"],
                "تدريب" if r["mode"] == "training" else r["mode"],
                _source(r),
                _size(r["files"][0]["bytes"]),
                stats.get("real_used"),
                stats.get("synthetic_presentations"),
                datetime.fromisoformat(r["saved"]).astimezone().strftime("%Y/%m/%d %H:%M"),
            )
        )
    names = [r["name"] for r in records]
    return (
        _table(["الإصدار", "العملية", "المصدر", "حجم ONNX", "أسطر حقيقية", "أمثلة صناعية", "التاريخ"], rows),
        gr.update(choices=names, value=names[0] if names else None),
    )


def _history(query, page, status_filter="", date_filter=""):
    term = (query or "").strip()
    offset = (max(int(page or 1), 1) - 1) * _LIMIT
    imported = {r["id"]: r for r in task_records(limit=-1, imported_only=True)}
    with database() as db:
        totals = db.execute(
            "SELECT (SELECT count(*) FROM operations), (SELECT count(*) FROM edits), (SELECT count(*) FROM samples)"
        ).fetchone()
        records = db.execute(
            """SELECT *,datetime(started,'localtime') AS stamp, datetime(finished,'localtime') AS ended
            FROM operations WHERE instr(kind || detail || status || output, ?) > 0
            AND (?='' OR COALESCE(json_extract(?, '$."' || id || '"'),status)=?) AND (?='' OR substr(started,1,10)=?)
            ORDER BY started DESC,id DESC LIMIT ? OFFSET ?""",
            (
                term,
                status_filter or "",
                json.dumps({k: v["status"] for k, v in imported.items()}),
                status_filter or "",
                date_filter or "",
                date_filter or "",
                _LIMIT,
                offset,
            ),
        ).fetchall()
        changes = db.execute(
            """SELECT e.*,datetime(e.saved,'localtime') AS stamp,
                CASE WHEN e.recency>1 THEN 'مراجعة سابقة' WHEN e.reason<>'' THEN e.reason
                     WHEN c.approved=0 THEN 'بانتظار الاعتماد / مستبعد'
                     WHEN s.id IS NULL THEN 'قصاصة مكررة' ELSE 'جاهز' END AS state
            FROM latest e LEFT JOIN samples s ON s.id=e.id
            LEFT JOIN correction_reviews c ON c.edit=e.id
            WHERE instr(e.title || e.book || e.old || e.new || e.revision, ?) > 0
            ORDER BY e.saved DESC,e.id DESC LIMIT ? OFFSET ?""",
            (term, _LIMIT, offset),
        ).fetchall()
    records = [dict(r) | imported.get(r["id"], {}) for r in records]
    summary = "".join(
        f"<div><b>{n}</b><span>{title}</span></div>"
        for n, title in zip(totals, ("عمليات مسجّلة", "تعديلات محفوظة", "أسطر جاهزة للتدريب"))
    )
    ops = _table(
        ["رقم", "البدء", "الانتهاء", "العملية", "الملف أو النموذج", "الحالة", "المخرجات"],
        (
            (
                r["id"],
                r["stamp"],
                r["ended"],
                r["kind"],
                r.get("title", r["detail"]),
                r["status"],
                Path(r["output"]).name,
            )
            for r in records
        ),
    )
    edits = _table(
        ["الوقت", "الكتاب", "الصفحة", "المعرّف", "قبل التعديل", "بعد التعديل", "التدريب"],
        ((r["stamp"], r["title"], r["number"], r["item"], r["old"], r["new"], r["state"]) for r in changes),
    )
    logs = [(f"#{r['id']} · {r['kind']} · {r['stamp']}", r["id"]) for r in records]
    examples = [(f"#{r['id']} · {r['title']} · ص {r['number']} · {r['new'][:55]}", r["id"]) for r in changes]
    return (
        f'<section class="history-totals">{summary}</section>',
        ops,
        edits,
        gr.update(choices=logs, value=logs[0][1] if logs else None),
        gr.update(choices=examples, value=examples[0][1] if examples else None),
        gr.update(choices=examples, value=[]),
        *_release_rows(term, offset),
    )


def _sample_preview(edit_id):
    if edit_id is not None:
        with database() as db:
            row = db.execute("SELECT * FROM latest WHERE id=?", (int(edit_id),)).fetchone()
        if row:
            file = str(config.TRAINING_DIR / row["image"]) if row["image"] else None
            return file, row["old"], row["new"], f"{row['book']} / {row['revision']} / {row['page']} / {row['item']}"
    return None, "", "", ""


def build_history_tab(version=None, custom=None, workers=None):
    with gr.Column(elem_id="screen-history", elem_classes=["v2-screen"]):
        summary = gr.HTML(js_on_load=None)
        with gr.Row():
            query = gr.Textbox(label="بحث في السجل", placeholder="اسم ملف أو عملية أو نص مصحّح", scale=5, rtl=True)
            page = gr.Number(label="صفحة السجل", value=1, minimum=1, precision=0, min_width=120)
            status_filter = gr.Dropdown(
                [
                    ("الكل", ""),
                    "في الانتظار",
                    "جارية",
                    "اكتملت",
                    "فشلت",
                    "أُوقفت",
                    "انقطعت",
                    "مستوردة",
                    "نتيجة ناقصة",
                    "تنبيه",
                ],
                value="",
                label="الحالة",
            )
            date_filter = gr.Textbox(label="تاريخ UTC", placeholder="YYYY-MM-DD")
            update = gr.Button("تحديث السجل", variant="primary", min_width=140)
        with gr.Tabs():
            with gr.Tab("مركز المهام", render_children=True) as jobs_tab:
                from .jobs import build_jobs, task_log

                build_jobs(jobs_tab)
            with gr.Tab("عمليات التشغيل", render_children=True):
                operations = gr.HTML(js_on_load=None)
                selector = gr.Dropdown(label="تفاصيل العملية", choices=[], interactive=True, allow_custom_value=True)
                log = gr.Textbox(
                    label="تفاصيل العملية وسجل الطرفية",
                    lines=6,
                    max_lines=16,
                    interactive=False,
                    elem_classes=["terminal"],
                )
            with gr.Tab("إصدارات النماذج", render_children=True):
                gr.Markdown(
                    "تُحفَظ الإصدارات المكتملة في `models/trained` والنماذج الأصلية في `models/waraqa`. "
                    "تعرض النسخة المضغوطة بيانات تدريب مصدرها عند توفرها."
                )
                releases = gr.HTML(js_on_load=None, elem_id="release-history")
                chosen = gr.Dropdown(label="تفاصيل الإصدار", choices=[], interactive=True, allow_custom_value=True)
                detail = gr.HTML(js_on_load=None, elem_id="release-details")
            with gr.Tab("سجل التعديلات", render_children=True):
                changes = gr.HTML(js_on_load=None)
                sample = gr.Dropdown(label="معاينة تعديل محفوظ", choices=[], interactive=True, allow_custom_value=True)
                bulk = gr.Dropdown(
                    label="اختيار مجموعة تصحيحات للاعتماد أو الاستبعاد",
                    choices=[],
                    multiselect=True,
                    interactive=True,
                    allow_custom_value=True,
                )
                with gr.Row():
                    preview = gr.Image(label="صورة السطر", type="filepath", interactive=False, height=180)
                    with gr.Column():
                        old = gr.Textbox(label="قبل التعديل", rtl=True, interactive=False)
                        new = gr.Textbox(label="بعد التعديل", rtl=True, interactive=False)
                source = gr.Textbox(label="الكتاب والمراجعة والسطر", interactive=False, elem_classes=["studio-ltr"])
                with gr.Row():
                    error_type = gr.Dropdown(
                        [
                            "خطأ حرف",
                            "خطأ نقطة",
                            "خطأ تشكيل",
                            "خطأ كلمة",
                            "دمج كلمات",
                            "فصل كلمات",
                            "سقوط نص",
                            "تكرار نص",
                            "خطأ ترتيب",
                            "خطأ تقسيم سطر",
                        ],
                        label="نوع الخطأ",
                    )
                    accept = gr.Button("اعتماد للتدريب", variant="primary")
                    reject = gr.Button("استبعاد من التدريب")
                review_message = gr.Markdown()
            with gr.Tab("بيانات التصحيحات", render_children=True):
                gr.Markdown(
                    "تُحدّث المجموعة عند حفظ المراجعة. لكل قصاصة نص واحد من أحدث التصحيحات الصالحة. "
                    "تظهر التعديلات المستبعدة وأسبابها في سجل التعديلات.\n\n"
                    "لاستخدامها انتقل إلى **تدريب النموذج** واضغط **استخدام التصحيحات وحدها**."
                )
                gr.Textbox(
                    label="مجلد التدريب التلقائي",
                    value=str(config.TRAINING_DIR),
                    interactive=False,
                    elem_classes=["studio-ltr"],
                )
                download = gr.Button("تجهيز نسخة ZIP للتنزيل", variant="primary")
                archive = gr.File(label="صور الأسطر وملفا labels.tsv وmanifest.jsonl", interactive=False)
            with gr.Tab("واجهة API والتكاملات", render_children=True) as api_tab:
                from .api_tab import build_api_tab

                build_api_tab(api_tab)
            with gr.Tab("الإعدادات والتشخيص", render_children=True):
                prefs = preferences()
                with gr.Row():
                    autosave = gr.Checkbox(value=prefs["autosave"], label="حفظ المسودات تلقائياً")
                    preferred_workers = gr.Number(
                        value=prefs["workers"],
                        minimum=1,
                        maximum=config.MAX_WORKERS,
                        precision=0,
                        label="عمليات OCR الافتراضية",
                    )
                    preferred_model = gr.Dropdown(
                        [*config.STANDARD_MODELS, *[name for name, kind, _ in local_models() if kind != "Safetensors"]],
                        value=prefs["model"],
                        label="النموذج الافتراضي",
                        allow_custom_value=True,
                    )
                    preferred_theme = gr.Radio(
                        [("نهاري", "light"), ("ليلي", "dark")], value=prefs["theme"], label="المظهر الافتراضي"
                    )
                pref_save = gr.Button("حفظ الإعدادات")
                pref_reset = gr.Button("استعادة الافتراضيات")
                pref_status = gr.Markdown()
                theme_bridge = gr.HTML(
                    '<span data-theme=""></span>',
                    elem_id="v2-theme-bridge",
                    elem_classes=["v2-bridge"],
                    js_on_load=None,
                )
                diagnose = gr.Button("فحص الموارد")
                diagnostic = gr.Textbox(label="تشخيص محلي", interactive=False, lines=7)
                backup_btn = gr.Button("إنشاء نسخة احتياطية")
                backup_status = gr.Textbox(label="نتيجة النسخ الاحتياطي", interactive=False)
                backup_path = gr.Textbox(label="مسار نسخة احتياطية")
                restore_btn = gr.Button("استعادة في مجلد مستقل")
        gr.Markdown(f"تعرض كل صفحة حتى {_LIMIT} نتيجة في كل سجل. التوقيت محلي.")
    gr.on(
        [update.click, query.submit, page.input, status_filter.change, date_filter.submit],
        _history,
        [query, page, status_filter, date_filter],
        [summary, operations, changes, selector, sample, bulk, releases, chosen],
        show_progress="hidden",
        trigger_mode="always_last",
    )
    selector.change(task_log, selector, log, show_progress="hidden")
    chosen.change(_release_details, chosen, detail, show_progress="hidden")
    sample.change(_sample_preview, sample, [preview, old, new, source], show_progress="hidden")

    def decide(item, bulk, kind, approved):
        try:
            count = review_samples(bulk or [item], approved, kind or "")
            return f"حُفظ القرار. أسطر التدريب الجاهزة {count}."
        except Exception as exc:
            return str(exc)

    accept.click(lambda item, bulk, kind: decide(item, bulk, kind, True), [sample, bulk, error_type], review_message)
    reject.click(lambda item, bulk, kind: decide(item, bulk, kind, False), [sample, bulk, error_type], review_message)

    def apply_preferences(autosave, count, model, theme):
        message = save_preferences(autosave, count, model, theme)
        default_version = model if model in config.STANDARD_MODELS else "v1"
        custom_model = None if model in config.STANDARD_MODELS else model
        import time

        theme_html = f'<span data-theme="{theme}" data-time="{time.monotonic()}"></span>'
        return message, theme_html, default_version, custom_model, count

    if version is not None:
        pref_save.click(
            apply_preferences,
            [autosave, preferred_workers, preferred_model, preferred_theme],
            [pref_status, theme_bridge, version, custom, workers],
        )

        def apply_reset():
            defaults = reset_preferences()
            message, theme, standard, model, count = apply_preferences(*defaults[:4])
            return (*defaults[:4], message, theme, standard, model, count)

        pref_reset.click(
            apply_reset,
            outputs=[
                autosave,
                preferred_workers,
                preferred_model,
                preferred_theme,
                pref_status,
                theme_bridge,
                version,
                custom,
                workers,
            ],
        )
    else:
        pref_save.click(save_preferences, [autosave, preferred_workers, preferred_model, preferred_theme], pref_status)
        pref_reset.click(
            reset_preferences, outputs=[autosave, preferred_workers, preferred_model, preferred_theme, pref_status]
        )
    diagnose.click(diagnostics, outputs=diagnostic)
    backup_btn.click(backup, outputs=backup_status)
    restore_btn.click(restore_backup, backup_path, backup_status)
    download.click(training_zip, outputs=archive)
