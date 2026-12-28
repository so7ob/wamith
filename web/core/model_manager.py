"""Reader selection, quantization and comparable benchmark reports."""

import json
from pathlib import Path

from web.config import OUTPUT_DIR, ROOT_DIR, STANDARD_MODELS, existing_path, model_file, new_run, project_path

from .model_catalog import inspect_model, local_reader
from .releases import begin_release, next_release, publish_release
from .runner import ProcessManager, script_command, worker_command


def ocr_model_args(version: str, custom: str | None) -> list[str]:
    if custom and custom.strip():
        return ["--model", str(model_file(custom))]
    if version not in STANDARD_MODELS:
        raise ValueError("اختر إصدار النموذج القياسي.")
    return ["--version", version]


def resolve_reader(value: str, destination: Path, job: ProcessManager):
    """Resolve standard models in a cancellable worker, or accept a local ONNX file."""
    if value in STANDARD_MODELS and local_reader(value).is_file():
        destination.write_text(str(local_reader(value)), encoding="utf-8")
    elif value in STANDARD_MODELS:
        yield from job.run(worker_command("--resolve-reader", value, destination))
    else:
        destination.write_text(str(model_file(value)), encoding="utf-8")


def quantize_command(source, out, mode) -> list[str]:
    src = model_file(source)
    info = inspect_model(src)
    if not info or info[0] != "FP32":
        raise ValueError("يتطلب التكميم نموذج قراءة ONNX كامل الدقة FP32.")
    if mode not in ("fp16w", "int8"):
        raise ValueError("اختر طريقة التكميم.")
    dst = next_release(src, out, mode)
    return script_command("train/quantize.py", "--src", src, "--out", dst, "--mode", mode, "--version", dst.stem)


def benchmark_models(candidate, data, baseline, no_crop):
    job = ProcessManager("تقييم ومقارنة", candidate)
    try:
        dataset = existing_path(data, directory=True)
        existing_path(str(dataset / "labels.tsv"))
        with job:
            run = new_run("benchmark")
            job.record.output = run
            reports = []
            for name, value in (("النموذج المختار", candidate), ("النموذج القياسي", baseline)):
                resolved = run / f"reader-{len(reports)}.txt"
                yield from ((log, "", []) for log in resolve_reader(value, resolved, job))
                resolved_path = Path(resolved.read_text(encoding="utf-8"))
                release_path = resolved_path.parent / "release.json"
                if release_path.is_file():
                    training = json.loads(release_path.read_text(encoding="utf-8")).get("training") or {}
                    train_folders = []
                    for item in training.get("datasets", []):
                        train_path = project_path(item["path"])
                        if train_path.is_relative_to(ROOT_DIR):
                            train_path = project_path(train_path.relative_to(ROOT_DIR).as_posix())
                        if dataset.is_relative_to(train_path) or train_path.is_relative_to(dataset):
                            raise ValueError("مجموعة الاختبار تتداخل مع مجلد بيانات التدريب المسجل لهذا النموذج.")
                        train_folders.append(train_path)
                    from .datasets import assert_disjoint

                    assert_disjoint(train_folders, [dataset])
                report = run / f"report-{len(reports)}.json"
                command = script_command(
                    "eval/benchmark.py",
                    "lines",
                    "--model",
                    resolved.read_text(encoding="utf-8"),
                    "--data",
                    dataset,
                    "--json-out",
                    report,
                    *(["--no-crop"] if no_crop else []),
                )
                yield from ((log, "", []) for log in job.run(command))
                reports.append((name, value, json.loads(report.read_text(encoding="utf-8")), str(report)))
            rows = [
                "| النموذج | CER دقيق | CER دون تشكيل | CER للنص الأساسي | WER | سطر/ثانية | "
                "ms/سطر | ذروة RAM للعملية MB |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
            for name, _, rep, _ in reports:
                ram = rep.get("peak_process_ram_mb")
                ms = rep.get("reading_ms_per_line")
                filename = Path(rep.get("model") or "").name
                rows.append(
                    f"| {name} · {filename} | {rep['cer_strict']:.2%} | {rep['cer_no_tashkeel']:.2%} | "
                    f"{rep['cer_base']:.2%} | {rep['wer_strict']:.2%} | {rep['lines_per_sec']:.1f} | "
                    f"{'—' if ms is None else round(ms, 1)} | {ram if ram is not None else '—'} |"
                )
            if reports[0][2].get("dataset_sha256") != reports[1][2].get("dataset_sha256"):
                raise ValueError("تغيرت مجموعة الاختبار أثناء المقارنة.")
            diff = (reports[0][2]["cer_strict"] - reports[1][2]["cer_strict"]) * 100
            rows.append(f"\nفرق CER الدقيق (المختار − القياسي) **{diff:+.2f} نقطة مئوية**.")
            rows.append(
                f"\nعدد الأسطر المرجعية {reports[0][2]['n_lines']}. الزمن يشمل المعالجة والاستدلال. قياس VRAM غير متاح."
            )
            yield job.log, "\n".join(rows), [row[3] for row in reports]
    except Exception as exc:
        yield job.append(f"\n⚠ {exc}\n"), "", []


def comparison_history():
    from html import escape

    rows = []
    directories = sorted(OUTPUT_DIR.glob("benchmark-*"), key=lambda p: p.stat().st_mtime, reverse=True)
    for folder in directories[:30]:
        for report in sorted(folder.glob("report-*.json")):
            try:
                data = json.loads(report.read_text(encoding="utf-8"))
                name = Path(data.get("model") or "نموذج سابق").name
                rows.append(
                    (
                        folder.name,
                        name,
                        data.get("n_lines"),
                        f"{data['cer_strict']:.2%}",
                        f"{data['wer_strict']:.2%}",
                        f"{data['lines_per_sec']:.1f}",
                        data.get("peak_process_ram_mb", "—"),
                        (data.get("dataset_sha256") or "—")[:12],
                    )
                )
            except (OSError, ValueError, KeyError):
                continue
    if not rows:
        return "<p>لا توجد مقارنات محفوظة. اختر مجموعة اختبار مستقلة وابدأ التقييم.</p>"
    return (
        '<div class="history-table"><table><thead><tr>'
        + "".join(
            f"<th>{x}</th>"
            for x in ("العملية", "النموذج", "الأسطر", "CER", "WER", "سطر/ثانية", "RAM MB", "بصمة الاختبار")
        )
        + "</tr></thead><tbody>"
        + "".join("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>" for row in rows)
        + "</tbody></table></div>"
    )


def quantize_model(source, out, mode):
    job = ProcessManager("تكميم النموذج", mode)
    try:
        with job:
            command = quantize_command(source, out, mode)
            src = model_file(source)
            dst = Path(command[command.index("--out") + 1])
            record = begin_release(job, command, mode)
            for log in job.run(command):
                yield log, ""
            publish_release(job, record)
            before = src.stat().st_size / 1e6
            after = dst.stat().st_size / 1e6
            yield job.log, f"الحجم الأصلي {before:.2f} MB  ·  بعد التكميم {after:.2f} MB  ·  {dst}"
    except Exception as exc:
        yield job.append(f"\n⚠ {exc}\n"), ""
