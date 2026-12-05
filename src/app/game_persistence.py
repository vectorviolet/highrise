import logging
from typing import TYPE_CHECKING, Any, NamedTuple

from gameplay.buildings.door_side import DOOR_SIDES, default_door_side
from gameplay.tilemap import Tilemap
from pygamine.util.localization import DEFAULT_LANGUAGE
from ui.ui_scale import DEFAULT_UI_SCALE, UI_SCALES

logger = logging.getLogger(__name__)

# The master volume a fresh database starts with (also its column default).
DEFAULT_MASTER_VOLUME = 1.0


class GameSettings(NamedTuple):
    """The settings saved in the database's `settings` table."""

    language: str
    skip_intro: bool
    ui_scale: int
    master_volume: float
    version_label: bool = True


class GamePersistenceMixin:
    if TYPE_CHECKING:
        # Attributes / methods supplied by the host class (Game).
        def __getattr__(self, name: str) -> Any: ...

        # Declared here so the mixin's assignments don't narrow the type
        # Game gives it (None until a game is loaded).
        tilemap: Tilemap | None

    def load_data(self) -> None:
        self.init_database()
        self.load_game_data(self.get_game_data())
        self.load_buildings()
        self.load_tasks()

    def init_database(self) -> None:
        self.database.execute_safely(
            "CREATE TABLE IF NOT EXISTS game(age_number INTEGER, size INTEGER, money INTEGER, music_volume INTEGER, sfx_volume INTEGER)"
        )
        self.database.execute_safely(
            "CREATE TABLE IF NOT EXISTS buildings(level INTEGER, row INTEGER, column INTEGER, "
            "door_side TEXT, booster INTEGER NOT NULL DEFAULT 0, "
            "income_fraction REAL NOT NULL DEFAULT 0)"
        )
        building_columns = self.database.execute_safely(
            "PRAGMA table_info(buildings)", True
        )
        assert building_columns is not None
        building_column_names = [column[1] for column in building_columns]
        if "door_side" not in building_column_names:
            # A buildings table from before door sides: its rows get a default when loaded.
            self.database.execute_safely(
                "ALTER TABLE buildings ADD COLUMN door_side TEXT"
            )
        if "booster" not in building_column_names:
            # A buildings table from before boosters: every old row is a plain building.
            self.database.execute_safely(
                "ALTER TABLE buildings ADD COLUMN booster INTEGER NOT NULL DEFAULT 0"
            )
        if "income_fraction" not in building_column_names:
            # Likewise for the cents a boosted payout held back (0 for every old row).
            self.database.execute_safely(
                "ALTER TABLE buildings ADD COLUMN income_fraction REAL NOT NULL DEFAULT 0"
            )
        # The age tasks (done ones of the current age, BOOST unlocked): a separate table with one
        # row, so older saves load unchanged (their tasks start fresh, see load_tasks).
        self.database.execute_safely(
            "CREATE TABLE IF NOT EXISTS tasks(done TEXT NOT NULL DEFAULT '', "
            "boost_unlocked INTEGER NOT NULL DEFAULT 0)"
        )
        self.database.execute_safely(
            "INSERT INTO tasks(done, boost_unlocked) "
            "SELECT '', 0 WHERE NOT EXISTS (SELECT 1 FROM tasks)"
        )
        # A separate table, so saves made before these settings existed load
        # unchanged: the game table keeps its columns. Seeded with the
        # defaults (English, intro shown; the column defaults the UI scale) so the UPDATEs
        # below always hit a row.
        self.database.execute_safely(
            "CREATE TABLE IF NOT EXISTS settings(language TEXT, skip_intro INTEGER, "
            f"ui_scale INTEGER NOT NULL DEFAULT {DEFAULT_UI_SCALE}, "
            f"master_volume REAL NOT NULL DEFAULT {DEFAULT_MASTER_VOLUME}, "
            "version_label INTEGER NOT NULL DEFAULT 1)"
        )
        columns = self.database.execute_safely("PRAGMA table_info(settings)", True)
        assert columns is not None
        names = [column[1] for column in columns]
        if "ui_scale" not in names:
            # A settings table from before the UI scale: its existing row gets the default.
            self.database.execute_safely(
                "ALTER TABLE settings ADD COLUMN "
                f"ui_scale INTEGER NOT NULL DEFAULT {DEFAULT_UI_SCALE}"
            )
        if "master_volume" not in names:
            # Likewise for a table from before the master volume.
            self.database.execute_safely(
                "ALTER TABLE settings ADD COLUMN "
                f"master_volume REAL NOT NULL DEFAULT {DEFAULT_MASTER_VOLUME}"
            )
        if "version_label" not in names:
            # Likewise for a table from before the version label (shown by default).
            self.database.execute_safely(
                "ALTER TABLE settings ADD COLUMN version_label INTEGER NOT NULL DEFAULT 1"
            )
        self.database.execute_safely(
            "INSERT INTO settings(language, skip_intro) "
            "SELECT ?, 0 WHERE NOT EXISTS (SELECT 1 FROM settings)",
            params=(DEFAULT_LANGUAGE,),
        )

    def load_settings(self) -> GameSettings:
        """The saved settings. Needs `init_database()` first."""
        rows = self.database.execute_safely(
            "SELECT language, skip_intro, ui_scale, master_volume, version_label "
            "FROM settings",
            True,
        )
        assert rows, "settings row missing: call init_database() first"
        language, skip_intro, ui_scale, master_volume, version_label = rows[0]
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

    def get_game_data(self) -> list[tuple] | None:
        game_data = self.database.execute_safely("SELECT * FROM game", True)
        if game_data:
            return game_data

        self.database.execute_safely(
            "INSERT INTO game(age_number, size, money, music_volume, sfx_volume) VALUES(?, ?, ?, ?, ?)",
            params=(
                0,
                2,
                self.starting_money,
                self.default_music_volume,
                self.default_sfx_volume,
            ),
        )
        return self.database.execute_safely("SELECT * FROM game", True)

    def load_game_data(self, game_data: list[tuple] | None) -> None:
        if not game_data:
            return

        age_number, size, money, music_volume, sfx_volume = game_data[0]
        self.player.money = money
        self.audio.set_music_volume(music_volume)
        self.audio.set_sfx_volume(sfx_volume)
        self.tilemap = Tilemap(size, self.max_size)
        self.tile_selector.tilemap = self.tilemap
        self.buildings.age_number = age_number

    def load_buildings(self) -> None:
        self.buildings.clear()
        buildings = self.database.execute_safely(
            "SELECT level, row, column, door_side, booster, income_fraction FROM buildings",
            True,
        )
        if not buildings:
            return
        for level, row, column, door_side, booster, fraction in buildings:
            if not self._restore_building(
                level, row, column, door_side, bool(booster), fraction
            ):
                self.database.execute_safely(
                    "DELETE FROM buildings WHERE level=? AND row=? AND column=?",
                    params=(level, row, column),
                )

    def _restore_building(
        self,
        level: int,
        row: int,
        column: int,
        door_side: str | None,
        booster: bool,
        fraction: float,
    ) -> bool:
        """Puts one saved building on the board, its values held to what a building can have
        (the browser save shares this). False, and nothing placed, when its tile is off the board."""
        assert self.tilemap is not None, "tilemap not loaded yet"
        if not (
            1 <= row <= self.tilemap.row_count
            and 1 <= column <= self.tilemap.column_count
        ):
            return False
        # A save from before door sides (or a damaged value) gets a fixed default.
        if door_side not in DOOR_SIDES:
            door_side = default_door_side(row, column)
        self.add_building(
            self._valid_level(level, row, column, booster),
            row,
            column,
            door_side,
            booster=booster,
            income_fraction=self._valid_fraction(fraction, row, column),
        )
        return True

    def load_tasks(self) -> None:
        """The saved task state, for the age that was loaded. A save from before age tasks has an
        empty row: its tasks start fresh and BOOST is unlocked if the age is past the first."""
        rows = self.database.execute_safely(
            "SELECT done, boost_unlocked FROM tasks", True
        )
        assert rows, "tasks row missing: call init_database() first"
        done_text, boost_unlocked = rows[0]
        done = {int(i) for i in done_text.split(",") if i.strip().isdigit()}
        self.tasks.restore(done, bool(boost_unlocked))

    @staticmethod
    def _valid_fraction(fraction: float, row: int, column: int) -> float:
        """A saved income fraction held to what a building can really hold (0 up to, not
        including, 1$; a merge pays the whole dollars): a damaged value (also NaN or infinite)
        becomes 0 instead of paying out a windfall."""
        if 0 <= fraction < 1:
            return fraction
        logger.warning(
            "Saved building at row %s, column %s has income fraction %s; using 0",
            row,
            column,
            fraction,
        )
        return 0.0

    def _valid_level(
        self, level: int, row: int, column: int, booster: bool = False
    ) -> int:
        """A saved level held to 1..the kind's maximum (a damaged row, or a save made with a
        higher maximum, would otherwise have no sprite)."""
        maximum = (
            self.buildings.boosters.max_level if booster else self.max_building_level
        )
        valid = min(max(level, 1), maximum)
        if valid != level:
            logger.warning(
                "Saved building at row %s, column %s has level %s; using %s",
                row,
                column,
                level,
                valid,
            )
        return valid

    def save_audio_settings(self) -> None:
        self.database.execute_safely(
            "UPDATE game SET music_volume=?, sfx_volume=?",
            params=(self.audio.music_volume(), self.audio.sfx_volume()),
        )
        # The master volume is a player setting, so New Game keeps it.
        self.database.execute_safely(
            "UPDATE settings SET master_volume=?", params=(self.audio.master_volume(),)
        )

    def save_game(self) -> None:
        # A merge in progress saves as its finished result, not as two
        # buildings stacked on one tile.
        self.buildings.finish_pending_merges()
        assert self.tilemap is not None, "tilemap not loaded yet"
        self.database.execute_safely(
            "UPDATE game SET age_number=?, size=?, money=?",
            params=(
                self.buildings.age_number,
                self.tilemap.row_count,
                self.player.money,
            ),
        )
        self.database.execute_safely("DELETE FROM buildings")
        self.save_tasks()

        for building in self.buildings:
            self.database.execute_safely(
                "INSERT INTO buildings(level, row, column, door_side, booster, income_fraction) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                params=(
                    building.level,
                    building.tile.row_number,
                    building.tile.column_number,
                    building.door_side,
                    int(building.is_booster),
                    building.income_fraction,
                ),
            )

    def save_tasks(self) -> None:
        self.database.execute_safely(
            "UPDATE tasks SET done=?, boost_unlocked=?",
            params=(
                ",".join(str(i) for i in sorted(self.tasks.done)),
                int(self.tasks.boost_unlocked),
            ),
        )

    def delete_data(self) -> None:
        self.database.execute_safely(
            "UPDATE game SET age_number=?, size=?, money=?",
            params=(0, 2, self.starting_money),
        )
        self.database.execute_safely("DELETE FROM buildings")
        self.database.execute_safely("UPDATE tasks SET done='', boost_unlocked=0")
