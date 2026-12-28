"""Discover reader exports and their trainable checkpoints without loading PyTorch."""

import json
from functools import lru_cache
from pathlib import Path

from web.config import MODEL_DIR, ROOT_DIR, project_path, scan_custom_models, scan_model_files


def relative_name(path: Path) -> str:
    return path.relative_to(ROOT_DIR).as_posix() if path.is_relative_to(ROOT_DIR) else str(path)


@lru_cache(maxsize=256)
def _inspect(path: Path, modified: int, size: int):
    # Include size and modification time in the cache key so replaced models are inspected again.
    if path.suffix.lower() == ".safetensors":
        from safetensors import safe_open

        with safe_open(path, framework="np") as weights:
            meta = weights.metadata() or {}
        if not meta.get("alphabet"):
            return None
        architecture = json.loads(meta.get("config", "{}"))
        return (
            "Safetensors",
            tuple(
                int(v)
                for v in (
                    architecture.get("d", 384),
                    architecture.get("heads", 6),
                    architecture.get("layers", 6),
                    meta.get("line_height", 64),
                    meta.get("max_width", 2048),
                )
            ),
        )

    import onnx

    graph = onnx.load(str(path), load_external_data=False)
    if not any(m.key == "alphabet" for m in graph.metadata_props):
        return None
    types = {t.data_type for t in graph.graph.initializer}
    if types & {onnx.TensorProto.INT8, onnx.TensorProto.UINT8}:
        return "INT8", None
    if types & {onnx.TensorProto.FLOAT16, onnx.TensorProto.BFLOAT16}:
        return "FP16", None
    return "FP32", None


def inspect_model(path: Path):
    stat = path.stat()
    return _inspect(path, stat.st_mtime_ns, stat.st_size)


def local_models():
    """Ignore unrelated models and files still being written by an export."""
    files = [Path(s) for s in scan_custom_models()] + scan_model_files(".safetensors")
    for path in files:
        try:
            info = inspect_model(path)
            if info:
                yield relative_name(path), info[0], path.stat().st_size / 1e6
        except Exception:
            continue


def checkpoint_dimensions(value):
    if not value or value in ("v9", "scratch"):
        return None
    info = inspect_model(project_path(value))
    if not info or info[0] != "Safetensors":
        raise ValueError("اختر أوزان قارئ ورقة بصيغة safetensors.")
    return info[1]


def local_reader(version):
    return MODEL_DIR / "models" / f"{version}.onnx"
