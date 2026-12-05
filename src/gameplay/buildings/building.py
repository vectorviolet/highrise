from dataclasses import dataclass
from collections.abc import Iterable
from typing import Callable, SupportsIndex

from pygame import Vector2
from gameplay.buildings import sprites
from gameplay.buildings.door_side import DOOR_SIDES, random_door_side
from gameplay.buildings.boosters import BoosterConfig
from gameplay.tiles.tile import Tile
from pygamine import StateObject
from pygamine import Rigidbody2D

AGES = list(sprites.age_names())


@dataclass
class _MoveAxis:
    line_count: int
    line_length: int
    get_line: Callable
    get_pos: Callable
    get_tile: Callable
    reverse: bool


def _axis_arrived(velocity: float, position: float, target: float) -> bool:
    """True once motion along one axis has reached or passed its target."""
    return (
        velocity == 0
        or (velocity > 0 and position >= target)
        or (velocity < 0 and position <= target)
    )


def _on_screen(building: "Building") -> tuple[int, int]:
    """Where the building is drawn right now (a sliding one is between its tiles): lower on the
    screen is in front, then further right."""
    return building.rect.bottom, building.rect.x


def _depth(building: "Building") -> tuple[int, int]:
    """Where the building's tile is on the screen: lower tiles are in front and are drawn later,
    left to right within a row of the screen."""
    # unselected_rect: the hover lift of a selected tile must not reorder the buildings.
    rect = building.tile.unselected_rect
    return rect.y, rect.x


