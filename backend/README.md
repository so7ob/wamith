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

## Connected lab

Use isolated PostgreSQL as above on Linux. This mode needs Python 3.12, OpenSSL,
OpenLDAP 2.6 with mdb for LDAP, Java 21 and a fresh Keycloak 26.8.4 distribution for OIDC. Install only the selected provider for single-provider labs.
Keep the directory, realm, DB, storage, connector files and generated keys
outside the checkout. Set WAMITH_PRIVATE to a new absolute private directory,
LDAP_ROOT to the installation prefix (normally /), and KC_HOME to the disposable
Keycloak tree. From backend, with requirements.txt installed, run
`python -m wamith_access.fixture` once. Protect the generated local-credentials.json
as a secret. Only synthetic users belong here. Do not enable URL logging.

For a single provider use `python -m wamith_access.fixture --only LDAP` or
`python -m wamith_access.fixture --only Keycloak` instead. The offline operator
selects the initial provider using the protected connector setting initial.
The trusted roster maps an employee number to an LDAP employeeNumber or an
explicit Keycloak subject. Never infer a link from display names or email.
No inactive connector is required. The fixture generator is only for tests.

From WAMITH_PRIVATE start only the configured servers in separate terminals with a private umask.

```sh
"$LDAP_ROOT/usr/sbin/slapd" -f "$PWD/slapd.conf" -h ldaps://127.0.0.1:8636 -d 0
"$KC_HOME/bin/kc.sh" start --db=dev-file --http-enabled=false --http-host=127.0.0.1 --https-port=8544 --hostname=https://localhost:8544 --https-certificate-file="$PWD/realm.crt" --https-certificate-key-file="$PWD/realm.key" --import-realm --log-level=warn
```

Confirm the roster and specifically nominate the operator employee number with
`python -m wamith_access.core --nominate "$EMPLOYEE"` from backend. This verifies only the initial provider (LDAP by default).
Append `--nominee-only` to enroll just that employee. Append `--pair` only
for a deliberate initial import verified against both live providers.
Subsequent enrollment uses the active provider. An administrator can verify
and approve a second binding for another employee before switching. The
activating administrator must also have a verified target identity. Use a
second authorized administrator for a missing link, never self-approve.
Build with
`npm ci && npm run connected` in frontend. Set WAMITH_UI to the absolute
dist/connected directory. Run `python -m wamith_access.serve`. Trust only the
generated lab ca.crt in a disposable browser profile. Open https://127.0.0.1:8543/.
Stop with Ctrl+C. The local listener exposes no preview or studio routes.
The connector screen selects server-configured destinations. Recheck status
before activating and synchronize after directory changes. Provider switches
invalidate all local sessions. Logout terminates the application session,
and the next OIDC flow explicitly requests fresh authentication.

### Local authority and recovery

Only the offline lab operator may initialize the installation. Validate the
institutional roster and both independent subjects before nomination. The
database installation lock and singleton prevent repeated bootstrap. No
first-visitor privilege is granted. Keep a second verified administrator for
recovery. That administrator can revoke sessions, correct affiliation, reactivate
a member or approve a verified subject replacement using a decision reference.
If all administrators are locked out, freeze writes, preserve the incident
snapshot and restore the last verified matching database, connector and object
snapshot in isolation. Recheck subjects, revoke pre-incident sessions, reconcile
later work and review the event trail before resuming. Never clear installation
to repeat enrollment. Directory groups convey no local permissions.

Local delegations enable only the corresponding scope check. Future approval,
finance and technical operations require their own checks. A model grant takes
effect for a premium user. Reader access stays limited to the default model.
Every policy change invalidates existing sessions of the affected account.

### Library, isolation and events

On a newly initialized synthetic installation run
`python -m wamith_access.samples` once to create example books, page results
and model descriptors. No model file is needed to browse these stored results.
Use the versioned contract at /openapi.json. The personal library is always
owner-scoped. An administrator uses a separate inspection view and a purpose
code to read organization materials. Inspection never grants edit, trash,
restore or ownership assignment. Direct links use /#book/ followed by the
document ID. The service checks every document and nested object again.
Local logout clears the application cookie and revokes its server row. Use
the provider's switch-account control if a previous identity is suggested.

Review events record the actor, organization, purpose, target, outcome, time
and request trace. Rejections use opaque references. The response boundary
commits the audit transaction before delivering content. PostgreSQL triggers
protect against ordinary changes and deletes. Host and database administrator
trust remain deployment concerns. Approval and publication events for future
workflows must be emitted by their respective services. No synthetic approval
or publication of a document occurs in the connected application.

The R03 reconciliation command checks the exact table set for the installed
migration and compares R03 business rows and object references. Audit,
directory and session tables need separate evaluation. Snapshot restoration
must use the matching database and storage identity. Rehearse rollback on a
copy of R03 before enrollment. Do not drop populated identity or audit tables.

