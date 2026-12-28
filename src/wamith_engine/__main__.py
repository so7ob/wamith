import argparse
import json
import sys
from pathlib import Path

from .reader import Engine, ResourcesError, digest, preview


def save(source, out, record):
    import jsonschema
    from PIL import ImageDraw

    schema = json.loads(Path(__file__).with_name("page.schema.json").read_bytes())
    payload = json.dumps(
        record,
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
        default=lambda x: x.item(),
    )
    jsonschema.validate(json.loads(payload), schema)
    frame = preview(source, record)
    if digest(source) != record["source"]["sha256"]:
        raise ValueError("Input changed")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    # The contract file is the commit marker. Never reuse an earlier run directory.
    if frame is not None:
        frame.save(out / "frame.png")
        draw = ImageDraw.Draw(frame)
        for region in record["regions"]:
            draw.rectangle(
                region["box"],
                outline="#077c72" if "asset" not in region else "#ae6c21",
                width=3,
            )
        frame.save(out / "regions.png")
    (out / "page.txt").write_bytes(record["text"].encode("utf-8"))
    if (out / "page.txt").read_bytes().decode() != json.loads(payload)["text"]:
        raise OSError("Text mismatch")
    temp = out / ".page.tmp"
    temp.write_text(payload + "\n", encoding="utf-8")
    temp.rename(out / "page.json")


def main():
    cli = argparse.ArgumentParser(
        prog="wamith", description="Wamith | وميض للقراءة المحلية"
    )
    read = cli.add_subparsers(required=True).add_parser(
        "recognize-page", help="قراءة صفحة وإخراج النص والمناطق"
    )
    read.add_argument("--input", required=True, type=Path)
    read.add_argument("--model", default="baseline")
    read.add_argument("--page", default=1, type=int)
    read.add_argument("--mode", choices=("auto", "ocr", "native"), default="auto")
    read.add_argument(
        "--profile", choices=("quality", "balanced", "fast"), default="quality"
    )
    read.add_argument("--out", required=True, type=Path, help="مجلد جديد للنتيجة")
    args = cli.parse_args()
    try:
        if args.out.exists() or args.out.is_symlink():
            raise FileExistsError
        result = Engine().recognize_page(
            args.input,
            page=args.page,
            model=args.model,
            profile=args.profile,
            mode=args.mode,
        )
        save(args.input, args.out, result)
    except FileExistsError:
        message = "الوجهة موجودة. اختر مجلدًا جديدًا."
    except ResourcesError as e:
        message = str(e)
    except OSError:
        message = "تعذرت قراءة المدخل أو كتابة النتيجة. تحقق من الملف والصلاحيات."
    except Exception:
        message = "فشلت القراءة. تحقق من صيغة الملف ورقم الصفحة والموارد."
    else:
        print("تم حفظ page.txt وpage.json.")
        return 0
    print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
