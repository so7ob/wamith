from alembic import op

revision = "007"
down_revision = "006"


def upgrade():
    op.execute("""
    CREATE TABLE local_delegation(
        org text NOT NULL,account text NOT NULL, scope text NOT NULL CHECK(scope IN ('review','finance','technical')),
        PRIMARY KEY(account,scope), FOREIGN KEY(org,account) REFERENCES account(org,id));
    CREATE TABLE model_grant(
        org text NOT NULL,account text NOT NULL,model text NOT NULL,
        PRIMARY KEY(account,model), FOREIGN KEY(org,account) REFERENCES account(org,id),
        FOREIGN KEY(org,model) REFERENCES model_version(org,id))
    """)


def downgrade():
    if (
        op.get_bind()
        .exec_driver_sql(
            "SELECT EXISTS(SELECT FROM local_delegation) OR EXISTS(SELECT FROM model_grant)"
        )
        .scalar()
    ):
        raise RuntimeError("restore snapshot")
    op.drop_table("model_grant")
    op.drop_table("local_delegation")
