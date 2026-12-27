"""What a save holds, the interface of the two places it is kept (`SqliteSaves` on desktop,
`BrowserSaves` in the browser) and the checks a loaded value goes through.

A store reads and writes; it never touches `Game`. `GameSession` applies a `SaveData` to the
board and builds one from it; `Game` adds the volumes.
"""

import logging
from dataclasses import dataclass, field
from typing import NamedTuple, Protocol

from gameplay.buildings.door_side import DOOR_SIDES, default_door_side

logger = logging.getLogger(__name__)

# The master volume a fresh save starts with (also the database column's default).
DEFAULT_MASTER_VOLUME = 1.0

# The board of a new game: the first age and the smallest map (the money is the config's
# `gameplay.starting_money`).
NEW_GAME_AGE = 0
NEW_GAME_SIZE = 2


class GameSettings(NamedTuple):
    """The player's settings, read at launch."""

    language: str
    skip_intro: bool
    ui_scale: int
    master_volume: float
    version_label: bool = True


class Volumes(NamedTuple):
    music: float
    sfx: float


class BuildingRecord(NamedTuple):
    """A saved building. Loaded values are not checked yet: see `valid_level` and the
    functions next to it."""

    level: int
    row: int
    column: int
    door_side: str | None
    booster: bool
    income_fraction: float


@dataclass(frozen=True)
class SaveData:
    """A saved game."""

    age_number: int
    size: int
    money: int
    buildings: tuple[BuildingRecord, ...]
    tasks_done: frozenset[int]
    boost_unlocked: bool
    # Loaded with the board, but written by `save_audio_settings` only: `save` ignores
    # them, and two boards that differ only in volume are equal.
    volumes: Volumes = field(compare=False)


class Saves(Protocol):
    """Where the game is saved."""

    @property
    def storage_ok(self) -> bool:
        """False when nothing written survives a restart (the browser blocks storage)."""

    @property
    def save_is_invalid(self) -> bool:
        """True after `load` found a save it can't read. It is kept until `reset`."""

    def load(self) -> SaveData:
        """The saved game, or a new one's values where there is none. Buildings on tiles
        off the board are left out."""

    def save(self, data: SaveData) -> bool:
        """Writes the board (not the volumes). False if the write didn't stick."""

    def has_save_data(self, age_number: int, building_count: int) -> bool:
        """Whether there is something for Continue, given the board now in the game."""

    def reset(self) -> None:
        """Deletes the saved board. Settings are kept."""

    def load_settings(self) -> GameSettings: ...
    def save_language(self, language: str) -> None: ...
    def save_skip_intro(self, skip_intro: bool) -> None: ...
    def save_ui_scale(self, ui_scale: int) -> None: ...
    def save_version_label(self, version_label: bool) -> None: ...
    def save_audio_settings(self, master: float, music: float, sfx: float) -> None: ...


def is_on_board(row: int, column: int, size: int) -> bool:
    """Whether the tile is on a `size` x `size` board (rows and columns count from 1)."""
    return 1 <= row <= size and 1 <= column <= size


def valid_door_side(door_side: str | None, row: int, column: int) -> str:
    """A save from before door sides (or a damaged value) gets a fixed default."""
    if door_side is None or door_side not in DOOR_SIDES:
        return default_door_side(row, column)
    return door_side


def valid_fraction(fraction: float, row: int, column: int) -> float:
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


def valid_level(level: int, row: int, column: int, maximum: int) -> int:
    """A saved level held to 1..`maximum`, the kind's (a damaged row, or a save made with a
    higher maximum, would otherwise have no sprite)."""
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
