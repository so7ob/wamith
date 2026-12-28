"""Dataset preparation and construction of the reader command."""

import shutil

from web.config import DATA_DIR, FONTS_DIR, MODEL_DIR, existing_path, new_run, project_path, writable_path

from .model_catalog import checkpoint_dimensions
from .model_manager import resolve_reader
from .releases import begin_release, next_release, publish_release
from .runner import ProcessManager, script_command, worker_command


def font_command(core_only: bool) -> list[str]:
    return script_command("data/fetch_fonts.py", "--out", FONTS_DIR, *(["--core-only"] if core_only else []))


def upload_fonts(files) -> str:
    with ProcessManager("رفع الخطوط") as job:
        job.record.output = FONTS_DIR
        return job.append(_copy_fonts(files))


def _copy_fonts(files) -> str:
    if not files:
        raise ValueError("اختر ملفات الخطوط أولاً.")
    FONTS_DIR.mkdir(parents=True, exist_ok=True)
    names = []
    for file in files:
        source = existing_path(file)
        if source.suffix.lower() not in (".ttf", ".otf"):
            raise ValueError(f"امتداد الخط غير مدعوم: {source.name}")
        destination = FONTS_DIR / source.name
        if destination.exists() and destination.read_bytes() == source.read_bytes():
            names.append(destination.name)
            continue
        counter = 1
        while destination.exists():
            destination = FONTS_DIR / f"{source.stem}-{counter}{source.suffix}"
            counter += 1
        shutil.copy2(source, destination)
        names.append(destination.name)
    return "تم حفظ الخطوط في data/fonts\n" + "\n".join(names)


def corpus_command(max_lines, skip_eval) -> list[str]:
    return script_command(
        "data/build_corpus.py",
        "--out-corpus",
        DATA_DIR / "corpus.txt",
        "--eval-dir",
        DATA_DIR / "eval",
        "--max-lines",
        int(max_lines),
        *(["--skip-eval"] if skip_eval else []),
    )


def align_books(pdf, epub, seed, work, pages):
    job = ProcessManager("محاذاة كتاب", seed)
    try:
        pdf = existing_path(pdf, suffix=".pdf")
        epub = existing_path(epub, suffix=".epub")
        work = writable_path(work)
        with job:
            job.record.output = work
            run = new_run("align")
            resolved = run / "reader.txt"
            yield from resolve_reader(seed, resolved, job)
            lines = MODEL_DIR / "book/lines.onnx"
            if not lines.is_file():
                detector = run / "lines.txt"
                yield from job.run(worker_command("--resolve-lines", detector))
                lines = detector.read_text(encoding="utf-8")
            command = script_command(
                "data/align_books.py",
                "prepare",
                "--pdf",
                pdf,
                "--epub",
                epub,
                "--reader",
                resolved.read_text(encoding="utf-8"),
                "--lines-model",
                lines,
                "--work-dir",
                work,
            )
            if pages.strip():
                command += ["--pages", pages.strip()]
            yield from job.run(command)
            yield job.append(f"\nمجلد العمل: {work}\n")
    except Exception as exc:
        yield job.append(f"\n⚠ {exc}\n")


def minimum_width(base):
    if base == "scratch":
        return 16
    if base == "v9":
        return 256
    return max(16, checkpoint_dimensions(base)[0])


def validate_dimensions(base, width, heads, height, linked=False):
    if any(not isinstance(n, (int, float)) or not float(n).is_integer() or n <= 0 for n in (width, heads, height)):
        raise ValueError("أدخل أعداداً صحيحة موجبة للعرض والرؤوس والارتفاع.")
    if height % 8:
        raise ValueError("يجب أن يكون ارتفاع السطر من مضاعفات 8.")
    if width % heads:
        raise ValueError("يجب أن يقبل عرض النموذج القسمة على عدد رؤوس الانتباه.")
    if linked and width != height * heads:
        raise ValueError("عند الربط يجب أن يساوي العرض ارتفاع السطر مضروباً في عدد الرؤوس.")
    floor = minimum_width(base)
    if width < floor:
        raise ValueError(f"الحد الأدنى للعرض مع هذا الاختيار هو {floor}.")


