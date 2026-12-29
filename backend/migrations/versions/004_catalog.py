from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute("""CREATE TABLE weight_binding (
        org text NOT NULL,
        model text PRIMARY KEY,
        artifact text NOT NULL,
        usage text NOT NULL CHECK (usage IN ('reader','layout','training','test')),
        format text NOT NULL, resource text NOT NULL, experiment text, checkpoint text,
        source_key text NOT NULL, location_digest text NOT NULL,
        UNIQUE(org,source_key), UNIQUE(org,model,usage),
        FOREIGN KEY(org,model) REFERENCES model_version(org,id) ON DELETE RESTRICT,
        FOREIGN KEY(org,artifact) REFERENCES artifact(org,id) ON DELETE RESTRICT
    )""")
    op.execute(
        "CREATE TRIGGER preserve BEFORE UPDATE OR DELETE ON weight_binding FOR EACH ROW EXECUTE FUNCTION preserve_record()"
    )
    op.execute("""CREATE TABLE model_default (
        org text NOT NULL, usage text NOT NULL, model text NOT NULL,
        PRIMARY KEY(org,usage),
        FOREIGN KEY(org,model,usage) REFERENCES weight_binding(org,model,usage)
    )""")


def downgrade():
    if (
        op.get_bind()
        .exec_driver_sql("SELECT EXISTS(SELECT FROM weight_binding)")
        .scalar()
    ):
        raise RuntimeError("catalog references require preservation")
    op.drop_table("model_default")
    op.drop_table("weight_binding")
