"""Atomic byte reservations, per-role policy revisions and account notifications."""

from alembic import op

revision = "013"
down_revision = "012"


def upgrade():
    op.execute("""
 ALTER TABLE task ADD COLUMN reserved bigint NOT NULL DEFAULT 0 CHECK(reserved>=0);
 UPDATE task t SET reserved=65536*(SELECT count(*) FROM task_unit u WHERE u.task=t.id AND state<>'complete') WHERE state IN ('waiting','running');
 ALTER TABLE membership ADD COLUMN limit_bytes bigint CHECK(limit_bytes>=0),ADD COLUMN warned boolean NOT NULL DEFAULT false, ADD COLUMN notify jsonb;
 CREATE TABLE queue_policy(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,org text NOT NULL, actor text NOT NULL, at timestamptz NOT NULL DEFAULT clock_timestamp(),previous jsonb NOT NULL,settings jsonb NOT NULL,FOREIGN KEY(org,actor) REFERENCES account(org,id));
 CREATE TRIGGER preserve BEFORE UPDATE OR DELETE ON queue_policy FOR EACH ROW EXECUTE FUNCTION preserve_record();
 CREATE TABLE task_notice(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,org text NOT NULL,owner text NOT NULL,task text,attempt int,kind text NOT NULL,
 at timestamptz NOT NULL DEFAULT clock_timestamp(),seen boolean NOT NULL DEFAULT false,
 UNIQUE(task,attempt,kind), FOREIGN KEY(org,owner) REFERENCES account(org,id),FOREIGN KEY(org,task) REFERENCES task(org,id));
 CREATE INDEX task_inbox ON task_notice(owner,id);
 CREATE INDEX task_dispatch ON task_event(task,at) WHERE code='leased';
 """)


def downgrade():
    if (
        op.get_bind()
        .exec_driver_sql("""SELECT EXISTS(SELECT FROM queue_policy) OR EXISTS(SELECT FROM task_notice) OR
 EXISTS(SELECT FROM membership WHERE limit_bytes IS NOT NULL OR notify IS NOT NULL) OR EXISTS(SELECT FROM task WHERE reserved>0)""")
        .scalar()
    ):
        raise RuntimeError(
            "Keep policy history and reservations. Use side-by-side restoration."
        )
    op.execute(
        "DROP TABLE queue_policy,task_notice; DROP INDEX task_dispatch; ALTER TABLE task DROP COLUMN reserved; ALTER TABLE membership DROP COLUMN limit_bytes,DROP COLUMN warned,DROP COLUMN notify"
    )
