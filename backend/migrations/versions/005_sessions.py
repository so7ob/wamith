"""Single installation, independent institutional subjects, short-lived login flows."""

from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute("""
    CREATE TABLE installation(
      singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
      org text UNIQUE NOT NULL REFERENCES organization(id),
      provider text NOT NULL CHECK(provider IN ('LDAP','Keycloak')),
      generation integer NOT NULL DEFAULT 1);
    CREATE TABLE membership(
      org text NOT NULL, account text PRIMARY KEY, employee text NOT NULL,
      login text NOT NULL, email text NOT NULL, enabled boolean NOT NULL DEFAULT true,
      active boolean NOT NULL, UNIQUE(org,employee),
      FOREIGN KEY(org,account) REFERENCES account(org,id));
    CREATE TABLE access_event(
      id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, at timestamptz NOT NULL DEFAULT clock_timestamp(),
      org text NOT NULL REFERENCES organization(id), actor text, action text NOT NULL,
      reference text NOT NULL, result text NOT NULL, reason text NOT NULL, trace text NOT NULL,
      FOREIGN KEY(org,actor) REFERENCES account(org,id));
    CREATE TRIGGER preserve BEFORE UPDATE OR DELETE ON access_event
        FOR EACH ROW EXECUTE FUNCTION preserve_record();
    CREATE TABLE web_session(
      digest text PRIMARY KEY, org text NOT NULL, account text NOT NULL, generation integer NOT NULL,
      expires timestamptz NOT NULL DEFAULT now()+interval '30 minutes',
      FOREIGN KEY(org,account) REFERENCES account(org,id));
    CREATE TABLE oidc_flow(
      digest text PRIMARY KEY, browser text NOT NULL, nonce text NOT NULL, verifier text NOT NULL,
      generation integer NOT NULL, expires timestamptz NOT NULL DEFAULT now()+interval '3 minutes');
    CREATE TABLE connector_preview(
      id text PRIMARY KEY, actor text NOT NULL REFERENCES account(id), provider text NOT NULL,
      generation integer NOT NULL, digest text NOT NULL, expires timestamptz NOT NULL DEFAULT now()+interval '5 minutes')
    """)


def downgrade():
    if (
        op.get_bind()
        .exec_driver_sql(
            "SELECT EXISTS(SELECT FROM installation) OR EXISTS(SELECT FROM access_event) OR EXISTS(SELECT FROM membership)"
        )
        .scalar()
    ):
        raise RuntimeError("restore the paired pre-upgrade snapshot")
    for t in (
        "connector_preview",
        "oidc_flow",
        "web_session",
        "access_event",
        "membership",
        "installation",
    ):
        op.drop_table(t)
