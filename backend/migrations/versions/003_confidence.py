from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    # An absent confidence measurement is different from zero.
    op.alter_column("first_reading", "confidence", nullable=True)


def downgrade():
    if (
        op.get_bind()
        .exec_driver_sql(
            "SELECT EXISTS(SELECT FROM first_reading WHERE confidence IS NULL)"
        )
        .scalar()
    ):
        raise RuntimeError("unmeasured confidence must remain nullable")
    op.alter_column("first_reading", "confidence", nullable=False)
