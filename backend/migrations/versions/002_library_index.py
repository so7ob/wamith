from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.create_index("ix_library", "document", ["org", "owner", "deleted"])


def downgrade():
    op.drop_index("ix_library", table_name="document")
