"""Small offline regression checks. Run with python -m pytest web/test_studio.py."""

import json

import pytest

from web import config
from web.core.book_manager import BookSession, apply_edits, read_json
from web.core.ocr_engine import _map_box, _match_lines, _split_text
from web.core.reading_order import restore_inline_notes
from web.core.runner import ProcessManager
from web.core.training import training_command


def test_reader_catalog_separates_weights_and_compact_models(tmp_path):
    pytest.importorskip("gradio")
    onnx = pytest.importorskip("onnx")
    from web.core.model_catalog import inspect_model
    from web.ui.components import choices_for

    models = []
    for kind, dtype in [
        ("FP32", onnx.TensorProto.FLOAT),
        ("FP16", onnx.TensorProto.FLOAT16),
        ("INT8", onnx.TensorProto.INT8),
    ]:
        path = tmp_path / f"{kind}.onnx"
        tensor = onnx.helper.make_tensor("weight", dtype, [1], [1])
        model = onnx.helper.make_model(onnx.helper.make_graph([], "reader", [], [], [tensor]))
        onnx.helper.set_model_props(model, {"alphabet": '["a"]'})
        onnx.save(model, str(path))
        assert inspect_model(path)[0] == kind
        models.append((path.name, kind, 1))
    models.append(("reader.safetensors", "Safetensors", 1))
    assert choices_for(models, "fp32") == ["FP32.onnx"]
    assert choices_for(models, "reader") == ["FP32.onnx", "FP16.onnx", "INT8.onnx"]
    assert choices_for(models, "base") == ["reader.safetensors", "v9", "scratch"]


def test_development_inputs_have_unique_help():
    pytest.importorskip("gradio")
    from web.main import create_demo
    from web.ui.field_help import HELP, help_script

    config = create_demo().config
    components = {c["id"]: c for c in config["components"]}

    def layout_nodes(node):
        yield node
        for child in node.get("children", []):
            yield from layout_nodes(child)

    tabs = next(
        n
        for n in layout_nodes(config["layout"])
        if components.get(n["id"], {}).get("props", {}).get("elem_id") == "studio-development"
    )
    keys = []
    for node in layout_nodes(tabs):
        field = components[node["id"]]
        if field["type"] not in {"textbox", "file", "number", "checkbox", "slider", "dropdown", "radio"}:
            continue
        props = field["props"]
        if props.get("interactive") is False:
            continue
        classes = props.get("elem_classes") or []
        assert "ws-guided" in classes, props["label"]
        keys.extend(c.removeprefix("ws-field-") for c in classes if c.startswith("ws-field-"))
    assert sorted(keys) == sorted(HELP)
    assert "__FIELD_HELP__" not in help_script()


def test_page_separators_preserve_selected_order_and_printed_numbers(tmp_path):
    records = [{"page": 9}, {"page": 3}]
    (tmp_path / "book.txt").write_text("ص 9 (١١)\nالأول\n\nص 3 (٥)\nالثاني\n", encoding="utf8")
    assert _split_text(tmp_path, "ص {page} ({printed_page})", records) == ["الأول", "الثاني"]
    assert [r["printed_page"] for r in records] == ["١١", "٥"]


def test_line_matching_uses_text_and_disambiguates_by_position():
    rows = [
        ("عنوان", (0, 60, 50, 75), "title"),
        ("عنوان", (0, 10, 50, 30), "title"),
        ("نتم", (0, 35, 50, 55), "matn"),
    ]
    lines = _match_lines("عنوان\nمتن\nعنوان\nسطر مختلف", rows, (100, 100))
    assert [line.box[1] for line in lines] == [10, 35, 60, 0]
    assert str(lines[0].role) == "heading"
    assert _map_box((20, 30, 50, 60), (100, 100), (200, 300), 90) == (60, 150, 120, 240)


def test_library_rejects_stale_edits_and_stale_publish(tmp_path):
    from waraqa.book.page import Page

    lines = _match_lines("كلمة", [("كلمة", (1, 2, 60, 32), "body")], (100, 100))
    page = Page("p1", 100, 100, lines, [0], [], [])
    book = BookSession(tmp_path, "عنوان", True, "", [page], tmp_path / "source.png")
    book.publish()
    changes = {"page": "p1", "session": tmp_path.name, "revision": "exports", "edits": {"line-0": "تصحيح"}}
    apply_edits(book, json.dumps(changes))
    assert lines[0].text == "تصحيح" and book.dirty and book.edited_pages == {0}
    book.publish("revision-a")
    assert not book.dirty
    with pytest.raises(ValueError):
        apply_edits(book, json.dumps(changes))
    stale = BookSession(tmp_path, "عنوان", True, "", [page], book.source)
    with pytest.raises(ValueError):
        stale.publish("revision-b")
    assert read_json(tmp_path / "studio.json")["revision"] == "revision-a"


