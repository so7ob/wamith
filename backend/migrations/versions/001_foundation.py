from alembic import op

from wamith_data.schema import metadata

revision = "001"
down_revision = None


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)
    op.execute("""CREATE FUNCTION preserve_record() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'immutable record'; END; $$""")
    for name in [
        "first_reading",
        "revision",
        "correction",
        "audit",
        "artifact",
        "import_source",
        "model_version",
    ]:
        op.execute(
            f"CREATE TRIGGER preserve BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION preserve_record()"
        )
    op.execute("""CREATE FUNCTION protect_document() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP='DELETE' OR (TG_OP='UPDATE' AND (OLD.original<>NEW.original OR OLD.owner IS DISTINCT FROM NEW.owner))
         OR NOT EXISTS(SELECT 1 FROM artifact a WHERE a.id=NEW.original AND a.org=NEW.org AND a.owner IS NOT DISTINCT FROM NEW.owner)
      THEN RAISE EXCEPTION 'document ownership or original mismatch'; END IF;
      RETURN NEW;
    END; $$""")
    op.execute(
        "CREATE TRIGGER protect BEFORE INSERT OR UPDATE OR DELETE ON document FOR EACH ROW EXECUTE FUNCTION protect_document()"
    )


def downgrade():
    if (
        op.get_bind()
        .exec_driver_sql("SELECT EXISTS (SELECT FROM organization)")
        .scalar()
    ):
        raise RuntimeError("refusing destructive downgrade of a populated library")
    metadata.drop_all(op.get_bind())
    op.execute("DROP FUNCTION preserve_record()")
    op.execute("DROP FUNCTION protect_document()")
