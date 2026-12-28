"""Local Arabic OCR evaluation against independent references and optional saved Mistral JSON."""

import argparse
import json
import re
import time
import unicodedata
from pathlib import Path

import psutil
from rapidfuzz.distance import Levenshtein

from web import config
from web.core.book_manager import read_json, write_json

from .configuration import Options
from .documents import InvalidDocument
from .extraction import Reader, extract

MARKS = re.compile(r"[\u064b-\u065f\u0670]")
TABLE_RULE = re.compile(r"^[| :\-]+$")


def clean(text):
    value = unicodedata.normalize("NFC", text)
    value = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"(?m)^\s*(?:#{1,6}|>)\s*", "", value)
    value = re.sub(r"(?m)^\s*\|[| :\-]+\|\s*$", "", value)
    value = value.replace("**", "").replace("[متن]", "").replace("[حاشية]", "").replace("|", " ")
    return " ".join(value.split())


def marks(text):
    result = []
    position = 0
    for char in text:
        if MARKS.fullmatch(char):
            result.append((position, char))
        else:
            position += 1
    return result


def score(reference, output):
    truth = clean("\n".join(reference["lines"]))
    predicted = clean(output)
    compact = MARKS.sub("", predicted)
    locations = [compact.find(MARKS.sub("", clean(line))) for line in reference["lines"]]
    pairs = list(zip(locations, locations[1:]))
    order = sum(0 <= a < b for a, b in pairs)
    expected_marks = marks(truth)
    actual_marks = marks(predicted)
    same_marks = len(set(expected_marks) & set(actual_marks))
    cells = [clean(c) for row in reference.get("table", []) for c in row]
    observed = [
        clean(c)
        for line in output.splitlines()
        if "|" in line and not TABLE_RULE.fullmatch(line.strip())
        for c in line.strip().strip("|").split("|")
    ]
    notes = reference.get("notes", [])
    return {
        "char_errors": Levenshtein.distance(truth, predicted),
        "chars": len(truth),
        "word_errors": Levenshtein.distance(truth.split(), predicted.split()),
        "words": len(truth.split()),
        "mark_matches": same_marks,
        "mark_total": len(expected_marks) + len(actual_marks),
        "order_correct": order,
        "order_pairs": len(pairs),
        "cells_correct": sum(a == b for a, b in zip(cells, observed)),
        "cells_total": max(len(cells), len(observed)),
        "notes_correct": sum(clean(note) in predicted for note in notes),
        "notes_total": len(notes),
    }


def summarize(rows):
    total = {key: sum(row[key] for row in rows) for key in rows[0]}

    def rate(numerator, denominator, factor=1):
        return round(100 * factor * total[numerator] / total[denominator], 2) if total[denominator] else None

    return {
        "cer_pct": rate("char_errors", "chars"),
        "wer_pct": rate("word_errors", "words"),
        "mark_f1_pct": rate("mark_matches", "mark_total", 2),
        "order_pct": rate("order_correct", "order_pairs"),
        "table_pct": rate("cells_correct", "cells_total"),
        "notes_pct": rate("notes_correct", "notes_total"),
    }


def compare(references, predictions):
    if set(references) != set(predictions):
        raise ValueError("يجب أن تتطابق أسماء الملفات وأرقام الصفحات مع المرجع.")
    rows = {key: score(reference, predictions[key]) for key, reference in references.items()}
    categories = {row["category"] for row in references.values()}
    return {
        "overall": summarize(list(rows.values())),
        "by_type": {
            name: summarize([rows[k] for k in rows if references[k]["category"] == name]) for name in sorted(categories)
        },
        "per_page": rows,
    }


def saved_mistral(folder, references):
    results = {}
    for key in references:
        filename, index = key.rsplit("#", 1)
        document = read_json(folder / (filename + ".json"))
        pages = [page for page in document["pages"] if page["index"] == int(index)]
        if len(pages) != 1 or not isinstance(pages[0].get("markdown"), str):
            raise ValueError(f"نتيجة Mistral مفقودة أو مكررة للصفحة {key}")
        results[key] = pages[0]["markdown"]
    return results


