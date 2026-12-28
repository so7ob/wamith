"""Local Waraqa Studio entry point. Run with python web/main.py."""

import os
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from web.config import OUTPUT_DIR, PYTHON, VENV_PYTHON, WEB_DIR


def create_demo():
    import gradio as gr

    from web.core.model_catalog import local_models
    from web.core.settings import preferences
    from web.ui.components import catalog_html, refresh_models, terminal_controls
    from web.ui.dashboard import build_dashboard, runtime_status
    from web.ui.data_tab import build_data_tab
    from web.ui.field_help import help_script
    from web.ui.history_tab import build_history_tab
    from web.ui.ocr_tab import build_ocr_tab
    from web.ui.quant_eval_tab import build_quant_eval_tabs
    from web.ui.train_tab import build_train_tab

    with gr.Blocks(title="استوديو ورقة", fill_width=True, analytics_enabled=False) as demo:
        default_theme = "dark" if preferences().get("theme") == "dark" else "light"
        gr.HTML(
            f'<header class="studio-header" data-default-theme="{default_theme}">'
            '<div class="book-emblem" aria-hidden="true"></div>'
            '<div><h1>استوديو ورقة <small>V2.0</small></h1><p id="v2-screen">الرئيسية</p></div>'
            '<div class="v2-header-tools"><span id="v2-online">متصل محلياً</span>'
            '<button type="button" id="v2-theme">الوضع الليلي</button></div></header>',
            js_on_load=None,
        )
        gr.HTML(
            '<nav class="v2-nav" aria-label="وحدات الاستوديو">'
            '<button type="button" data-nav="home" aria-current="page">الرئيسية</button>'
            '<button type="button" data-nav="library">مكتبة الكتب</button>'
            '<button type="button" data-nav="import">الاستيراد والتحويل</button>'
            '<button type="button" data-nav="editor">التحرير والمراجعة</button>'
            '<button type="button" data-nav="train">التدريب وتطوير النماذج</button>'
            '<button type="button" data-nav="history">السجلات والإعدادات</button></nav>',
            js_on_load=None,
        )
        runtime = gr.HTML(runtime_status(), js_on_load=None)
        activity = gr.Timer(6)
        activity.tick(runtime_status, outputs=runtime, show_progress="hidden", queue=False)
        tabs = gr.HTML(
            '<span data-screen="home"></span>', elem_id="v2-nav-bridge", elem_classes=["v2-bridge"], js_on_load=None
        )
        with gr.Column(elem_id="studio-tabs"):
            latest = build_dashboard(demo, tabs)
            custom, refresh, version, workers = build_ocr_tab(demo, tabs, latest)
            with gr.Column(elem_id="screen-train", elem_classes=["v2-screen"]):
                terminal = gr.Textbox(
                    label="سجل الطرفية",
                    show_label=False,
                    lines=12,
                    max_lines=24,
                    interactive=False,
                    autoscroll=True,
                    elem_classes=["terminal"],
                    render=False,
                )
                with gr.Row():
                    with gr.Column(scale=5), gr.Accordion("مكتبة النماذج المحلية", open=False):
                        catalog = gr.HTML(catalog_html(list(local_models())), js_on_load=None)
                    refresh_local = gr.Button("تحديث قائمة النماذج", scale=1)
                with gr.Tabs(elem_id="studio-development"):
                    reader = build_data_tab(terminal)
                    train, base = build_train_tab(terminal)
                    source, candidate, quantize = build_quant_eval_tabs(terminal)
                terminal_controls("سجل الطرفية المباشر", terminal=terminal)
            build_history_tab(version, custom, workers)

        model_fields = [custom, reader, source, candidate, base]
        model_outputs = [*model_fields, catalog]
        gr.on([refresh.click, refresh_local.click], refresh_models, model_fields, model_outputs, queue=False)
        for action in (train, quantize):
            action.then(refresh_models, model_fields, model_outputs, queue=False)
        demo.load(
            fn=None, js=(WEB_DIR / "assets/reader.js").read_text(encoding="utf-8"), queue=False, show_progress="hidden"
        )
        demo.load(fn=None, js=help_script(), queue=False, show_progress="hidden")
        demo.load(
            fn=None,
            js=(WEB_DIR / "assets/studio_v2.js").read_text(encoding="utf-8"),
            queue=False,
            show_progress="hidden",
        )
        demo.load(
            fn=None,
            js=(WEB_DIR / "assets/dimensions.js").read_text(encoding="utf-8"),
            queue=False,
            show_progress="hidden",
        )
    return demo


def launch(*, port=7860, inbrowser=True):
    import logging
    from logging.handlers import RotatingFileHandler

    from starlette.middleware import Middleware

    from web.core.corrections import sync_history
    from web.core.history import initialize, private_dir
    from web.core.local_http import LocalDocumentPolicy
    from web.core.releases import sync_releases
    from web.ui.styles import studio_style

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    initialize(recover=True)
    reader_logger = logging.getLogger("waraqa.reader")
    if not reader_logger.handlers:
        handler = RotatingFileHandler(private_dir() / "reader.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        reader_logger.addHandler(handler)
        reader_logger.setLevel(logging.INFO)
    sync_releases()
    sync_history()
    # Load page types before accepting the first reader request.
    from waraqa.book.page import Page  # noqa: F401

    theme, css = studio_style()
    demo = create_demo()
    return demo.queue(default_concurrency_limit=2).launch(
        server_name="127.0.0.1",
        server_port=port,
        inbrowser=inbrowser,
        share=False,
        show_error=True,
        allowed_paths=[str(OUTPUT_DIR)],
        blocked_paths=[str(private_dir())],
        ssr_mode=False,
        app_kwargs={"middleware": [Middleware(LocalDocumentPolicy)]},
        theme=theme,
        css=css,
        footer_links=[],
    )


def main():
    if VENV_PYTHON.is_file() and Path(sys.executable).resolve() != VENV_PYTHON.resolve():
        os.execv(PYTHON, [PYTHON, str(WEB_DIR / "main.py"), *sys.argv[1:]])
    if any(
        flag in sys.argv
        for flag in ("--extract-native", "--read-line", "--resolve-reader", "--resolve-lines", "--export", "--export-selection")
    ):
        from web.core.ocr_engine import internal_worker

        internal_worker()
    else:
        import argparse

        parser = argparse.ArgumentParser()
        parser.add_argument("--port", type=int, default=int(os.getenv("WAMITH_UI_PORT", "7860")))
        parser.add_argument("--no-browser", action="store_true")
        args = parser.parse_args()
        launch(port=args.port, inbrowser=not args.no_browser)


if __name__ == "__main__":
    main()
