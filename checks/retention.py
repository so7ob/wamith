"""Additional compatibility probes on disposable, author-generated assets."""

from pathlib import Path
import json
import os
import subprocess as sp
import sys
import time
import shutil

import numpy as np
import onnx
from onnx import helper, TensorProto as T, numpy_helper
from train.quantize import export_int8_dynamic, export_fp16_weights
from web.api import control
from web.api.jobs import Queue, Job, TTL
from web.api.configuration import Options
from web.core.history import initialize
from web.core.ocr_engine import convert_ocr, open_book
from web.core.importer import inspect_upload
from web.core.releases import sync_releases
from web.core.history import database
from web import config

root = Path("/results")
report = {}
initialize()
sync_releases()
with database() as db:
    stored = {r[0] for r in db.execute("SELECT name FROM model_releases")}
assert stored == {
    p.parent.name for p in config.TRAINED_MODELS_DIR.glob("*/release.json")
}
report["releases"] = sorted(stored)
source = "/samples/arabic.png"
for status, book in convert_ocr(
    source, "", 1, "v1", "", False, "تحقق مكرر", "ص {page}", whole_page=True
):
    pass
assert book
assert book.directory.name in inspect_upload(source)[2]
assert len(open_book(book.directory.name).pages) == 1
report["duplicate"] = True
queue = Queue()
try:
    path = root / "queue.txt"
    shutil.copyfile("/samples/plain.txt", path)
    job = Job(path, path.name, "text/plain", Options(model="v1"), True)
    queue.submit(job)
    assert job.done.wait(20)
    assert job.state == "completed" and not path.exists()
    with queue.lock:
        assert queue.jobs[job.id].result
        job.finished = time.monotonic() - TTL - 1
        queue.prune()
        assert job.id not in queue.jobs
    report["expiry_and_cleanup"] = True
finally:
    queue.close()
try:
    control.start()
    assert control.health()["ready"] and "recent" in control.admin("stats")
    control.restart()
    assert control.health()["ready"]
finally:
    control.stop()
assert not control.health()
report["admin_restart"] = True

# Quantize only a generated test graph. No project model is writable.
toy = root / "toy.onnx"
spec = lambda n: helper.make_tensor_value_info(n, T.FLOAT, [1, 64])
weight = numpy_helper.from_array(np.eye(64, dtype="float32"), name="W")
node = helper.make_node("MatMul", ["X", "W"], ["Y"])
net = helper.make_graph([node], "fixture", [spec("X")], [spec("Y")], [weight])
onnx.save(
    helper.make_model(net, ir_version=9, opset_imports=[helper.make_opsetid("", 17)]),
    toy,
)
for mode, dtype in [("int8", T.INT8), ("uint8", T.UINT8), ("fp16w", T.FLOAT16)]:
    dest = root / (mode + ".onnx")
    if mode == "fp16w":
        export_fp16_weights(toy, dest, mode)
    else:
        export_int8_dynamic(toy, dest, mode, signed=mode == "int8")
    net = onnx.load(dest)
    onnx.checker.check_model(net)
    assert any(
        x.data_type == dtype and np.prod(x.dims) == 4096 for x in net.graph.initializer
    )
    report[mode] = True
# Exercise the old environment key with no WAMITH overrides.
env = {k: v for k, v in os.environ.items() if not k.startswith("WAMITH_")}
env.update(WARAQA_STUDIO_HOME="/results/legacy", WARAQA_API_PORT="18523")
sp.run(
    [
        sys.executable,
        "-I",
        "-c",
        """from web.config import STUDIO_HOME
from web.api.configuration import API_PORT
assert str(STUDIO_HOME)=='/results/legacy' and API_PORT==18523""",
    ],
    env=env,
    check=True,
)
report["legacy_settings"] = True
(root / "retention.json").write_text(json.dumps(report, indent=2))
