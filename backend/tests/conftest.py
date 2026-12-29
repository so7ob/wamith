import pytest

from wamith_data import schema as t
from wamith_data.database import engine, migrate
from wamith_data.library import put


@pytest.fixture(scope="session")
def db():
    migrate()
    return engine()


@pytest.fixture
def c(db):
    with db.connect() as conn:
        tx = conn.begin()
        yield conn
        tx.rollback()


@pytest.fixture
def users(c):
    org = put(c, t.organization, name="Sample")
    return (
        org,
        *(
            put(c, t.account, org=org, label="Same", role=r)
            for r in ("reader", "premium", "admin")
        ),
    )
