"""Provisioning is external. Never accept a production URL."""

import os
import uuid
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL


def lab():
    root = Path(os.environ["WAMITH_LAB"])
    if not root.is_absolute() or root.is_symlink() or root.stat().st_mode & 0o077:
        raise ValueError("private lab required")
    uuid.UUID((root / ".wamith-lab").read_text().strip())
    for folder in ["cluster", "socket"]:
        if (root / folder).resolve().parent != root.resolve() or (
            root / folder
        ).is_symlink():
            raise ValueError("invalid lab path")
    return root.resolve()


def engine():
    root = lab()
    url = URL.create(
        "postgresql+psycopg",
        username="wamith",
        database="wamith_lab",
        query={"host": str(root / "socket"), "port": "5432"},
    )
    db = sa.create_engine(url, poolclass=sa.pool.NullPool)

    @sa.event.listens_for(db, "connect")
    def verify(raw, _):
        with raw.cursor() as cur:
            cur.execute(
                "SELECT current_database(),current_user,current_setting('data_directory'),current_setting('listen_addresses'),inet_server_addr()"
            )
            if cur.fetchone() != (
                "wamith_lab",
                "wamith",
                str(root / "cluster"),
                "",
                None,
            ):
                raise RuntimeError("not a disposable Wamith cluster")
        raw.rollback()

    return db


def migrate(target="head", down=False):
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
    )
    with engine().begin() as db:
        config.attributes["connection"] = db
        (command.downgrade if down else command.upgrade)(config, target)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--down", choices=["base", "001"])
    args = parser.parse_args()
    migrate(args.down or "head", bool(args.down))
