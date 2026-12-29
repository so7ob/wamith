"""Display settings are private to the member. Old revisions have no inferred time."""
from alembic import op

revision = "010"
down_revision = "009"


def upgrade():
    op.execute("ALTER TABLE revision ADD COLUMN saved_at timestamptz")
    op.execute("ALTER TABLE revision ALTER COLUMN saved_at SET DEFAULT clock_timestamp()")
    op.execute("ALTER TABLE membership ADD COLUMN display jsonb")


def downgrade():
    if op.get_bind().exec_driver_sql(
        "SELECT EXISTS(SELECT FROM membership WHERE display IS NOT NULL) OR EXISTS(SELECT FROM revision WHERE saved_at IS NOT NULL)"
    ).scalar():
        raise RuntimeError("Restore the pre-upgrade snapshot separately. Retain new preferences and times.")
    op.drop_column("membership", "display")
    op.drop_column("revision", "saved_at")