def test_command_preview_matches_execution_and_enforces_output_path(tmp_path):
    (tmp_path / "labels.tsv").write_text("img.png\tنص\n", encoding="utf8")
    args = (str(tmp_path), "", "", "", 0, "scratch", 128, 4, 2, 32, True, 1, 50, 0, 0.001, "model")
    preview = training_command(*args, validate=False)
    assert training_command(*args) == preview
    assert "--amp" in preview and preview[0] == config.PYTHON
    assert preview[preview.index("--out") + 1].endswith(preview[preview.index("--name") + 1] + ".onnx")
    with pytest.raises(ValueError):
        training_command(*args[:-1], "runs/../other.onnx")


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "فارغة"),
        (b"\xef\xbb\xbf \r\n\t", "فارغة"),
        ("你好".encode(), "قابل للترميز"),
        (b"\xff\xfe\x00", "UTF-8"),
    ],
)
def test_invalid_corpus_rejected_before_training(tmp_path, content, message):
    corpus = tmp_path / "training.txt"
    corpus.write_bytes(content)
    with pytest.raises(ValueError, match=message):
        training_command(
            "", str(corpus), str(tmp_path), "", 0.5, "scratch", 384, 6, 6, 64, False, 1, 1, 0, 0.001, "reader"
        )


def test_corpus_accepts_utf8_bom_and_valid_later_line(tmp_path):
    from data.corpus_text import read_corpus

    path = tmp_path / "lines.txt"
    path.write_text("你好\n\n بسم   الله ", encoding="utf-8-sig")
    read_corpus(path, check_only=True)
    assert read_corpus(path) == ["你好", "بسم الله"]


def test_training_dimensions_respect_checkpoint_and_link(monkeypatch):
    from web.core import training

    monkeypatch.setattr(training, "checkpoint_dimensions", lambda _: (384, 6, 6, 64, 2048))
    check = training.validate_dimensions
    check("previous.safetensors", 432, 6, 72, True)
    check("previous.safetensors", 448, 7, 64, True)
    check("previous.safetensors", 384, 6, 56, False)
    check("scratch", 336, 6, 56, True)
    for dims in [
        (336, 6, 56, True),
        (384, 6, 56, True),
        (385, 6, 64, False),
        (384, 6, 65, False),
        (384, 0, 64, False),
        (384, 6, 0, False),
        (384, 6.5, 64, False),
    ]:
        with pytest.raises(ValueError):
            check("previous.safetensors", *dims)


def test_linked_training_command_matches_preview(tmp_path):
    (tmp_path / "labels.tsv").touch()
    args = (str(tmp_path), "", "", "", 0, "scratch", 432, 6, 2, 72, True, 1, 50, 0, 0.001, "model")
    command = training_command(*args, linked=True)
    assert command == training_command(*args, linked=True, validate=False)
    assert "--linked" not in command
    for flag, expected in [("--d", "432"), ("--heads", "6"), ("--line-height", "72")]:
        assert command[command.index(flag) + 1] == expected


def test_only_one_job_can_run_and_stop_releases_the_slot():
    with ProcessManager() as job:
        with pytest.raises(ValueError), ProcessManager():
            pass
        job.stop()
        with pytest.raises(InterruptedError):
            next(job.run([config.PYTHON, "-V"]))
    with ProcessManager() as next_job:
        assert not next_job.stopped


def test_inline_notes_return_to_their_rows_before_the_signature():
    from waraqa.book.page import Line, Page
    from waraqa.book.roles import Role

    lines = [
        Line((29, 534, 231, 614), "الختم", "", Role.POETRY),
        Line((254, 536, 437, 581), "التوقيع", "", Role.POETRY),
        Line((182, 490, 388, 521), "بداية مستقبل جديد", "", Role.FOOTNOTE),
        Line((103, 455, 400, 494), "هذه الدورة", ""),
        Line((175, 425, 371, 461), "كل يوم أحد وأربعاء", ""),
        Line((223, 405, 374, 432), "لمدة 10 أيام", "", Role.FOOTNOTE),
        Line((165, 376, 373, 412), "تبدأ يوم الأحد", ""),
    ]
    page = Page("p1", 480, 640, lines, [6, 4, 3, 1, 0, 5, 2], [(1, 0)], [])
    assert restore_inline_notes(page)
    assert page.order == [6, 5, 4, 3, 2, 1, 0]
    assert page.lines[5].text == "لمدة 10 أيام"
    assert page.pairs == [(1, 0)]
    assert page.parts()["footnotes"] == []
    assert not restore_inline_notes(page)
    positions = [page.text.index(lines[i].text) for i in page.order]
    assert positions == sorted(positions)


def test_real_footnotes_and_columns_keep_their_order():
    from waraqa.book.page import Line, Page
    from waraqa.book.roles import Role

    lines = [
        Line((310, 10, 480, 40), "أ", ""),
        Line((310, 70, 480, 100), "ب", ""),
        Line((20, 10, 200, 40), "ج", ""),
        Line((20, 70, 200, 100), "د", ""),
        Line((310, 40, 480, 70), "(١) تعليق", "", Role.FOOTNOTE),
        Line((215, 40, 290, 70), "هامش", "", Role.MARGINALIA),
        Line((20, 140, 200, 170), "حاشية سفلية", "", Role.FOOTNOTE),
    ]
    page = Page("p1", 500, 180, lines, list(range(7)), [], [])
    assert not restore_inline_notes(page)
    assert page.order == list(range(7))
