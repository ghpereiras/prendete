"""scripts/seed_data.py wipes every user, event and attendee, so it must only ever run against a local database.

None of these tests runs the seeding itself: against the test database that would delete its rows, and the point
is precisely that the script stops before it touches anything.
"""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("seed_data", ROOT / "scripts" / "seed_data.py")
seed = importlib.util.module_from_spec(_spec)
sys.modules["seed_data"] = seed
_spec.loader.exec_module(seed)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://prendete:prendete@localhost:5432/prendete",
        "postgresql://u:p@127.0.0.1/db",
        "postgresql+psycopg://u:p@[::1]:5432/db",
    ],
)
def test_a_database_on_this_machine_is_local(url):
    assert seed.is_local_database(url)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u:p@ep-cool-darkness-123456.us-east-2.aws.neon.tech/neondb?sslmode=require",
        "postgresql://u:p@db.internal:5432/prendete",
        # Looking like localhost is not being localhost.
        "postgresql://u:p@localhost.example.com/db",
        "postgresql://u:p@evil.example.com/localhost",
        "postgresql://localhost@evil.example.com/db",
        # No host (a unix socket), nothing at all, or something that cannot be read: refuse.
        "postgresql:///prendete",
        "",
        "postgresql://u:p@[::1/db",
    ],
)
def test_anything_else_is_refused(url):
    assert not seed.is_local_database(url)


def test_main_stops_before_touching_a_remote_database(monkeypatch):
    def must_not_run(*args, **kwargs):
        raise AssertionError("the script touched the database")

    monkeypatch.setattr(seed, "settings", SimpleNamespace(database_url="postgresql://u:p@db.example.com/prendete"))
    monkeypatch.setattr(seed, "SessionLocal", must_not_run)
    monkeypatch.setattr(seed, "wipe", must_not_run)

    with pytest.raises(SystemExit) as stop:
        seed.main()

    assert "Refusing to seed" in str(stop.value)
