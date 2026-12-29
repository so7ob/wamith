from alembic import op

revision = "006"
down_revision = "005"


def upgrade():
    op.execute("""
    CREATE TABLE org_branch(
        id text PRIMARY KEY,org text NOT NULL REFERENCES organization(id),
        name text NOT NULL CHECK(length(trim(name))>0),code text NOT NULL,
        UNIQUE(org,id), UNIQUE(org,code));
    CREATE UNIQUE INDEX branch_name ON org_branch(org,lower(trim(name)));
    ALTER TABLE membership ADD COLUMN branch text,
        ADD FOREIGN KEY(org,branch) REFERENCES org_branch(org,id);
    CREATE TABLE identity_review(
        id text PRIMARY KEY,org text NOT NULL,account text NOT NULL,actor text NOT NULL,
        provider text NOT NULL,issuer text NOT NULL,previous text NOT NULL,replacement text NOT NULL,
        approval text NOT NULL,trace text NOT NULL,at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY(org,account) REFERENCES account(org,id),
        FOREIGN KEY(org,actor) REFERENCES account(org,id));
    CREATE TRIGGER preserve BEFORE DELETE OR UPDATE ON identity_review
       FOR EACH ROW EXECUTE FUNCTION preserve_record()
    """)


def downgrade():
    if (
        op.get_bind()
        .exec_driver_sql(
            "SELECT EXISTS(SELECT FROM org_branch) OR EXISTS(SELECT FROM identity_review)"
        )
        .scalar()
    ):
        raise RuntimeError("restore snapshot")
    op.drop_table("identity_review")
    op.drop_column("membership", "branch")
    op.drop_table("org_branch")
