"""Compression and evaluation views."""

import gradio as gr

from web.config import STANDARD_MODELS
from web.core.model_catalog import local_models
from web.core.model_manager import benchmark_models, comparison_history, quantize_model
from web.core.releases import output_preview

from .components import choices_for, model_picker
from .field_help import attach_help


def build_quant_eval_tabs(terminal):

    with gr.Tab("التكميم والضغط", render_children=True):
        choices = choices_for(list(local_models()), "fp32")
        default = choices[0] if choices else None
        quant_src = gr.Dropdown(
            choices=choices,
            value=default,
            label="النموذج غير المضغوط (--src)",
            interactive=True,
            elem_classes=["studio-ltr"],
            elem_id="quant-source",
            info="اختر ملف FP32 محلياً. تظهر النسخ المضغوطة في مكتبة النماذج وقوائم القراءة والتقييم.",
        )
        quant_mode = gr.Radio(
            [("FP16 weights · نحو 24 MB", "fp16w"), ("INT8 · نحو 14 MB", "int8")],
            value="fp16w",
            label="طريقة التكميم (--mode)",
        )
        with gr.Row():
            quant_out = gr.Textbox(
                label="اسم النموذج الناتج (اختياري)",
                placeholder="تلقائي من اسم النموذج وطريقة الضغط",
                info="اكتب اسماً دون مسار أو امتداد. يُضاف رقم الإصدار تلقائياً.",
                value="",
                elem_id="quant-name",
            )
            destination = gr.Textbox(
                label="مسار الإصدار التالي",
                value=output_preview(default, "", "fp16w"),
                interactive=False,
                elem_classes=["studio-ltr"],
                elem_id="quant-destination",
            )
        quant_btn = gr.Button("ضغط النموذج", variant="primary")
        size = gr.Textbox(label="نتيجة التكميم", interactive=False)
    with gr.Tab("التقييم والاختبار", render_children=True):
        with gr.Row():
            candidate = model_picker("النموذج المراد اختباره", standard=True, value="v1-int8")
            baseline = gr.Radio(STANDARD_MODELS, value="v1", label="النموذج القياسي للمقارنة")
        with gr.Row():
            test_data = gr.Textbox(
                value="data/eval/pats", label="مجلد الاختبار (labels.tsv)", elem_classes=["studio-ltr"]
            )
            test_no_crop = gr.Checkbox(label="تعطيل القص التلقائي", value=False)
        eval_btn = gr.Button("تشغيل التقييم والمقارنة", variant="primary")
        comparison = gr.Markdown()
        reports = gr.File(label="تقارير التقييم JSON", file_count="multiple", interactive=False)
        with gr.Accordion("المقارنات المحفوظة", open=False):
            history_refresh = gr.Button("تحديث المقارنات")
            comparisons = gr.HTML(comparison_history(), js_on_load=None)

    attach_help(
        quant_src=quant_src,
        quant_mode=quant_mode,
        quant_out=quant_out,
        candidate=candidate,
        baseline=baseline,
        test_data=test_data,
        test_no_crop=test_no_crop,
    )
    quant_event = quant_btn.click(
        quantize_model, [quant_src, quant_out, quant_mode], [terminal, size], concurrency_limit=None
    )

    eval_event = eval_btn.click(
        benchmark_models,
        [candidate, test_data, baseline, test_no_crop],
        [terminal, comparison, reports],
        concurrency_limit=None,
    )
    eval_event.then(comparison_history, outputs=comparisons, show_progress="hidden")
    history_refresh.click(comparison_history, outputs=comparisons, queue=False)
    naming = [quant_src, quant_out, quant_mode]
    gr.on(
        [item.change for item in naming],
        output_preview,
        naming,
        destination,
        queue=False,
        show_progress="hidden",
        trigger_mode="always_last",
    )
    quant_event.then(output_preview, naming, destination, show_progress="hidden")

    return quant_src, candidate, quant_event
