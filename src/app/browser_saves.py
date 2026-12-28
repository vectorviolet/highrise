"""The browser save: JSON in localStorage through pygamine's `SaveStore`. No SQLite import
belongs on the browser startup path. The game-specific store names also isolate Highrise
from Chokepoint on localhost.
"""

import logging
from math import isfinite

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
from pygamine import SaveStore, web
from pygamine.util.localization import DEFAULT_LANGUAGE
from ui.ui_scale import DEFAULT_UI_SCALE, UI_SCALES

logger = logging.getLogger(__name__)


def _int(value: object, default: int, low: int, high: int | None = None) -> int:
    """`value` held to low..high; `default` if it isn't an int (a hand-edited or damaged save)."""
    if type(value) is not int:
        return default
    return max(low, value) if high is None else min(max(value, low), high)


def _number(value: object, default: float) -> float:
    """`value` if it is a finite number, else `default`."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isfinite(value):
            return value
    return default


def _record(saved: object, size: int) -> BuildingRecord | None:
    """The building a stored entry describes; None if it isn't one on the board."""
    if not isinstance(saved, dict):
        return None
    row, column, level = saved.get("row"), saved.get("column"), saved.get("level")
    if type(row) is not int or type(column) is not int or type(level) is not int:
        return None
    if not is_on_board(row, column, size):
        return None
    return BuildingRecord(
        level,
        row,
        column,
        saved.get("door_side"),
        saved.get("booster") is True,
        _number(saved.get("income_fraction"), 0.0),
    )


def _buildings(records: object, size: int) -> tuple[BuildingRecord, ...]:
    """The stored buildings, the first one of each tile."""
    by_tile: dict[tuple[int, int], BuildingRecord] = {}
    for saved in records if isinstance(records, list) else []:
        record = _record(saved, size)
        if record is not None:
            by_tile.setdefault((record.row, record.column), record)
    return tuple(by_tile.values())


class BrowserSaves:
    """See `app.saves.Saves`. Every loaded value is held to a valid one."""

    save_is_invalid = False

    def __init__(
        self,
        starting_money: int,
        default_volumes: Volumes,
        max_age_number: int,
        max_size: int,
    ) -> None:
        self._starting_money = starting_money
        self._default_volumes = default_volumes
        self._max_age_number = max_age_number
        self._max_size = max_size
        self.settings_store = SaveStore("highrise-settings")
        self.board_store = SaveStore("highrise-save")
        # False when the browser blocks localStorage (nothing survives a reload).
        self.storage_ok = web.storage_available()
        self._settings = self.settings_store.load()  # read once, kept current
        if not self._settings and self.settings_store.exists():
            logger.warning("The stored browser settings are unreadable; using defaults")

    def load(self) -> SaveData:
        data = self.board_store.load()  # read once: every part below comes from it
        self.save_is_invalid = self.board_store.exists() and not data
        if self.save_is_invalid:
            logger.warning("The stored browser save is unreadable; keeping it")
        size = _int(data.get("size"), NEW_GAME_SIZE, NEW_GAME_SIZE, self._max_size)
        done = data.get("tasks_done")
        return SaveData(
            _int(data.get("age"), NEW_GAME_AGE, NEW_GAME_AGE, self._max_age_number),
            size,
            _int(data.get("money"), self._starting_money, 0),
            _buildings(data.get("buildings"), size),
            frozenset(i for i in done if type(i) is int)
            if isinstance(done, list)
            else frozenset(),
            data.get("boost_unlocked") is True,
            Volumes(
                _number(
                    self._settings.get("music_volume"), self._default_volumes.music
                ),
                _number(self._settings.get("sfx_volume"), self._default_volumes.sfx),
            ),
        )

    def save(self, data: SaveData) -> bool:
        assert not self.save_is_invalid, "only reset() may replace an unreadable save"
        stored = {
            "age": data.age_number,
            "size": data.size,
            "money": data.money,
            "tasks_done": sorted(data.tasks_done),
            "boost_unlocked": data.boost_unlocked,
            "buildings": [building._asdict() for building in data.buildings],
        }
        self.board_store.save(stored)
        # SaveStore logs a refused write and returns normally: read it back to know.
        return self.board_store.load() == stored

    def has_save_data(self, age_number: int, building_count: int) -> bool:
        """The stored save decides, readable or not."""
        return self.board_store.exists()

    def reset(self) -> None:
        self.board_store.delete()
        self.save_is_invalid = False

    def load_settings(self) -> GameSettings:
        data = self._settings
        scale = data.get("ui_scale")
        language = data.get("language")
        return GameSettings(
            language if isinstance(language, str) else DEFAULT_LANGUAGE,
            False,
            scale if scale in UI_SCALES else DEFAULT_UI_SCALE,
            _number(data.get("master_volume"), DEFAULT_MASTER_VOLUME),
            data.get("version_label") is not False,
        )

    def save_language(self, language: str) -> None:
        self._settings = self.settings_store.update(language=language)

    def save_skip_intro(self, skip_intro: bool) -> None:
        """The splash never plays in the browser, so there is nothing to keep."""

    def save_ui_scale(self, ui_scale: int) -> None:
        self._settings = self.settings_store.update(ui_scale=ui_scale)

    def save_version_label(self, version_label: bool) -> None:
        self._settings = self.settings_store.update(version_label=version_label)

    def save_audio_settings(self, master: float, music: float, sfx: float) -> None:
        self._settings = self.settings_store.update(
            master_volume=master, music_volume=music, sfx_volume=sfx
        )
