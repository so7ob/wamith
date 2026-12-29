# Wamith data laboratory

Use a Linux test machine with PostgreSQL 16 binaries on PATH and Python 3.12. From this directory, as a regular user, choose a new short path on a private disk. Never point this at an existing service. The initialization command refuses an existing directory.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export WAMITH_LAB="$(mktemp -d)/instance"
bash lab.sh init
.venv/bin/python -m wamith_data.database
.venv/bin/python -m pytest -v tests
```

Retain WAMITH_LAB to reopen the same sample. Run bash lab.sh stop and bash lab.sh start to pause and resume. Access is limited to the local Unix user through a private socket. No network listener. The database check validates the local cluster and current database before writes. Downgrade the library index with python -m wamith_data.database --down 001 and repeat the upgrade to restore it. The base downgrade refuses a populated organization. Take a pg_dump backup before changes.

An organization owns administrative records. The account identifier, never an email or display name, owns documents. Directory subjects are unique within an issuer and organization. An administrator needs a logged reason to read another user's document and cannot edit it. Unknown owners stay out of personal listings. Trusted callers supply the actor and commit the audit transaction before releasing content. Authentication remains separate. Foreign keys restrict deletion. Documents use reversible trash. Preserve originals, readings, correction anchors and version history. No payments are generated.

## Storage

Choose an absent sibling of the cluster, on a private writable volume. Run the following once with the lab running.

```sh
export WAMITH_STORAGE="$(dirname "$WAMITH_LAB")/objects"
.venv/bin/python -m wamith_data.storage
```

Move the entire directory including its hidden marker when relocating, with writers stopped. Update WAMITH_STORAGE. Originals, page images, thumbnails, results, revisions, exports, models, datasets, logs, backups and quarantine have separate buckets. Titles never determine paths. Identical uploads reuse only the same owner's original. Transactions serialize on a scoped digest and publish complete files before inserting references. A failed database commit may leave an unreferenced complete file that a retry can verify and reuse.

## Legacy simulation and reconciliation

Provide a **private copy** with SQLite snapshots under dbs/ and book directories under books/. Preserve the source hierarchy to distinguish development, backup and fixture material. Use immutable SQLite backups with no pending WAL. Do not use live files.

```sh
python -m wamith_data.legacy "$COPY"
python -m wamith_data.legacy "$COPY" --json
```

Read-only discovery returns a plan fingerprint. Only after reviewing it, explicitly run python -m wamith_data.transfer "$COPY" --apply "$PLAN_SHA" --organization "$LAB_ORG" against the provisioned lab. Repeating that command resumes committed items. Source changes require review. Untrusted records, including tests, are preserved only in private quarantine. Books without verified identities are administrative records. Missing originals remain exceptions. An unmeasured confidence is null. Selected revisions stay separate from the immutable first reading. No identity, score or payment is inferred.

## Model catalog

Inventory an isolated copy before registration. The trusted administrative importer retains physical content by digest and keeps each source occurrence, logical version, format, resource, experiment, checkpoint and usage separately. Keep the path mapping private and supply its digest. Application jobs use an immutable model version ID. A default change does not rewrite previous jobs. Training and test bindings cannot serve as reader defaults. No registration publishes a model or runs training.

## Try a local book

Use a new empty lab with the schema and storage already initialized. Run these commands from backend with its virtual environment active. The sample callback produces synthetic text and does not start an OCR worker.

```sh
python -m wamith_data.demo init
python -m wamith_data.demo list
python -m wamith_data.demo list --actor demo-1
python -m wamith_data.demo show
python -m wamith_data.demo resume
python -m wamith_data.demo resume
python -m wamith_data.demo show
python -m wamith_data.reconcile
```

The first resume processes pages 2 and 3. The second has no work. The manual correction is independent of the processing result. Reconcile verifies references and stored hashes and prints a digest per table. Keep the output private. For recovery, stop writers, save a matching database dump, storage tree and private lab identity, then verify them on a separate local cluster before resuming.
