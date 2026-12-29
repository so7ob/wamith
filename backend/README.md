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
