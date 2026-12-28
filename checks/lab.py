"""Feed synthetic local shards through the actual corpus builder, without downloading."""

from pathlib import Path
from unittest.mock import patch
import sys
import json

import pyarrow as pa
import pyarrow.parquet as pq
from data.build_corpus import build_corpus
from data.corpus_text import read_corpus
from data.synth_lines import generate_dataset
from waraqa.alphabet import base_text

out = Path("/results")
corpus = out / "corpus.txt"
rows = [
    "حين أشرقت الشمس سار القارئ إلى مكتبة المدينة الصغيرة.",
    "تحتفظ وميض بالنص العربي وتعرض أرقام الصفحات في السجل.",
] * 12
shard = out / "synthetic.parquet"


def write(lines):
    pq.write_table(
        pa.table(
            {
                key: pa.array(lines, type=pa.string())
                for key in ("text", "diacratized", "ChapterText")
            }
        ),
        shard,
    )


with patch("data.build_corpus.hf_hub_download", return_value=str(shard)):
    write(rows)
    build_corpus(corpus, max_lines=12)
    lines = read_corpus(corpus)
    assert lines and "torch" not in sys.modules
    before = corpus.read_bytes()
    write([])
    try:
        build_corpus(corpus, max_lines=0)
    except ValueError as error:
        assert "المدونة" in str(error)
    else:
        raise AssertionError("empty batch overwrote the corpus")
    assert corpus.read_bytes() == before
from data.align_books import align_line_to_digital_corpus

query = "سار القارئ إلى مكتبة المدينة"
match, err = align_line_to_digital_corpus(
    query, rows[0].split(), base_text(rows[0]).split()
)
assert match == query and err == 0
dataset = out / "dataset"
generate_dataset(
    dataset,
    5,
    fonts_dir=out / "state/data/fonts",
    corpus_path=corpus,
    seed=17,
    degrade=False,
)
from PIL import Image

files = list(dataset.glob("images/*.png"))
assert len(files) == 5
for p in files:
    with Image.open(p) as img:
        assert img.convert("L").getextrema()[0] < img.convert("L").getextrema()[1]
(out / "checks.json").write_text(
    json.dumps(
        dict(
            lines=len(lines),
            protected=True,
            torch_free_check=True,
            alignment_error=err,
            samples=len(files),
        ),
        indent=2,
    )
)