def training_command(
    data,
    corpus,
    fonts,
    val,
    ratio,
    base,
    width,
    heads,
    layers,
    height,
    amp,
    epochs,
    steps,
    workers,
    lr,
    out,
    *,
    repo="iw4p/ketab-ocr",
    extra_val="",
    max_width=2048,
    warmup_steps=200,
    max_pixels=24576,
    grad_accum=4,
    val_split=0.05,
    time_mask_prob=0.25,
    ema_decay=0.998,
    no_real_aug=False,
    seed=0,
    linked=False,
    validate=True,
) -> list[str]:
    """Preview and execute the same argv. Only execution requires prepared datasets."""
    datasets = [project_path(p) for p in data.splitlines() if p.strip()]
    if not datasets and not corpus.strip():
        raise ValueError("حدد بيانات حقيقية أو مدونة اصطناعية.")
    validate_dimensions(base.strip(), width, heads, height, linked)
    if int(max_width) < 512:
        raise ValueError("يحتاج تصدير ONNX إلى عرض أقصى لا يقل عن 512.")
    if not 0 <= val_split < 1:
        raise ValueError("نسبة التحقق يجب أن تكون بين صفر وأقل من واحد.")
    base = base.strip()
    if base not in ("v9", "scratch"):
        base = str(existing_path(base, suffix=".safetensors") if validate else project_path(base))
    dst = next_release(base, out)
    command = script_command(
        "train/reader.py",
        "--base",
        base,
        "--repo",
        repo.strip(),
        "--name",
        dst.stem,
        "--d",
        int(width),
        "--heads",
        int(heads),
        "--layers",
        int(layers),
        "--line-height",
        int(height),
        "--synth-ratio",
        ratio,
        "--epochs",
        int(epochs),
        "--steps-per-epoch",
        int(steps),
        "--workers",
        int(workers),
        "--lr",
        lr,
        "--out",
        dst,
        "--training-report",
        dst.parent / "training.json",
        "--max-width",
        int(max_width),
        "--warmup-steps",
        int(warmup_steps),
        "--max-pixels",
        int(max_pixels),
        "--grad-accum",
        int(grad_accum),
        "--val-split",
        val_split,
        "--time-mask-prob",
        time_mask_prob,
        "--ema-decay",
        ema_decay,
        "--seed",
        int(seed),
    )
    if datasets:
        command += ["--data", *(str(p) for p in datasets)]
    training_sets = list(datasets)
    heldout_sets = []
    for flag, value in (("--val-data", val), ("--extra-val", extra_val)):
        if value.strip():
            folder = project_path(value)
            command += [flag, str(folder)]
            datasets.append(folder)
            heldout_sets.append(folder)
    if validate:
        for folder in datasets:
            existing_path(str(folder / "labels.tsv"))
        for folder in training_sets:
            if folder.is_relative_to(DATA_DIR / "eval"):
                raise ValueError("مجموعة الاختبار المخصصة للتقييم لا تُستخدم للتدريب.")
            if any(folder.is_relative_to(other) or other.is_relative_to(folder) for other in heldout_sets):
                raise ValueError("تداخل مسارات التدريب والتحقق. اختر مجموعات مستقلة.")
        if training_sets:
            from .datasets import assert_disjoint

            references = [*heldout_sets, *[p.parent for p in (DATA_DIR / "eval").rglob("labels.tsv")]]
            assert_disjoint(training_sets, references)
    if corpus.strip():
        text_file = project_path(corpus)
        if not validate and (not text_file.is_file() or not text_file.stat().st_size):
            raise ValueError("المدونة فارغة أو مفقودة. أنشئها من «البيانات والخطوط» أو امسح المسار للصور وحدها.")
        font_dir = project_path(fonts)
        if validate:
            from PIL import features

            from data.corpus_text import read_corpus

            read_corpus(text_file, check_only=True)
            existing_path(str(font_dir), directory=True)
            if not any(p.suffix.lower() in (".ttf", ".otf") for p in font_dir.iterdir()):
                raise ValueError("اختر مجلد خطوط يحتوي ملفات TTF أو OTF.")
            if not features.check("raqm"):
                raise ValueError("التدريب الصناعي يحتاج دعم RAQM وFriBiDi في Pillow لتشكيل الحروف العربية.")
        command += ["--synth-corpus", str(text_file), "--fonts-dir", str(font_dir)]
    if amp:
        command.append("--amp")
    if no_real_aug:
        command.append("--no-real-aug")
    return command


def train_model(options):
    job = ProcessManager("تدريب النموذج", options["out"] or options["base"])
    try:
        with job:
            command = training_command(**options)
            record = begin_release(job, command)
            yield from job.run(command)
            yield publish_release(job, record)
    except Exception as exc:
        yield job.append(f"\n⚠ {exc}\n")
