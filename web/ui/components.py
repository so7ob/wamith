"""Shared controls and synchronized model dropdowns."""

import hashlib
import json
from datetime import datetime
from functools import lru_cache
from html import escape
from pathlib import Path

import gradio as gr

from web.config import OUTPUT_DIR, STANDARD_MODELS, project_path
from web.core.model_catalog import local_models
from web.core.runner import stop_current_process


def choices_for(models, group):
    if group == "base":
        return [p for p, kind, _ in models if kind == "Safetensors"] + ["v9", "scratch"]
    if group == "fp32":
        return [p for p, kind, _ in models if kind == "FP32"]
    choices = [p for p, kind, _ in models if kind != "Safetensors"]
    return [*STANDARD_MODELS, *choices] if group == "standard" else choices


def model_picker(label, *, standard=False, value=None):
    choices = choices_for(list(local_models()), "standard" if standard else "reader")
    return gr.Dropdown(
        choices=choices,
        value=value,
        allow_custom_value=True,
        filterable=True,
        label=label,
        info="اختر من القائمة أو أدخل مسار ملف ONNX.",
        elem_classes=["studio-ltr"],
    )


def catalog_html(models):
    rows = []
    results = {}
    for file in sorted(OUTPUT_DIR.glob("benchmark-*/report-*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            report = json.loads(file.read_text(encoding="utf-8"))
            if report.get("model_sha256") and report.get("model"):
                results.setdefault(project_path(report["model"]), report)
        except (OSError, ValueError):
            continue
    for path, kind, size in models:
        use = {"Safetensors": "متابعة التدريب", "FP32": "التكميم والقراءة والتقييم"}.get(kind, "القراءة والتقييم")
        model_path = project_path(path)
        modified = (
            datetime.fromtimestamp(model_path.stat().st_mtime).strftime("%Y-%m-%d") if model_path.exists() else "—"
        )
        stats = "—"
        performance = "لا تقييم محفوظ"
        evaluation = results.get(model_path)
        if (
            evaluation
            and _model_hash(model_path, model_path.stat().st_mtime_ns, model_path.stat().st_size)
            == evaluation["model_sha256"]
        ):
            performance = f"CER {evaluation['cer_strict']:.2%} · {evaluation['lines_per_sec']:.1f} سطر/ث · {evaluation['n_lines']} عينة"
        release = model_path.parent / "release.json"
        if release.is_file():
            from web.core.book_manager import read_json

            try:
                data = read_json(release)
                train = data.get("training") or {}
                stats = f"{train.get('real_used', '—')} حقيقي · {train.get('synthetic_presentations', '—')} صناعي"
            except (OSError, ValueError):
                pass
        rows.append(
            f'<tr><td dir="ltr" title="{escape(path, quote=True)}">{escape(Path(path).name)}</td>'
            f'<td>{kind}</td><td dir="ltr">{size:.1f} MB</td><td>{use}</td><td>{modified}</td>'
            f"<td>{stats}</td><td>{escape(performance)}</td></tr>"
        )
    return (
        '<div class="history-table" dir="rtl"><table><thead><tr><th>الملف المحلي</th><th>الصيغة</th>'
        "<th>الحجم</th><th>الاستخدام</th><th>التاريخ</th><th>عينات التدريب</th><th>آخر تقييم مطابق للبصمة</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


@lru_cache(maxsize=128)
def _model_hash(path, mtime, size):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def refresh_models(*values):
    models = list(local_models())
    updates = []
    for group, value in zip(("reader", "standard", "fp32", "standard", "base"), values):
        choices = choices_for(models, group)
        if group == "fp32" and value not in choices:
            value = choices[0] if choices else None
        if value and value not in choices:
            choices.append(value)
        updates.append(gr.update(choices=choices, value=value))
    return [*updates, catalog_html(models)]


def terminal_controls(label, lines=12, terminal=None):
    with gr.Row(elem_classes=["terminal-head"]):
        gr.Markdown(f"### {label}")
        stop = gr.Button("إيقاف العملية", variant="stop", scale=0, min_width=150)
    if terminal is None:
        terminal = gr.Textbox(
            label=label,
            show_label=False,
            interactive=False,
            lines=lines,
            max_lines=20,
            autoscroll=True,
            elem_classes=["terminal"],
        )
    else:
        terminal.render()

    def stop_job():
        gr.Info(stop_current_process())

    stop.click(stop_job, queue=False, show_progress="hidden")
    return terminal
