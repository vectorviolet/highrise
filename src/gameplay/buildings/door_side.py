"""The door side of a building.

Since the cover-style art (issue #124) every building has one orientation, so the side no longer
changes how a building looks or plays. It is still picked, kept through merges and age changes and
saved (`buildings.door_side` in the SQLite save, `door_side` in the browser save), so a save stays
readable by older versions of the game and needs no migration.
"""

from random import choice

DOOR_SIDES = ("left", "right")


def random_door_side() -> str:
    return choice(DOOR_SIDES)


def default_door_side(row: int, column: int) -> str:
    """A deterministic side for a building without a saved one."""
    return DOOR_SIDES[(row + column) % 2]
