"""The game session: the player, the board, the age tasks and the rules that change them.

Nothing here draws, plays a sound or knows a panel. A rule reports what happened (the building
it placed, the cost it paid, or a `Refusal`) and `Game` gives the feedback.
"""

from enum import Enum, auto
from random import choice
from typing import NamedTuple

from app.saves import (
    BuildingRecord,
    SaveData,
    Volumes,
    valid_door_side,
    valid_fraction,
    valid_level,
)
from domain.player import Player
from gameplay.buildings.building import AGES, Building, Buildings
from gameplay.tasks import AgeTasks, TasksConfig
from gameplay.tilemap import Tilemap


class Refusal(Enum):
    """Why a rule did nothing. A refused action changes nothing and costs nothing."""

    LOCKED = auto()
    NOT_ENOUGH_MONEY = auto()
    BOARD_FULL = auto()
    MAX_SIZE = auto()
    MAX_AGE = auto()
    TASKS_OPEN = auto()


class Built(NamedTuple):
    building: Building
    cost: int


class GameSession:
    def __init__(
        self,
        buildings: Buildings,
        tasks_config: TasksConfig,
        *,
        max_size: int,
        max_building_level: int,
    ) -> None:
        """`buildings` comes with its callbacks (payout, merge, carried income) already set."""
        self.player = Player()
        self.buildings = buildings
        self.tasks = AgeTasks(tasks_config, buildings, AGES)
        self.max_size = max_size
        self.max_building_level = max_building_level
        self._tilemap: Tilemap | None = None

    @property
    def tilemap(self) -> Tilemap:
        assert self._tilemap is not None, "tilemap not loaded yet"
        return self._tilemap

    @tilemap.setter
    def tilemap(self, tilemap: Tilemap) -> None:
        self._tilemap = tilemap

    def board_is_full(self) -> bool:
        return len(self.buildings) == self.tilemap.row_count * self.tilemap.column_count

    def describe_board(self) -> str:
        """The board in one line, for the session log."""
        highest = max((b.level for b in self.buildings), default=0)
        return (
            f"age {self.buildings.age_number + 1}, "
            f"{self.tilemap.row_count}x{self.tilemap.column_count} tiles, "
            f"{len(self.buildings)} buildings, highest level {highest}, "
            f"money {self.player.money}"
        )

    # ── rules ──

    def expand(self) -> int | Refusal:
        """Grows the map by one row and column; returns the cost paid."""
        tilemap = self.tilemap
        if tilemap.is_max_size():
            return Refusal.MAX_SIZE
        cost = tilemap.get_expand_cost()
        if not self.player.spend(cost):
            return Refusal.NOT_ENOUGH_MONEY
        tilemap.expand()
        for building in self.buildings:
            building.tile = tilemap[building.tile.row_number - 1][
                building.tile.column_number - 1
            ]
        return cost

    def add_building(
        self,
        level: int,
        row_number: int,
        column_number: int,
        door_side: str | None = None,
        *,
        booster: bool = False,
        income_fraction: float = 0.0,
    ) -> Building:
        """Add a building (or a booster) for free and return it; `door_side=None` picks a random
        side (a newly built one)."""
        new_building = self.buildings.create(
            level,
            self.tilemap[row_number - 1][column_number - 1],
            door_side=door_side,
            booster=booster,
            income_fraction=income_fraction,
        )
        self.buildings.append(new_building)
        self.buildings.sort_by_depth()
        return new_building

    def build(self, *, booster: bool = False) -> Built | Refusal:
        """Buys a level 1 building (or booster) of the current age on a random empty tile."""
        if booster and not self.tasks.boost_unlocked:
            return Refusal.LOCKED
        cost = (
            self.buildings.get_booster_cost()
            if booster
            else self.buildings.get_build_cost()
        )
        if not self.player.can_afford(cost):
            return Refusal.NOT_ENOUGH_MONEY

        tilemap = self.tilemap
        all_tiles = {
            (r + 1, c + 1)
            for r in range(tilemap.row_count)
            for c in range(tilemap.column_count)
        }
        occupied = {(b.tile.row_number, b.tile.column_number) for b in self.buildings}
        empty_tiles = list(all_tiles - occupied)
        if not empty_tiles:
            return Refusal.BOARD_FULL

        row_number, column_number = choice(empty_tiles)
        building = self.add_building(1, row_number, column_number, booster=booster)
        paid = self.player.spend(cost)
        assert paid
        return Built(building, cost)

    def next_age(self) -> int | Refusal:
        """Moves every building to the next age; returns the cost paid."""
        if self.buildings.age_number >= self.buildings.max_age_number:
            return Refusal.MAX_AGE
        # Check everything first, then pay: a refused NEXT AGE costs nothing.
        self.tasks.update()
        if not self.tasks.all_done():
            return Refusal.TASKS_OPEN
        cost = self.tasks.next_age_cost()
        if not self.player.spend(cost):
            return Refusal.NOT_ENOUGH_MONEY
        self.buildings.set_age(self.buildings.age_number + 1)
        return cost

    def move_buildings(self, rotation: str) -> None:
        self.buildings.move(rotation, self.tilemap, self.max_building_level)

    def sell(self, building: Building) -> bool:
        """Sells `building` for its price; False when it is no longer on the board."""
        if building not in self.buildings:
            return False
        self.buildings.remove(building)
        self.player.earn(building.sell_price)
        return True

    def pay_out(self, building: Building, amount: int) -> int:
        """A building's payout: the boosters covering its tile raise what it earns this moment.
        Returns what the player got."""
        amount = building.boosted_income(
            amount, self.buildings.income_multiplier(building)
        )
        self.player.earn(amount)
        return amount

    # ── saving and loading ──

    def apply_save(self, data: SaveData) -> None:
        """Puts a saved game on the board (not its volumes: they are the audio's)."""
        self.player.money = data.money
        self.tilemap = Tilemap(data.size, self.max_size)
        self.buildings.age_number = data.age_number
        self.buildings.clear()
        for record in data.buildings:
            self._restore_building(record)
        self.tasks.restore(set(data.tasks_done), data.boost_unlocked)

    def _restore_building(self, record: BuildingRecord) -> None:
        """Puts one saved building on the board, its values held to what a building can
        have."""
        level, row, column, door_side, booster, fraction = record
        maximum = (
            self.buildings.boosters.max_level if booster else self.max_building_level
        )
        self.add_building(
            valid_level(level, row, column, maximum),
            row,
            column,
            valid_door_side(door_side, row, column),
            booster=booster,
            income_fraction=valid_fraction(fraction, row, column),
        )

    def capture_save(self, volumes: Volumes) -> SaveData:
        """What a save holds, from the live session and the audio's `volumes`."""
        return SaveData(
            self.buildings.age_number,
            self.tilemap.row_count,
            self.player.money,
            tuple(
                BuildingRecord(
                    b.level,
                    b.tile.row_number,
                    b.tile.column_number,
                    b.door_side,
                    b.is_booster,
                    b.income_fraction,
                )
                for b in self.buildings
            ),
            frozenset(self.tasks.done),
            self.tasks.boost_unlocked,
            volumes,
        )
