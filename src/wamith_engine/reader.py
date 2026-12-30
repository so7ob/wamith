"""Local-only model resolution and lossless adaptation of Waraqa page data."""

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import pymupdf
import waraqa
from PIL import Image, ImageOps

from . import __version__
from .documents import IMAGES, documents, identify
from .pipeline import read_pages, render_pages


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@dataclass(frozen=True)
class Options:
    model: str
    profile: str
    mode: str
    max_pages: int = 500
    save_books: bool = False


class ResourcesError(ValueError):
    pass


class Engine:
    """One serialized, reusable CPU session per instance, pinned to local R00 weights."""

    def __init__(self, models=None):
        home = (
            os.getenv("WAMITH_HOME")
            or os.getenv("WARAQA_STUDIO_HOME")
            or Path.home() / ".local/share/wamith"
        )
        self.root = (
            Path(
                models or os.getenv("WAMITH_MODELS") or Path(home) / "models"
            ).expanduser()
            / "waraqa"
        )
        self.pins = json.loads(Path(__file__).with_name("baseline.json").read_text())
        self.lock = threading.Lock()
        self.signature = None
        self.loads = 0

    variants = {
        "v1-fp32": "97d5f73dc2abf55ffe306720f4d5681636b6cf784eaaa9c8582b12cb44904ca9",
        "v1-int8": "37acb6288f5d557b0dbf16cbd864baa7aedd6cd10e630fbf8f4f2b5ce5b9f8a6",
    }

    def resources(self, name):
        if name in {"baseline", "v1"}:
            return "models/v1.onnx", self.pins
        if name not in self.variants:
            raise ResourcesError("معرّف القارئ غير معتمد لهذا العقد.")
        path = "models/" + name + ".onnx"
        return path, {
            **{k: v for k, v in self.pins.items() if k != "models/v1.onnx"},
            path: self.variants[name],
        }

    def get(self, name, profile):
        from waraqa.book.convert import ModelPaths, load_models_from_paths

        path, pins = self.resources(name)
        keys = [
            path,
            *(
                "book/" + s + ".onnx"
                for s in ("lines", "layout", "couplets", "english", "tables")
            ),
        ]
        paths = [self.root / k for k in keys]
        try:
            stats = [p.stat() for p in paths]
            signature = (
                path,
                profile,
                *((s.st_ino, s.st_mtime_ns, s.st_ctime_ns, s.st_size) for s in stats),
            )
            if self.signature != signature:
                if any(digest(p) != pins[k] for p, k in zip(paths, keys)):
                    raise ResourcesError("بصمة أحد موارد القراءة غير مطابقة للمرجع.")
                self.threads = min(
                    max(2, os.cpu_count() or 1), 4 if profile == "fast" else 6
                )
                self.models = load_models_from_paths(
                    ModelPaths(*map(str, paths)), threads=self.threads
                )
                self.signature = signature
                self.loads += 1
        except OSError as exc:
            raise ResourcesError(
                "تعذر فتح الأوزان المحلية. تحقق من WAMITH_MODELS."
            ) from exc
        return self.models

    def recognize_page(
        self, source, *, page=1, model="baseline", profile="quality", mode="auto"
    ):
        if type(page) is not int or page < 1:
            raise ValueError("Invalid page number")
        return self.recognize(
            source, model=model, profile=profile, mode=mode, select=page
        )[0]

    def recognize(
        self, source, *, model="baseline", profile="quality", mode="auto", select=None
    ):
        path_key, pins = self.resources(model)
        if profile not in {"fast", "balanced", "quality"} or mode not in {
            "auto",
            "native",
            "ocr",
        }:
            raise ValueError("Invalid reading mode")
        with self.lock:
            start = time.perf_counter()
            path = Path(source)
            if path.stat().st_size > 100 * 1024**2:
                raise ValueError("Size limit exceeded")
            sha = digest(path)
            ext = identify(path, path.name, "")
            opt = Options(model, profile, mode)
            if ext == ".pdf" or ext in IMAGES:
                # Whole-document context is required by fix_book, even for one selected page.
                frames = [
                    (p, None, method)
                    for p, _, method in read_pages(
                        path, ext, opt, self, lambda: None, lambda *_: None
                    )
                ]
                texts = render_pages([p for p, _, _ in frames], True)
            else:
                texts = list(documents(path, ext, True))
                frames = [(None, {}, "native")] * len(texts)
            if not 1 <= len(texts) <= opt.max_pages or (
                select is not None and not 1 <= select <= len(texts)
            ):
                raise ValueError("Invalid page count or number")
            elapsed = time.perf_counter() - start
            results = []
            for n, ((p, _, method), text) in enumerate(
                zip(frames, texts, strict=True), 1
            ):
                if select is not None and select != n:
                    continue
                reader = None
                if method == "ocr":
                    reader = dict(
                        id=Path(path_key).stem,
                        version=self.models.reader.version,
                        sha256=pins[path_key],
                        resources=dict(pins),
                        threads=self.threads,
                    )
                layout = _layout(path, ext, n, p, method)
                results.append(
                    dict(
                        contract="wamith.page/1",
                        source=dict(id="sha256:" + sha, sha256=sha, type=ext),
                        page=n,
                        engine=dict(
                            name="Waraqa",
                            version=waraqa.__version__,
                            adapter=__version__,
                        ),
                        reader=reader,
                        method=method,
                        settings=dict(
                            profile=profile,
                            mode=mode,
                            model=model,
                            output="markdown",
                            max_pages=opt.max_pages,
                            retry_weak=method == "ocr" and profile == "quality",
                        ),
                        seconds=elapsed,
                        warnings=[] if text.strip() else ["empty-page"],
                        text=text,
                        **layout,
                    )
                )
            if sha != digest(path):
                raise ValueError("Source changed")
            # Use exactly the same JSON-native structures in the API and on disk.
            return json.loads(
                json.dumps(results, allow_nan=False, default=lambda value: value.item())
            )


