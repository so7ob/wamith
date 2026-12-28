"""Training form and Windows command preview."""

import subprocess

import gradio as gr

from web.config import MAX_WORKERS, MODEL_DIR, TRAINING_DIR
from web.core.model_catalog import checkpoint_dimensions, local_models, relative_name
from web.core.releases import output_preview
from web.core.training import minimum_width, train_model, training_command

from .components import choices_for
from .field_help import attach_help


def dimensions_summary(floor, message=""):
    return (
        f'<section class="ws-dimensions" data-floor="{floor}" aria-live="polite" dir="rtl">'
        '<div class="ws-values"></div>'
        f"<small>الحد الأدنى للعرض {floor}</small> <strong>{message}</strong></section>"
    )


def build_train_tab(terminal):
    fields = {}

    def path(key, label, value="", **kwargs):
        fields[key] = gr.Textbox(label=label, value=value, elem_classes=["studio-ltr"], **kwargs)

    def number(key, label, value, minimum=1, *, decimal=False, maximum=None, step=1):
        fields[key] = gr.Number(
            label=label,
            value=value,
            minimum=None if key in ("height", "heads", "width") else minimum,
            maximum=maximum,
            step=step,
            interactive=True,
            precision=None if decimal else 0,
            min_width=140,
        )

    with gr.Tab("تدريب النموذج", render_children=True):
        with gr.Row():
            use_edits = gr.Button("استخدام التصحيحات وحدها", min_width=200)
            gr.Markdown("يستبدل مسارات التدريب بمجموعة التصحيحات المحفوظة ويُفرغ مسار المدونة الصناعية.")
        with gr.Row():
            path(
                "data",
                "البيانات الحقيقية (--data)",
                lines=2,
                placeholder="data/real/train",
                info="مجلد يحتوي labels.tsv في كل سطر",
            )
            path("val", "التحقق (--val-data)", placeholder="data/real/val", info="اختياري")
        with gr.Row():
            path(
                "corpus",
                "المدونة الصناعية (--synth-corpus)",
                "data/corpus.txt",
                info="أنشئ المدونة من «البيانات والخطوط» أو امسح المسار عند استخدام الصور الحقيقية وحدها.",
            )
            path("fonts", "مجلد الخطوط (--fonts-dir)", "data/fonts")
            fields["ratio"] = gr.Slider(
                0,
                1,
                value=0.5,
                step=0.05,
                label="نسبة الدمج الصناعي (--synth-ratio)",
                info="عند الجمع بين البيانات الحقيقية والصناعية",
            )
        with gr.Row():
            bases = choices_for(list(local_models()), "base")
            official = relative_name(MODEL_DIR / "pytorch/v1.safetensors")
            fields["base"] = gr.Dropdown(
                choices=bases,
                value=official if official in bases else "v9",
                label="متابعة تدريب نموذج أو البدء من جديد (--base)",
                info="اختر أوزان safetensors لاستكمال الضبط، أو scratch للبدء من الصفر.",
                allow_custom_value=True,
                interactive=True,
                elem_classes=["studio-ltr"],
                elem_id="train-base",
            )
            fields["out"] = gr.Textbox(
                label="اسم النموذج الناتج (اختياري)",
                placeholder="تلقائي من اسم النموذج الأصلي",
                info="اكتب اسماً دون مسار أو امتداد. يُضاف رقم الإصدار تلقائياً.",
                value="",
                elem_id="train-name",
            )
            fields["amp"] = gr.Checkbox(label="دقة مختلطة على CUDA (--amp)", value=False)
        destination = gr.Textbox(
            label="مسار الإصدار التالي",
            value=output_preview(fields["base"].value),
            interactive=False,
            elem_classes=["studio-ltr"],
            elem_id="train-destination",
        )
        fields["linked"] = gr.Checkbox(label="الربط التلقائي لأبعاد النموذج", value=True, interactive=True)
        with gr.Row():
            number("width", "العرض (--d)", 384, 16, step=64)
            number("heads", "رؤوس الانتباه (--heads)", 6)
            number("layers", "الطبقات (--layers)", 6)
            number("height", "ارتفاع السطر (--line-height)", 64, 8, step=8)
        summary = gr.HTML(
            dimensions_summary(minimum_width(fields["base"].value)), elem_id="train-dimensions", js_on_load=None
        )
        with gr.Row():
            number("epochs", "الدورات (--epochs)", 15)
            number("steps", "خطوات الدورة", 500)
            fields["workers"] = gr.Slider(0, MAX_WORKERS, value=min(4, MAX_WORKERS), step=1, label="عمال البيانات")
            number("lr", "معدل التعلّم (--lr)", 0.0003, 1e-8, decimal=True)
        with gr.Accordion("خيارات التدريب المتقدمة", open=False):
            with gr.Row():
                path("repo", "مستودع الأوزان", "iw4p/ketab-ocr")
                path("extra_val", "تحقق إضافي (--extra-val)")
            with gr.Row():
                number("max_width", "أقصى عرض للسطر", 2048, 512)
                number("max_pixels", "بكسلات الدفعة", 24576)
                number("grad_accum", "خطوات تراكم التدرج", 4)
                number("warmup_steps", "خطوات الإحماء", 200, 0)
            with gr.Row():
                number("val_split", "نسبة التحقق", 0.05, 0, decimal=True, maximum=0.999)
                number("time_mask_prob", "احتمال حجب الزمن", 0.25, 0, decimal=True, maximum=1)
                number("ema_decay", "اضمحلال المتوسط المتحرك", 0.998, 0, decimal=True, maximum=1)
                number("seed", "البذرة العشوائية", 0, 0)
            fields["no_real_aug"] = gr.Checkbox(label="تعطيل تعزيز البيانات الحقيقية", value=False)

        def preview(*args):
            try:
                command = training_command(**dict(zip(fields, args)), validate=False)
                return subprocess.list2cmdline(command)
            except (TypeError, ValueError, OSError) as exc:
                return f"⚠ {exc}"

        def train(*args):
            yield from train_model(dict(zip(fields, args)))

        attach_help(**fields)
        inputs = list(fields.values())
        command = gr.Textbox(
            label="معاينة أمر التدريب",
            lines=4,
            max_lines=8,
            interactive=False,
            value=preview(*(component.value for component in inputs)),
            elem_classes=["studio-code"],
        )

        def select_edits(split):
            labels = TRAINING_DIR / "labels.tsv"
            count = len(labels.read_text(encoding="utf8").splitlines()) if labels.is_file() else 0
            if not count:
                raise gr.Error("احفظ تصحيحاً صالحاً أولاً.")
            gr.Info(f"عدد أسطر التدريب المتاحة {count}")
            return relative_name(TRAINING_DIR), "", 0 if count == 1 else split

        use_edits.click(
            select_edits, fields["val_split"], [fields["data"], fields["corpus"], fields["val_split"]]
        ).success(preview, inputs, command, show_progress="hidden")

        def apply_base(base, linked, width, heads, height):
            if not base or base in ("scratch", "v9"):
                floor = minimum_width(base or "scratch")
                if width and width < floor and heads and height:
                    step = height if linked else heads
                    adjusted = ((floor + step - 1) // step) * step
                    count = adjusted // height if linked else heads
                    notice = "رُفع العرض ليتوافق مع النموذج المختار."
                    return [adjusted, count, *([gr.skip()] * 4), dimensions_summary(floor, notice)]
                return [gr.skip()] * 6 + [dimensions_summary(floor)]
            try:
                dims = checkpoint_dimensions(base)
                width, heads, _, height, _ = dims
                incompatible = linked and width != heads * height
                notice = "فُصل الربط للحفاظ على أبعاد النموذج المختار." if incompatible else ""
                return [*dims, linked and not incompatible, dimensions_summary(max(16, width), notice)]
            except Exception as exc:
                gr.Warning(f"تعذّرت قراءة أبعاد الأوزان. {exc}")
                return [gr.skip()] * 7

        fields["base"].input(
            apply_base,
            [fields[k] for k in ("base", "linked", "width", "heads", "height")],
            [fields[k] for k in ("width", "heads", "layers", "height", "max_width", "linked")] + [summary],
            queue=False,
            show_progress="hidden",
        ).then(preview, inputs, command, show_progress="hidden")
        gr.on(
            [
                component.change if key in ("out", "height", "width", "heads", "linked") else component.input
                for key, component in fields.items()
                if key != "base"
            ],
            preview,
            inputs,
            command,
            queue=False,
            show_progress="hidden",
            trigger_mode="always_last",
        )
        start = gr.Button("بدء التدريب", variant="primary")
        action = start.click(train, inputs, terminal, concurrency_limit=None, show_progress="minimal")
        action.then(preview, inputs, command, show_progress="hidden")
        naming = [fields["base"], fields["out"]]
        gr.on(
            [item.change for item in naming],
            output_preview,
            naming,
            destination,
            queue=False,
            show_progress="hidden",
            trigger_mode="always_last",
        )
        action.then(output_preview, naming, destination, show_progress="hidden")
        return action, fields["base"]
