"""Independently assign local scopes. No grants inferred from the finance scope."""

from alembic import op

revision = "008"
down_revision = "007"


def upgrade():
    op.execute("""
        ALTER TABLE local_delegation DROP CONSTRAINT local_delegation_scope_check,
        ADD CONSTRAINT local_delegation_scope_check CHECK
        (scope IN ('review','finance','technical','prepare','approve','record'))
    """)


def downgrade():
    if (
        op.get_bind()
        .exec_driver_sql(
            "SELECT EXISTS(SELECT FROM local_delegation WHERE scope IN ('prepare','approve','record'))"
        )
        .scalar()
    ):
        raise RuntimeError("Restore a consistent snapshot with its grants")
    op.execute("""
        ALTER TABLE local_delegation DROP CONSTRAINT local_delegation_scope_check,
        ADD CONSTRAINT local_delegation_scope_check CHECK
        (scope IN ('review','finance','technical'))
    """)
