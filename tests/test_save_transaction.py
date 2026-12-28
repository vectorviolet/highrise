"""A desktop write that fails partway leaves what was saved before it (issue #142). A SQLite
trigger refuses one statement in the middle of the write, on a real database."""

import logging
import sqlite3
from unittest.mock import Mock

import pytest

from app.saves import BuildingRecord, SaveData, Volumes
from app.sqlite_saves import SqliteSaves
from pygamine import Database
from pygamine.assets.database import DatabaseError

VOLUMES = Volumes(0.5, 0.5)
OLD = SaveData(
    1,
    3,
    900,
    (
        BuildingRecord(2, 1, 1, "left", False, 0.25),
        BuildingRecord(1, 2, 2, "right", True, 0.0),
    ),
    frozenset({0}),
    True,
    VOLUMES,
)
# The trigger refuses its second building, with the first one already inserted.
NEW = SaveData(
    2,
    4,
    50,
    (
        BuildingRecord(3, 3, 3, "left", False, 0.0),
        BuildingRecord(9, 4, 4, "right", False, 0.0),
    ),
    frozenset({1}),
    False,
    VOLUMES,
)


@pytest.fixture
def saves() -> SqliteSaves:
    store = SqliteSaves(Database("database"), 500, VOLUMES)
    store.load()
    store.load_settings()
    assert store.save(OLD)
    return store


def refuse(store: SqliteSaves, event: str) -> None:
    """Makes the database fail the statements `event` describes."""
    store.database.execute_safely(
        f"CREATE TRIGGER refuse BEFORE {event} BEGIN SELECT RAISE(ABORT, 'full'); END"
    )


def tables(store: SqliteSaves) -> dict[str, list]:
    found = {}
    for table in ("game", "buildings", "tasks", "settings"):
        rows = store.database.execute_safely(f"SELECT * FROM {table}", True)
        assert rows is not None
        found[table] = rows
    return found


@pytest.mark.parametrize(
    ("event", "write"),
    [
        ("INSERT ON buildings WHEN NEW.level = 9", lambda s: s.save(NEW)),
        ("UPDATE ON tasks", lambda s: s.reset()),
        ("UPDATE ON settings", lambda s: s.save_audio_settings(0.1, 0.2, 0.3)),
    ],
    ids=["save", "reset", "audio settings"],
)
def test_a_write_that_fails_partway_changes_nothing(saves, caplog, event, write):
    before = tables(saves)
    refuse(saves, event)

    with caplog.at_level(logging.ERROR), pytest.raises(DatabaseError, match="full"):
        write(saves)

    assert tables(saves) == before
    assert saves.load() == OLD
    assert "nothing was written" in caplog.text


def test_a_failed_commit_changes_nothing(saves, monkeypatch, caplog):
    before = tables(saves)
    error = sqlite3.OperationalError("disk I/O error")
    monkeypatch.setattr(saves.database, "commit", Mock(side_effect=error))

    with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
        saves.save(NEW)
    monkeypatch.undo()

    assert tables(saves) == before
    assert "nothing was written" in caplog.text