def make_sample(root):
    """Reference text is authored before rendering. No recognition result enters the labels."""
    from PIL import Image, ImageDraw, ImageFont

    root.mkdir(parents=True, exist_ok=True)
    font = config.FONTS_DIR / "Cairo.ttf"
    samples = [
        (
            "تراث",
            [
                "باب القراءة",
                "قال المصنّف إن العلم نور، وطلبه عبادة.",
                "فصل في آداب الطالب",
                "وعلى الطالب أن يصبر على التعلّم.",
            ],
        ),
        ("تشكيل", ["الْعِلْمُ نُورٌ", "قَرَأَ الطَّالِبُ الْكِتَابَ فِي الْمَكْتَبَةِ.", "وَكَتَبَ دَرْسًا جَدِيدًا بِخَطٍّ جَمِيلٍ."]),
        ("مختلط", ["تقرير المبيعات", "رقم الفاتورة ABC 123", "القيمة الإجمالية 2500 ريال", "تاريخ التسجيل 2025/10/15"]),
        (
            "حواشٍ",
            [
                "مقدمة الكتاب",
                "ورد هذا القول في الفصل الأول (1).",
                "والشرح يوضح المقصود من العبارة.",
                "(1) انظر الصفحة السابقة.",
            ],
        ),
        (
            "أعمدة",
            [
                "العمود الأول",
                "يمتد النص في الجهة اليمنى.",
                "وهذا آخر السطر الأول.",
                "العمود الثاني",
                "هنا تبدأ الجهة اليسرى.",
                "وهذا آخر السطر الثاني.",
            ],
        ),
        ("جودة منخفضة", ["قراءة النصوص", "تختلف جودة الصور عند المسح.", "تحتاج الصفحة إلى عناية خاصة."]),
        ("جدول", ["بيان الحسابات", "الحساب المبلغ", "المبيعات 1500", "المصروفات 250"]),
    ]
    refs = {}
    for index, (category, lines) in enumerate(samples):
        name = f"arabic-{index + 1:02d}.png"
        image = Image.new("RGB", (1600, 1900), "white")
        draw = ImageDraw.Draw(image)
        for i, line in enumerate(lines):
            x, y = 1480, 130 + i * 135
            if category == "أعمدة":
                x, y = (1480 if i < 3 else 730), 150 + (i % 3) * 125
            if category == "حواشٍ" and i == 3:
                y = 1620
            size = 68 if i == 0 else 43
            face = ImageFont.truetype(str(font), size)
            if category == "جدول" and i:
                label, value = line.split()
                for column, cell in enumerate((label, value)):
                    right = 1450 - column * 600
                    draw.rectangle((right - 600, y, right, y + 135), outline="black", width=3)
                    draw.text((right - 25, y + 10), cell, font=face, anchor="ra", direction="rtl", fill="black")
            else:
                draw.text((x, y), line, font=face, anchor="ra", direction="rtl", fill="black")
        if category == "جودة منخفضة":
            image = image.resize((650, 772)).resize((1600, 1900))
        image.save(root / name)
        ref = {"category": category, "lines": lines}
        if category == "جدول":
            ref["table"] = [line.split() for line in lines[1:]]
        if category == "حواشٍ":
            ref["notes"] = [lines[-1]]
        refs[name + "#0"] = ref
    write_json(root / "references.json", refs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--model", default="v1")
    parser.add_argument("--mistral", type=Path)
    args = parser.parse_args()
    root = args.folder.resolve()
    if args.generate:
        if (root / "references.json").exists():
            raise ValueError("اختر مجلداً جديداً لإنشاء مجموعة الاختبار.")
        make_sample(root)
    refs = read_json(root / "references.json")
    if not refs:
        raise ValueError("مجموعة المرجع فارغة.")
    reader, predictions = Reader(), {}
    start = time.monotonic()
    for filename in dict.fromkeys(key.rsplit("#", 1)[0] for key in refs):
        if Path(filename).name != filename:
            raise ValueError("استخدم أسماء ملفات محلية فقط.")
        try:
            docs, count = extract(root / filename, filename, "", Options(model=args.model), reader)
        except InvalidDocument as exc:
            if "لم يُعثر على نص" not in str(exc):
                raise
            docs, count = [], 1
        for i in range(count):
            predictions[f"{filename}#{i}"] = ""
        for doc in docs:
            predictions[f"{filename}#{doc['metadata']['page']}"] = doc["page_content"]
    elapsed = time.monotonic() - start
    metrics = compare(refs, predictions)
    metrics.update(
        seconds=round(elapsed, 2),
        pages_per_minute=round(60 * len(refs) / elapsed, 2),
        ram_mb=round(psutil.Process().memory_info().rss / 1e6, 2),
    )
    report = {"model": args.model, "pages": len(refs), "waraqa": metrics}
    if args.mistral:
        baseline = compare(refs, saved_mistral(args.mistral, refs))
        report["mistral"] = baseline
        report["comparison"] = {}
        for metric, value in metrics["overall"].items():
            other = baseline["overall"][metric]
            if value is not None and other is not None:
                factor = -1 if metric in ("cer_pct", "wer_pct") else 1
                delta = (value - other) * factor
                report["comparison"][metric] = "equal" if not delta else "waraqa" if delta > 0 else "mistral"
    target = root / ("report-" + Path(args.model).stem + ".json")
    write_json(target, report)
    print(json.dumps(report["waraqa"]["overall"], ensure_ascii=False), target)


if __name__ == "__main__":
    main()
