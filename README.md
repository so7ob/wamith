# Wamith | وميض

الذكاء البصري للحرف العربي.

Wamith provides a local Arabic OCR engine, document readers and compatibility entry points for Waraqa Studio. The page reader does not require a web server or training framework. This is a development branch.

## Install the reader

Use Linux x86-64 and Python 3.12. Build and install a non-editable wheel. Use a new environment for each installation.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements/build.lock -r requirements/engine.lock
.venv/bin/python -m pip install --no-build-isolation --no-deps .
.venv/bin/python -m wamith_engine --help
```

The source distribution excludes model weights, corpora, private test data, credentials and fonts. Supply an authorized local model store. Set WAMITH_MODELS to the directory containing `waraqa/models/v1.onnx` and `waraqa/book/`. Verify the filenames and SHA-256 digests against [the pinned baseline](src/wamith_engine/baseline.json). The reader rejects missing or mismatched weights. Documents with usable text layers can be read without OCR weights.

```bash
export WAMITH_MODELS="$HOME/.local/share/wamith/models"
.venv/bin/python -m wamith_engine recognize-page --input arabic.png --model baseline --out run-001
```

The output directory must be new. The UTF-8 text matches the text field in [the page contract](src/wamith_engine/page.schema.json). For visual inputs, frame.png provides the pixel coordinate system and regions.png shows the overlay. The origin is the top left of the corrected frame. Line confidence is nullable. The adapter does not infer word confidence.

## Studio and lab

Use requirements/studio.lock instead of engine.lock for the local Gradio and API services. Use a private WAMITH_HOME distinct from the checkout. Bind only to loopback. Run `python -m wamith_engine.service start ui` or replace ui with api or classic. Use stop with the same name and home. The classic and modular interfaces use the same default supervisor port. The original waraqa command, Python API, web.main, web.waraqa_studio, line and export workers remain available.

For training and private checks use requirements/lab.lock in a separate environment with approved offline wheels. Use requirements/tables.lock separately for the table evaluator. Prepare a local copy with `python scripts/with_kit.py "$KIT" "$NEW_COPY"`. The authorized private kit contains a manifest.json mapping relative paths to SHA-256 digests, the benchmark exclusion index under data, evaluation dependencies and fixtures. Never disable benchmark exclusions to work around a missing kit. Supply WAMITH_WHEELS and WAMITH_RESOURCES outside the checkout, then run `bash scripts/verify.sh "$NEW_REPORT"` from that copy. The optional demo script requires a local WAMITH_EXAMPLES directory with an authorized arabic.png and reference page.json and page.txt.

Public checks use `bash scripts/public.sh` with synthetic material. Full OCR, training data, browser and table validation use an isolated private environment. See [CONTRIBUTING.md](CONTRIBUTING.md) and [component attribution](ATTRIBUTION.md).

### Local interface preview

See [frontend](frontend/README.md) for the separate Arabic interface and reviewer tools. Both previews use synthetic data. The Python reader, Studio and local service keep their existing entry points.
