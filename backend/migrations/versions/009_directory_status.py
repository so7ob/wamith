"""Organizational directory status is independent from account permissions."""

from alembic import op

revision = "009"
down_revision = "008"


def upgrade():
    op.execute(
        "ALTER TABLE installation ADD COLUMN directory_active boolean NOT NULL DEFAULT true"
    )
    op.execute("ALTER TABLE org_branch ADD COLUMN active boolean NOT NULL DEFAULT true")


def downgrade():
    if (
        op.get_bind()
        .exec_driver_sql(
            "SELECT EXISTS(SELECT FROM installation WHERE NOT directory_active) OR EXISTS(SELECT FROM org_branch WHERE NOT active)"
        )
        .scalar()
    ):
        raise RuntimeError("Restore snapshot to preserve directory state")
    op.drop_column("org_branch", "active")
    op.drop_column("installation", "directory_active")