class Building(StateObject):
    def __init__(
        self,
        level,
        age_number,
        tile: Tile,
        *,
        door_side: str,
        on_payout: Callable[["Building", int], None] | None,
        booster_multiplier: float | None = None,
        income_fraction: float = 0.0,
    ) -> None:
        # on_payout is required (keyword-only) so a building can't be built
        # without deciding where its income goes; pass None for no income.
        # A booster is a building with a `booster_multiplier` (its level's, see BoosterConfig):
        # it earns nothing itself, `Buildings.income_multiplier` applies it to the tiles it covers.
        self.booster_multiplier = booster_multiplier
        self.tile = tile
        self.age_number = age_number
        self.age = AGES[age_number]
        self.selected = False
        self.should_destroy = False
        self.cooldown = 2
        self.level = level
        self.door_side = door_side
        self.speed = 0 if self.is_booster else (self.level * 2 * (age_number + 1)) - 1
        self.sell_price = self.level * (self.age_number + 1) * 70
        self.__set_size()
        self.set_position_from_tile(self.tile)
        super().__init__(
            pos=self.unselected_position,
            size=self.size,
        )
        self.add_surface(None, self.sprite)
        self.add_component(Rigidbody2D).set_velocity((0, 0))
        self.on_payout = on_payout
        self.merge_target: Building | None = None
        # Cents a boosted payout couldn't pay yet (see boosted_income). Carried into the building
        # that replaces this one on a merge or an age change, and saved with the building.
        self.income_fraction = income_fraction
        if on_payout is not None:  # a booster has none: it earns nothing, so no timer
            self.invoke_repeating(
                self._payout, delay=self.cooldown, interval=self.cooldown
            )

    def _payout(self) -> None:
        if self.on_payout:
            self.on_payout(self, self.cooldown * self.speed)

    @property
    def boost_bonus(self) -> float:
        """What a booster adds to the income multiplier: its multiplier minus 1."""
        assert self.booster_multiplier is not None, "not a booster"
        return self.booster_multiplier - 1

    def boosted_income(self, amount: int, multiplier: float) -> int:
        """`amount` times `multiplier` in whole dollars. The cents a payout can't pay are kept
        and paid with later ones, so a small boost still shows on a small income (2$ at x1.2
        pays 2, 2, 3, 2, 3 ...) instead of rounding away."""
        exact = round(amount * multiplier + self.income_fraction, 6)
        paid = int(exact)
        self.income_fraction = exact - paid
        return paid

    @property
    def is_booster(self) -> bool:
        return self.booster_multiplier is not None

    @property
    def rigidbody(self) -> Rigidbody2D:
        return self.require_component(Rigidbody2D)

    def __set_size(self) -> None:
        # Cached per (age, level, booster); the door side doesn't change the picture.
        self.sprite = sprites.game_sprite(self.age, self.level, self.is_booster)
        self.size = self.width, self.height = self.sprite.get_size()

    def set_position_from_tile(self, tile: Tile) -> None:
        # The foot stays 52 px below the tile's top whatever the height, so taller sprites grow up;
        # the sprite is centered on the tile.
        # (the tile's resting rect: a hovered tile is lifted, a building made on it is not)
        rect = tile.unselected_rect
        x = rect.x + rect.width // 2 - self.width // 2
        y = rect.y + 52 - self.height
        self.unselected_position = Vector2(x, y)
        self.selected_position = Vector2(x, y - 10)

    def set_target_tile(self, target_tile: Tile) -> None:
        self.tile = target_tile
        self.set_position_from_tile(target_tile)
        self.target_position = self.unselected_position
        direction = self.target_position - Vector2(self.rect.topleft)
        self.rigidbody.set_velocity(direction.normalize() * 8)

    def level_up(self, sacrificial_building) -> None:
        sacrificial_building.set_target_tile(self.tile)
        sacrificial_building.merge_into(self)

    def merge_into(self, target: "Building") -> None:
        self.merge_target = target
        self.should_destroy = True

    def is_over(self, position) -> bool:
        """Whether `position` (window pixels) is on an opaque pixel of the sprite as drawn."""
        x, y = int(position[0] - self.rect.x), int(position[1] - self.rect.y)
        mask = sprites.solid_mask(self.age, self.level, self.is_booster)
        return (
            0 <= x < mask.get_size()[0]
            and 0 <= y < mask.get_size()[1]
            and bool(mask.get_at((x, y)))
        )

    def has_arrived(self) -> bool:
        target = self.target_position
        position = Vector2(self.rect.topleft)
        velocity = self.rigidbody.velocity
        return _axis_arrived(velocity.x, position.x, target.x) and _axis_arrived(
            velocity.y, position.y, target.y
        )

    def snap_to_target(self) -> None:
        """Stop and place the building exactly on its target position."""
        self.rigidbody.set_velocity(Vector2(0, 0))
        self.rect.topleft = (int(self.target_position.x), int(self.target_position.y))