### Application and processing hosts

Install the locked backend dependencies on the isolated application host, set its private lab, storage, UI and authentication directories as above, apply migrations with `python -m wamith_data.database` and launch `python -m wamith_access.serve`. Keep its HTTPS boundary on loopback. The application owns the database and content store.

For each processing slot provision an independent random service credential through a private channel. In the application private directory, workers.json maps each slot name to an object with the lowercase SHA-256 digest of the trimmed credential in `digest` and a `queues` array drawn from read, export, integration and training. Set mode 0600. Do not reuse browser credentials. Revoke by removing the entry.

On the processing host, copy only the wamith_worker package, install the Wamith engine in a separate environment and mount the verified OCR resources read-only through WAMITH_MODELS. Provide a private absolute slot directory (0700) containing the application ca.crt and a 0600 file named SLOT.auth for the provisioned name. Use a host-key-verified, loopback-only application tunnel such as `ssh -NT -o ExitOnForwardFailure=yes -o StrictHostKeyChecking=yes -L 127.0.0.1:8543:127.0.0.1:8543 APPLICATION` with a restricted forwarding identity. Keep TLS hostname verification enabled. No database, directory provider or filesystem share is needed on this host.

Run `python -m wamith_worker --name SLOT --home SLOT_DIRECTORY` from the parent of the package. Each slot is single-flight. Set a bounded compute timeout with --timeout in seconds. Use a separate slot for training. The training adapter exercises checkpointed linear calibration on synthetic examples. It does not train OCR weights. Integration generates a local versioned result without contacting an external consumer. Stop the worker process group before stopping the tunnel. Keep prior database and object snapshots together for rollback.

### Text provenance

For export and local integration, omit `text_source` for the existing behavior
(latest saved revision per page at submission, falling back to the stored
first reading if no revision exists). Explicit `original` uses only that
first reading. Use `revision` with `revisions` mapping every requested page
number to its saved ID, or `ocr` with the originating read job in
`source_task`. List choices via `GET /api/v1/tasks/text-sources/{document}`.
A partial result requires a scope containing only committed pages. The
server checks ownership, version, page, attempt and digest. A later edit
does not move the pinned selection. TXT preserves text as UTF-8 without a
BOM and joins pages in requested order with LF, form feed, LF. Local
integration preserves the ordered pages and the integration journey.

### One-host review supervisor (Linux)

Use a private, operator-owned directory outside the checkout. Set
`WAMITH_RUN` to its absolute path. Provision a disposable socket-only
PostgreSQL lab, synthetic directory, local certificates and connected UI
first. Set up separate Python environments for the application and the
worker with its licensed local reader resources. Keep the model tree
read-only to workers. Use private per-slot homes with a scoped `NAME.auth`
file (mode 0600) and a trusted `ca.crt`. Keep only token hashes and
authorized queues in the existing server registry.

Create a private `lab.json` in that directory. Its keys are `version`
(source commit), `ca` (trusted CA path), `app`, `processing`, and `slots`.
Both services need `python`, `home` and `env`. Use absolute paths.
The application environment contains PYTHONPATH (backend), WAMITH_UI,
WAMITH_PRIVATE, WAMITH_STORAGE and WAMITH_LAB. The processing environment
contains only PYTHONPATH (worker package parent) and WAMITH_MODELS.
Optional settings include WAMITH_PORT, WAMITH_LDAP_PORT, WAMITH_WORK_HOST,
WAMITH_WORK_PORT, WAMITH_WORK_CA and WAMITH_AUTHORITY (host and port).
Default HTTPS uses 127.0.0.1 on port 8543. The supervisor binds only to
loopback. A separately deployed service must configure the destination,
certificate name, internal listener and trusted origin together.

Each key in `slots` is a registered worker name with `queues` and `home`.
Optional `cores`, `memory_mib`, `nice` and `uid` constrain each slot. A
privileged operator can launch slots with separate nonzero numeric UIDs
and no supplementary groups. Keep homes, runtimes and trust roots out of
untrusted write paths. Use a separate capped slot for training.

Run `bash scripts/wamith-lab.sh init` to validate the provisioned runtimes,
then use `start`, `status`, `ready`, `logs`, `restart` or `stop` with
`app`, `processing` or `all`. Use `pause NAME` and `resume NAME` for a slot.
Readiness checks database-backed HTTPS and recent authorized exchanges.
The supervisor records service identity and process start ticks, and
refuses foreign process groups. This volatile single-process telemetry
reports cumulative CPU seconds and sampled RSS (shared pages can overlap).
A missing sample is unknown. Freshness expires after 15 seconds. Never
install this review profile as a public service.
