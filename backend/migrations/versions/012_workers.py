"""A worker can pull only authorized queues through the application."""

from alembic import op

revision = "012"
down_revision = "011"


def upgrade():
    op.execute("""CREATE TABLE processor(
 name text PRIMARY KEY,org text NOT NULL REFERENCES organization(id),queues text[] NOT NULL,
 seen timestamptz NOT NULL DEFAULT clock_timestamp(),current_unit text REFERENCES task_unit(id))""")


def downgrade():
    if op.get_bind().exec_driver_sql("SELECT EXISTS(SELECT FROM processor)").scalar():
        raise RuntimeError("Restore the previous installation separately")
    op.drop_table("processor")
