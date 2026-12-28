"""Fonts, corpora and PDF/EPUB alignment."""

import gradio as gr

from web.core.runner import run_task
from web.core.training import align_books, corpus_command, font_command, upload_fonts

from .components import model_picker
from .field_help import attach_help


def build_data_tab(terminal):
    def stream_fonts(core):
        yield from run_task(font_command, core, kind="تنزيل الخطوط", output="data/fonts")

    def stream_corpus(limit, skip):
        yield from run_task(corpus_command, limit, skip, kind="بناء المدونة", output="data/corpus.txt")

    with gr.Tab("البيانات والخطوط", render_children=True):
        gr.Markdown("### تجهيز الخطوط العربية")
        with gr.Row():
            core = gr.Checkbox(label="الخطوط الأساسية فقط (--core-only)", value=True)
            fetch = gr.Button("تنزيل الخطوط", variant="primary")
        with gr.Row():
            font_upload = gr.File(
                label="رفع خطوط TTF / OTF",
                file_types=[".ttf", ".otf"],
                file_count="multiple",
                type="filepath",
            )
            upload_btn = gr.Button("حفظ في data/fonts")
        font_status = gr.Textbox(label="نتيجة رفع الخطوط", interactive=False, lines=2)
        gr.Markdown("### بناء مدونة النصوص")
        with gr.Row():
            max_lines = gr.Number(value=250000, minimum=1, precision=0, label="أقصى عدد للأسطر")
            skip_eval = gr.Checkbox(value=False, label="تجاوز إعداد مجموعة التقييم (--skip-eval)")
        corpus_btn = gr.Button("إنشاء المدونة", variant="primary")
        gr.Markdown("### محاذاة كتاب حقيقي")
        with gr.Row():
            align_pdf = gr.File(label="نسخة PDF", file_types=[".pdf"], type="filepath")
            align_epub = gr.File(label="نسخة EPUB المطابقة", file_types=[".epub"], type="filepath")
        with gr.Row():
            seed = model_picker("النموذج الأولي (--reader)", standard=True, value="v1")
            work = gr.Textbox(value="data/work/book1", label="مجلد العمل (--work-dir)", elem_classes=["studio-ltr"])
            align_pages = gr.Textbox(label="نطاق الصفحات الاختياري", placeholder="5-150", elem_classes=["studio-ltr"])
        align_btn = gr.Button("تجهيز المحاذاة", variant="primary")

    attach_help(
        core=core,
        font_upload=font_upload,
        max_lines=max_lines,
        skip_eval=skip_eval,
        align_pdf=align_pdf,
        align_epub=align_epub,
        align_reader=seed,
        work=work,
        align_pages=align_pages,
    )
    fetch.click(stream_fonts, core, terminal, concurrency_limit=None)
    upload_btn.click(upload_fonts, font_upload, font_status)
    corpus_btn.click(stream_corpus, [max_lines, skip_eval], terminal, concurrency_limit=None)
    align_btn.click(align_books, [align_pdf, align_epub, seed, work, align_pages], terminal, concurrency_limit=None)

    return seed
