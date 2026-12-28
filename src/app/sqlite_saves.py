"""The desktop save: a SQLite database (pygamine's `Database`), tables `game`, `buildings`,
`tasks` and `settings`. The browser never imports SQLite (see `browser_saves.py`)."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from app.saves import (
    DEFAULT_MASTER_VOLUME,
    NEW_GAME_AGE,
    NEW_GAME_SIZE,
    BuildingRecord,
    GameSettings,
    SaveData,
    Volumes,
    is_on_board,
)
from pygamine.util.localization import DEFAULT_LANGUAGE
from ui.ui_scale import DEFAULT_UI_SCALE, UI_SCALES

if TYPE_CHECKING:
    from pygamine import Database

logger = logging.getLogger(__name__)

# Each table as a new database gets it. The `tasks` and `settings` tables are their own,
# so saves made before them load unchanged: the `game` table keeps its columns.
TABLES = (
    "CREATE TABLE IF NOT EXISTS game(age_number INTEGER, size INTEGER, money INTEGER, "
    "music_volume INTEGER, sfx_volume INTEGER)",
    "CREATE TABLE IF NOT EXISTS buildings(level INTEGER, row INTEGER, column INTEGER, "
    "door_side TEXT, booster INTEGER NOT NULL DEFAULT 0, "
    "income_fraction REAL NOT NULL DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS tasks(done TEXT NOT NULL DEFAULT '', "
    "boost_unlocked INTEGER NOT NULL DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS settings(language TEXT, skip_intro INTEGER, "
    f"ui_scale INTEGER NOT NULL DEFAULT {DEFAULT_UI_SCALE}, "
    f"master_volume REAL NOT NULL DEFAULT {DEFAULT_MASTER_VOLUME}, "
    "version_label INTEGER NOT NULL DEFAULT 1)",
)

# Columns added since a table's first version, oldest first: (table, column, DDL). An old
# table's rows get the column's default.
MIGRATIONS = (
    # No default: a row without a door side gets one when loaded.
    ("buildings", "door_side", "TEXT"),
    # Before boosters every building was a plain one.
    ("buildings", "booster", "INTEGER NOT NULL DEFAULT 0"),
    # The cents a boosted payout holds back.
    ("buildings", "income_fraction", "REAL NOT NULL DEFAULT 0"),
    ("settings", "ui_scale", f"INTEGER NOT NULL DEFAULT {DEFAULT_UI_SCALE}"),
    ("settings", "master_volume", f"REAL NOT NULL DEFAULT {DEFAULT_MASTER_VOLUME}"),
    ("settings", "version_label", "INTEGER NOT NULL DEFAULT 1"),
)


class SqliteSaves:
    """See `app.saves.Saves`. Loading creates and migrates the tables first."""

    storage_ok = True
    save_is_invalid = False

    def __init__(
        self, database: "Database", starting_money: int, default_volumes: Volumes
    ) -> None:
        self.database = database
        self._starting_money = starting_money
        self._default_volumes = default_volumes

    def _new_board(self) -> tuple[int, int, int]:
        """The `game` row's age, size and money of a new game."""
        return NEW_GAME_AGE, NEW_GAME_SIZE, self._starting_money

    def _rows(self, query: str) -> list[tuple]:
        rows = self.database.execute_safely(query, True)
        assert rows is not None
        return rows

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """One connection for the `database.execute` calls inside, committed once at the
        end. On any error nothing is written, and the error is raised again."""
        self.database.connect()
        try:
            yield
            self.database.commit()
        except Exception as error:
            assert self.database.connection is not None
            self.database.connection.rollback()
            logger.error("Saving failed, nothing was written: %s", error)
            raise
        finally:
            self.database.disconnect()

    def _create_tables(self) -> None:
        for statement in TABLES:
            self.database.execute_safely(statement)
        for table, column, ddl in MIGRATIONS:
            columns = self._rows(f"PRAGMA table_info({table})")
            if column not in [existing[1] for existing in columns]:
                self.database.execute_safely(
                    f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"
                )
        # One row each, so the UPDATEs always hit a row.
        self.database.execute_safely(
            "INSERT INTO tasks(done, boost_unlocked) "
            "SELECT '', 0 WHERE NOT EXISTS (SELECT 1 FROM tasks)"
        )
        self.database.execute_safely(
            "INSERT INTO settings(language, skip_intro) "
            "SELECT ?, 0 WHERE NOT EXISTS (SELECT 1 FROM settings)",
            params=(DEFAULT_LANGUAGE,),
        )

    def load(self) -> SaveData:
        self._create_tables()
        age_number, size, money, music_volume, sfx_volume = self._game_row()
        buildings = self._load_buildings(size)
        done_text, boost_unlocked = self._rows(
            "SELECT done, boost_unlocked FROM tasks"
        )[0]
        return SaveData(
            age_number,
            size,
            money,
            buildings,
            frozenset(int(i) for i in done_text.split(",") if i.strip().isdigit()),
            bool(boost_unlocked),
            Volumes(music_volume, sfx_volume),
        )

    def _game_row(self) -> tuple:
        """The `game` table's row, made first if there is none."""
        rows = self._rows("SELECT * FROM game")
        if not rows:
            self.database.execute_safely(
                "INSERT INTO game(age_number, size, money, music_volume, sfx_volume) "
                "VALUES(?, ?, ?, ?, ?)",
                params=(*self._new_board(), *self._default_volumes),
            )
            rows = self._rows("SELECT * FROM game")
        return rows[0]

    def _load_buildings(self, size: int) -> tuple[BuildingRecord, ...]:
        """The saved buildings. A row off the board is deleted."""
        records = []
        for level, row, column, door_side, booster, fraction in self._rows(
            "SELECT level, row, column, door_side, booster, income_fraction "
            "FROM buildings"
        ):
            if is_on_board(row, column, size):
                records.append(
                    BuildingRecord(
                        level, row, column, door_side, bool(booster), fraction
                    )
                )
            else:
                self.database.execute_safely(
                    "DELETE FROM buildings WHERE level=? AND row=? AND column=?",
                    params=(level, row, column),
                )
        return tuple(records)

    def save(self, data: SaveData) -> bool:
        """A failed write raises and leaves the previous save, so this returns True."""
        with self._transaction():
            self.database.execute(
                "UPDATE game SET age_number=?, size=?, money=?",
                params=(data.age_number, data.size, data.money),
            )
            self.database.execute("DELETE FROM buildings")
            self.database.execute(
                "UPDATE tasks SET done=?, boost_unlocked=?",
                params=(
                    ",".join(str(i) for i in sorted(data.tasks_done)),
                    int(data.boost_unlocked),
                ),
            )
            for building in data.buildings:
                self.database.execute(
                    "INSERT INTO buildings(level, row, column, door_side, booster, "
                    "income_fraction) VALUES(?, ?, ?, ?, ?, ?)",
                    params=(
                        building.level,
                        building.row,
                        building.column,
                        building.door_side,
                        int(building.booster),
                        building.income_fraction,
                    ),
                )
        return True

    def has_save_data(self, age_number: int, building_count: int) -> bool:
        """A board that is still a new game's has nothing to continue."""
        new_age = self._new_board()[0]
        return building_count > 0 or age_number > new_age

    def reset(self) -> None:
        with self._transaction():
            self.database.execute(
                "UPDATE game SET age_number=?, size=?, money=?",
                params=self._new_board(),
            )
            self.database.execute("DELETE FROM buildings")
            self.database.execute("UPDATE tasks SET done='', boost_unlocked=0")

    def load_settings(self) -> GameSettings:
        self._create_tables()
        language, skip_intro, ui_scale, master_volume, version_label = self._rows(
            "SELECT language, skip_intro, ui_scale, master_volume, version_label "
            "FROM settings"
        )[0]
        if ui_scale not in UI_SCALES:
            ui_scale = DEFAULT_UI_SCALE  # a step removed since, or a hand-edited file
        # Not clamped here: GameAudio.set_master_volume clamps what it gets.
        return GameSettings(
            language,
            bool(skip_intro),
            ui_scale,
            float(master_volume),
            bool(version_label),
        )

    def save_language(self, language: str) -> None:
        self.database.execute_safely(
            "UPDATE settings SET language=?", params=(language,)
        )

    def save_skip_intro(self, skip_intro: bool) -> None:
        self.database.execute_safely(
            "UPDATE settings SET skip_intro=?", params=(int(skip_intro),)
        )

    def save_ui_scale(self, ui_scale: int) -> None:
        self.database.execute_safely(
            "UPDATE settings SET ui_scale=?", params=(ui_scale,)
        )

    def save_version_label(self, version_label: bool) -> None:
        self.database.execute_safely(
            "UPDATE settings SET version_label=?", params=(int(version_label),)
        )

    def save_audio_settings(self, master: float, music: float, sfx: float) -> None:
        with self._transaction():
            self.database.execute(
                "UPDATE game SET music_volume=?, sfx_volume=?", params=(music, sfx)
            )
            # The master volume is a player setting, so New Game keeps it.
            self.database.execute(
                "UPDATE settings SET master_volume=?", params=(master,)
            )