def _layout(path, ext, n, page, method):
    result = dict(
        coordinates=None,
        lines=[],
        regions=[],
        geometry=None,
        scores=[],
        word_confidence=None,
        word_reason="line-scores-only" if method == "ocr" else "native",
        confidence_scale=[0, 1],
    )
    if page is None:
        return result
    raw = page.to_dict()
    raw.pop("image_path", None)
    if raw.get("source"):
        raw["source"].pop("pdf", None)
    transform = dict(rotation_ccw=page.rotation, crop=None)
    if ext == ".pdf":
        with pymupdf.open(path) as doc:
            pdf = doc[n - 1]
            transform.update(
                scale=page.source.scale,
                pdf_rotation_cw=pdf.rotation,
                crop=list(pdf.cropbox),
                rotation_matrix=list(pdf.rotation_matrix),
            )
    else:
        with Image.open(path) as image:
            image.seek(n - 1)
            transform.update(
                original=list(image.size), exif=image.getexif().get(274, 1)
            )
            w, h = ImageOps.exif_transpose(image).size
            width, height = (
                (page.height, page.width)
                if page.rotation in (90, 270)
                else (page.width, page.height)
            )
            transform.update(scale_x=width / w, scale_y=height / h)
    result.update(
        geometry=raw,
        scores=getattr(page, "_recognition_scores", []),
        coordinates=dict(
            unit="px",
            origin="top-left",
            width=page.width,
            height=page.height,
            box="xyxy",
            transform=transform,
        ),
    )
    by_box = {
        (tuple(v["box"]), v["text"]): v["score"] for v in result["scores"] if "box" in v
    }
    for seq, i in enumerate(page.order, 1):
        row = raw["lines"][i]
        value = by_box.get((tuple(row["box"]), row["text"]))
        item = dict(
            id=f"p{n}-l{i}",
            sequence=seq,
            source_index=i,
            box=row["box"],
            text=row["text"],
            role=row["role"],
            confidence=value,
            reason=None
            if value is not None
            else ("native" if method == "native" else "no-matching-line-score"),
        )
        result["lines"].append(item)
        result["regions"].append(
            dict(id=item["id"], role=item["role"], box=item["box"], sequence=seq)
        )
    for i, asset in enumerate(raw["assets"]):
        result["regions"].append(
            dict(
                id=f"p{n}-a{i}",
                role=asset["label"],
                box=asset["box"],
                sequence=None,
                asset=asset,
            )
        )
    return result


def preview(path, record):
    """The exact pixel frame for line and region overlays."""
    c = record["coordinates"]
    if c is None:
        return None
    t = c["transform"]
    index = record["page"] - 1
    if record["source"]["type"] == ".pdf":
        with pymupdf.open(path) as doc:
            pix = doc[index].get_pixmap(
                matrix=pymupdf.Matrix(t["scale"], t["scale"]),
                colorspace=pymupdf.csRGB,
                alpha=False,
            )
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    else:
        with Image.open(path) as original:
            original.seek(index)
            image = ImageOps.exif_transpose(original).convert("RGB")
            limit = {"quality": 4000, "balanced": 2800, "fast": 1800}[
                record["settings"]["profile"]
            ]
            image.thumbnail((limit, limit))
    return image.rotate(t["rotation_ccw"], expand=True).crop(
        (0, 0, c["width"], c["height"])
    )
