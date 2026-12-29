"""Durable dispatch. One executable unit ledger, no out-of-transaction enqueue."""

from alembic import op

revision = "011"
down_revision = "010"


def upgrade():
    op.execute("""
 CREATE TABLE task(
 id text PRIMARY KEY, org text NOT NULL, owner text NOT NULL, document text, model text, legacy text,
 kind text NOT NULL CHECK(kind IN ('read','export','integration','training')),
 version text NOT NULL DEFAULT 'wamith.task/1', journey text NOT NULL UNIQUE,
 operation text NOT NULL, fingerprint text NOT NULL, settings jsonb NOT NULL,
 priority int NOT NULL CHECK(priority BETWEEN 0 AND 2),
 state text NOT NULL CHECK(state IN ('waiting','running','partial','failed','cancelled','complete','held')),
 reason text NOT NULL DEFAULT 'queue', attempt int NOT NULL DEFAULT 1,
 created timestamptz NOT NULL DEFAULT clock_timestamp(), updated timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(org,owner,operation), UNIQUE(org,id), UNIQUE(legacy),
 FOREIGN KEY(org,owner) REFERENCES account(org,id), FOREIGN KEY(org,document) REFERENCES document(org,id),
 FOREIGN KEY(org,model) REFERENCES model_version(org,id), FOREIGN KEY(document,legacy) REFERENCES job(document,id));
 CREATE INDEX task_owner ON task(org,owner,created);
 CREATE TABLE task_attempt(id text PRIMARY KEY,task text NOT NULL REFERENCES task(id),
 ordinal int NOT NULL, previous text REFERENCES task_attempt(id), state text NOT NULL,reason text NOT NULL,
 started timestamptz NOT NULL DEFAULT clock_timestamp(),finished timestamptz, UNIQUE(task,ordinal));
 CREATE TABLE task_unit(
 id text PRIMARY KEY,task text NOT NULL REFERENCES task(id),position int NOT NULL,number int NOT NULL,
 page text REFERENCES page(id),seed jsonb NOT NULL, state text NOT NULL DEFAULT 'pending'
 CHECK(state IN ('pending','leased','complete','failed','cancelled')),
 generation int NOT NULL DEFAULT 0,worker text,lease_until timestamptz,heartbeat timestamptz,
 acquired timestamptz,committed timestamptz,result text REFERENCES artifact(id),digest text,
 attempt text REFERENCES task_attempt(id),error text,
 UNIQUE(task,position),UNIQUE(task,number),CHECK((state='complete')=(result IS NOT NULL AND digest IS NOT NULL)));
 CREATE INDEX work_queue ON task_unit(task,state,position);
 CREATE TABLE task_event(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,task text NOT NULL REFERENCES task(id),
 at timestamptz NOT NULL DEFAULT clock_timestamp(),attempt int NOT NULL,code text NOT NULL,trace text NOT NULL,
 unit text REFERENCES task_unit(id),generation int,worker text);
 CREATE INDEX task_cursor ON task_event(task,id);
 CREATE TRIGGER preserve BEFORE UPDATE OR DELETE ON task_event FOR EACH ROW EXECUTE FUNCTION preserve_record();
 CREATE INDEX trace_lookup ON access_event(trace)
 """)


def downgrade():
    if op.get_bind().exec_driver_sql("SELECT EXISTS(SELECT FROM task)").scalar():
        raise RuntimeError(
            "Retain volume and database. Restore the previous snapshot separately."
        )
    op.execute(
        "DROP TABLE task_event, task_unit, task_attempt, task; DROP INDEX trace_lookup"
    )