class Buildings(list[Building]):
    def __init__(
        self,
        *,
        on_merge: Callable[[], None] | None = None,
        on_payout: Callable[[Building, int], None] | None = None,
        on_carried_income: Callable[[Building, int], None] | None = None,
        boosters: BoosterConfig,
    ) -> None:
        super().__init__()
        self.max_age_number = len(AGES) - 1
        self.age_number = 0
        self.on_merge = on_merge
        self.on_payout = on_payout
        # Whole dollars a merge pays out of the two buildings' held-back cents (see _finish_merge).
        self.on_carried_income = on_carried_income
        self.boosters = boosters
        self._booster_list: list[Building] | None = None
        self._was_moving = False

    def create(
        self,
        level: int,
        tile: Tile,
        *,
        age_number: int | None = None,
        door_side: str | None = None,
        booster: bool = False,
        income_fraction: float = 0.0,
    ) -> Building:
        """Construct a building with the collection's payout callback, without adding it.

        `door_side=None` means a new building: it gets a random side (only saved, see
        gameplay/buildings/door_side.py). Pass the side of an existing building to keep it. A
        `booster` earns nothing (no payout callback) and carries its level's multiplier."""
        age = self.age_number if age_number is None else age_number
        if door_side is not None:
            side = door_side
        else:
            # A booster has no door, so it gets a fixed side.
            side = DOOR_SIDES[0] if booster else random_door_side()
        return Building(
            level,
            age,
            tile,
            door_side=side,
            on_payout=None if booster else self.on_payout,
            booster_multiplier=self.boosters.multiplier(level) if booster else None,
            income_fraction=income_fraction,
        )

    def set_age(self, age_number) -> None:
        if age_number <= self.max_age_number:
            self.age_number = age_number

            for i, building in enumerate(self):
                self[i] = self.create(
                    building.level,
                    building.tile,
                    door_side=building.door_side,
                    booster=building.is_booster,
                    income_fraction=building.income_fraction,
                )

    def is_moving(self) -> bool:
        return any(b.rigidbody.velocity != Vector2(0, 0) for b in self)

    def is_busy(self) -> bool:
        """Moving, or an arrived merge is still waiting for its next-frame finish."""
        return self.is_moving() or any(b.should_destroy for b in self)

    def sort_by_depth(self) -> None:
        """Back to front by screen position (tile y, then x), the order `draw` needs now that
        sprites are wider than a tile's gap and overlap their neighbors."""
        self.sort(key=_depth)

    def get_build_cost(self) -> int:
        return (self.age_number + 1) * 100

    def get_booster_cost(self) -> int:
        return self.boosters.price[AGES[self.age_number]]

    def covers(self, booster: Building, row: int, column: int) -> bool:
        """Whether `booster` boosts the tile at `row`, `column`."""
        assert booster.is_booster, "only a booster covers tiles"
        return self.boosters.covers(
            booster.age,
            (booster.tile.row_number, booster.tile.column_number),
            (row, column),
        )

    def income_multiplier(self, building: Building) -> float:
        """What `building`'s income is multiplied by: 1 plus the bonus of every booster
        covering its tile (the bonuses add up). A booster waiting to merge doesn't count:
        it already stands on its survivor's tile."""
        tile = building.tile
        bonus = sum(
            booster.boost_bonus
            for booster in self.boosters_on_board()
            if not booster.should_destroy
            and self.covers(booster, tile.row_number, tile.column_number)
        )
        return 1 + bonus

    def boosters_on_board(self) -> list[Building]:
        """The boosters on the board, kept until the collection changes (every payout asks)."""
        if self._booster_list is None:
            self._booster_list = [b for b in self if b.is_booster]
        return self._booster_list

    # Every change of membership forgets the booster list.
    def append(self, item: Building) -> None:
        self._booster_list = None
        super().append(item)

    def extend(self, items: Iterable[Building]) -> None:
        self._booster_list = None
        super().extend(items)

    def insert(self, index: SupportsIndex, item: Building) -> None:
        self._booster_list = None
        super().insert(index, item)

    def remove(self, item: Building) -> None:
        self._booster_list = None
        super().remove(item)

    def pop(self, index: SupportsIndex = -1) -> Building:
        self._booster_list = None
        return super().pop(index)

    def clear(self) -> None:
        self._booster_list = None
        super().clear()

    def __setitem__(self, index, value) -> None:  # type: ignore[override]
        self._booster_list = None
        super().__setitem__(index, value)

    def __delitem__(self, index) -> None:
        self._booster_list = None
        super().__delitem__(index)

    def control_moving(self) -> None:
        # Merges are collected and applied after the loop: removing from the
        # list while iterating over it would skip the next building.
        settled_merges: list[Building] = []
        for building in self:
            if building.rigidbody.velocity == Vector2(0, 0):
                if building.should_destroy:
                    settled_merges.append(building)
                else:
                    self._snap_idle(building)
            elif building.has_arrived():
                building.snap_to_target()

        self._finish_merges(settled_merges)

    def finish_pending_merges(self) -> None:
        """Finish every pending merge now, as the animation would (used before saving)."""
        self._finish_merges([b for b in self if b.should_destroy])

    def _finish_merges(self, merges: list[Building]) -> None:
        for building in merges:
            self._finish_merge(building)
        if merges:
            self.sort_by_depth()

    @staticmethod
    def _snap_idle(building: Building) -> None:
        position = (
            building.selected_position
            if building.tile.selected
            and building.tile.rect == building.tile.selected_rect
            else building.unselected_position
        )
        building.rect.topleft = (int(position.x), int(position.y))

    def _finish_merge(self, building: Building) -> None:
        target = building.merge_target
        # Board-changing actions wait while is_busy(), so nothing can remove
        # the survivor before its merge finishes.
        assert target is not None and target in self, "merge survivor left the board"
        self.remove(building)
        self.remove(target)
        # Two held-back fractions (each under 1$) can add up to a whole dollar: that dollar is
        # paid now, so the survivor keeps only the cents and a building never holds 1$ or more.
        carried = building.income_fraction + target.income_fraction
        whole = int(carried)
        merged = self.create(
            building.level + 1,
            building.tile,
            age_number=building.age_number,
            door_side=target.door_side,
            booster=building.is_booster,
            income_fraction=carried - whole,
        )
        self.append(merged)
        if whole and self.on_carried_income is not None:
            self.on_carried_income(merged, whole)
        if self.on_merge is not None:
            self.on_merge()

    def update(self) -> None:
        for building in self:
            building.update()
        self.control_moving()
        # While something slides, the draw order follows where each building is now (a sliding
        # one passes in front of or behind its neighbors); once everything has landed it goes
        # back to the tile order. Only frames with motion (and the one after) sort.
        moving = self.is_moving()
        if moving:
            self.sort(key=_on_screen)
        elif self._was_moving:
            self.sort_by_depth()
        self._was_moving = moving

    def draw(self, surface) -> None:
        for building in self:
            building.draw(surface)

    def move(self, rotation: str, tilemap, max_level: int) -> None:
        if self.is_busy():
            return
        axis = self._axis_for(rotation, tilemap)
        for line in range(axis.line_count):
            self._resolve_line(line, axis, max_level)
        self.sort_by_depth()

    @staticmethod
    def _axis_for(rotation: str, tilemap) -> _MoveAxis:
        reverse = rotation in ("down", "right")
        if rotation in ("up", "down"):
            return _MoveAxis(
                line_count=tilemap.column_count,
                line_length=tilemap.row_count,
                get_line=lambda b: b.tile.column_number - 1,
                get_pos=lambda b: b.tile.row_number - 1,
                get_tile=lambda line, pos: tilemap[pos][line],
                reverse=reverse,
            )
        return _MoveAxis(
            line_count=tilemap.row_count,
            line_length=tilemap.column_count,
            get_line=lambda b: b.tile.row_number - 1,
            get_pos=lambda b: b.tile.column_number - 1,
            get_tile=lambda line, pos: tilemap[line][pos],
            reverse=reverse,
        )

    def _can_merge(
        self, previous: "Building | None", building: "Building", max_level: int
    ) -> bool:
        """Equal levels merge, a booster only with a booster (each kind has its own maximum)."""
        return (
            previous is not None
            and previous.is_booster == building.is_booster
            and previous.level == building.level
            and previous.level
            < (self.boosters.max_level if building.is_booster else max_level)
        )

    def _resolve_line(self, line: int, axis: _MoveAxis, max_level: int) -> None:
        line_buildings = sorted(
            [b for b in self if axis.get_line(b) == line],
            key=axis.get_pos,
            reverse=axis.reverse,
        )
        if not line_buildings:
            return

        previous: Building | None = None
        target = 0
        for building in line_buildings:
            if previous is not None and self._can_merge(previous, building, max_level):
                previous.level_up(building)
                previous = None
                continue
            target_pos = axis.line_length - target - 1 if axis.reverse else target
            if axis.get_pos(building) != target_pos:
                building.set_target_tile(axis.get_tile(line, target_pos))
            previous = building
            target += 1
