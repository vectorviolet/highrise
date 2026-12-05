"""Buildings.move() is the core 2048-style slide/merge mechanic: buildings
in a row or column slide toward the moved-toward edge, and equal-level
adjacent buildings merge. move() resolves the grid assignment (.tile) and
merge intent (.should_destroy/.merge_target) synchronously; only the visual
glide is animated frame-by-frame via control_moving(), which is tested
separately below without needing to simulate that animation."""

from pygame import Vector2

from gameplay.buildings.boosters import BoosterConfig
from gameplay.buildings.building import AGES, Building, Buildings
from gameplay.tilemap import Tilemap

MAX_LEVEL = 6


def make_grid(assets, size=3) -> tuple[Buildings, Tilemap]:
    return Buildings(boosters=BoosterConfig.load(AGES)), Tilemap(
        size=size, max_size=size
    )


def place(
    buildings: Buildings, tilemap: Tilemap, level: int, row: int, col: int
) -> Building:
    b = Building(level, 0, tilemap[row - 1][col - 1], door_side="left", on_payout=None)
    buildings.append(b)
    return b


def test_move_left_slides_a_lone_building_to_the_first_column(assets):
    buildings, tilemap = make_grid(assets)
    b = place(buildings, tilemap, level=1, row=1, col=3)

    buildings.move("left", tilemap, MAX_LEVEL)

    assert (b.tile.row_number, b.tile.column_number) == (1, 1)
    assert b.should_destroy is False


def test_move_right_slides_a_lone_building_to_the_last_column(assets):
    buildings, tilemap = make_grid(assets)
    b = place(buildings, tilemap, level=1, row=1, col=1)

    buildings.move("right", tilemap, MAX_LEVEL)

    assert (b.tile.row_number, b.tile.column_number) == (1, 3)


def test_move_up_slides_a_lone_building_to_the_first_row(assets):
    buildings, tilemap = make_grid(assets)
    b = place(buildings, tilemap, level=1, row=3, col=1)

    buildings.move("up", tilemap, MAX_LEVEL)

    assert (b.tile.row_number, b.tile.column_number) == (1, 1)


def test_move_down_slides_a_lone_building_to_the_last_row(assets):
    buildings, tilemap = make_grid(assets)
    b = place(buildings, tilemap, level=1, row=1, col=1)

    buildings.move("down", tilemap, MAX_LEVEL)

    assert (b.tile.row_number, b.tile.column_number) == (3, 1)


def test_equal_level_buildings_merge_on_collision(assets):
    buildings, tilemap = make_grid(assets)
    survivor = place(buildings, tilemap, level=1, row=1, col=1)
    sacrificial = place(buildings, tilemap, level=1, row=1, col=2)

    buildings.move("left", tilemap, MAX_LEVEL)

    assert survivor.tile.column_number == 1
    assert survivor.should_destroy is False
    assert sacrificial.tile is survivor.tile  # slid onto the survivor's tile
    assert sacrificial.should_destroy is True
    assert sacrificial.merge_target is survivor


def test_different_level_buildings_pack_adjacent_without_merging(assets):
    buildings, tilemap = make_grid(assets)
    low = place(buildings, tilemap, level=1, row=1, col=1)
    high = place(buildings, tilemap, level=2, row=1, col=3)

    buildings.move("left", tilemap, MAX_LEVEL)

    assert low.tile.column_number == 1
    assert high.tile.column_number == 2  # packed next to `low`, not merged
    assert low.should_destroy is False
    assert high.should_destroy is False


def test_buildings_already_at_max_level_do_not_merge(assets):
    buildings, tilemap = make_grid(assets)
    a = place(buildings, tilemap, level=MAX_LEVEL, row=1, col=1)
    b = place(buildings, tilemap, level=MAX_LEVEL, row=1, col=3)

    buildings.move("left", tilemap, MAX_LEVEL)

    assert a.tile.column_number == 1
    assert b.tile.column_number == 2  # packed adjacent, not merged
    assert a.should_destroy is False
    assert b.should_destroy is False


def test_move_is_a_no_op_while_a_previous_move_is_still_animating(assets):
    buildings, tilemap = make_grid(assets)
    b = place(buildings, tilemap, level=1, row=1, col=3)

    buildings.move("left", tilemap, MAX_LEVEL)
    assert buildings.is_moving()  # velocity set by set_target_tile, not yet settled

    buildings.move("right", tilemap, MAX_LEVEL)  # should be ignored entirely

    assert (b.tile.row_number, b.tile.column_number) == (1, 1)


def test_control_moving_finalizes_a_settled_merge_into_a_leveled_up_building(assets):
    buildings, tilemap = make_grid(assets)
    tile = tilemap[0][0]
    survivor = Building(2, 0, tile, door_side="left", on_payout=None)
    sacrificial = Building(2, 0, tile, door_side="left", on_payout=None)
    sacrificial.should_destroy = True
    sacrificial.merge_target = survivor
    # Both still have their construction-time (0, 0) velocity -- simulates
    # the glide animation having already reached its target.
    buildings.extend([survivor, sacrificial])

    buildings.control_moving()

    assert survivor not in buildings
    assert sacrificial not in buildings
    assert len(buildings) == 1
    merged = buildings[0]
    assert merged.level == 3
    assert merged.tile is tile


def test_control_moving_settles_a_building_that_reached_its_target(assets):
    buildings, tilemap = make_grid(assets)
    b = place(buildings, tilemap, level=1, row=1, col=1)
    b.set_target_tile(tilemap[0][2])  # starts gliding toward column 3
    assert b.rigidbody.velocity != Vector2(0, 0)
    # Snap it to (just past) the target position, as if a frame's worth of
    # movement had already carried it there.
    b.rect.topleft = (int(b.target_position.x), int(b.target_position.y))

    buildings.control_moving()

    assert b.rigidbody.velocity == Vector2(0, 0)
    assert tuple(b.rect.topleft) == (int(b.target_position.x), int(b.target_position.y))


def _settled_merge(tile) -> tuple[Building, Building]:
    """A survivor and a sacrificial building that already glided onto its tile."""
    survivor = Building(1, 0, tile, door_side="left", on_payout=None)
    sacrificial = Building(1, 0, tile, door_side="left", on_payout=None)
    sacrificial.should_destroy = True
    sacrificial.merge_target = survivor
    return survivor, sacrificial


def test_control_moving_applies_two_adjacent_merges_in_the_same_frame(assets):
    played = []
    buildings, tilemap = make_grid(assets)
    buildings.on_merge = lambda: played.append("merge")
    survivor_a, sacrificial_a = _settled_merge(tilemap[0][0])
    survivor_b, sacrificial_b = _settled_merge(tilemap[0][1])
    # Column order, as move() leaves it. Removing items mid-loop used to make
    # the loop skip sacrificial_b, delaying the second merge by a frame.
    buildings.extend([survivor_a, sacrificial_a, sacrificial_b, survivor_b])

    buildings.control_moving()

    assert len(buildings) == 2
    assert [b.level for b in buildings] == [2, 2]
    assert [b.tile for b in buildings] == [tilemap[0][0], tilemap[0][1]]
    for old in (survivor_a, sacrificial_a, survivor_b, sacrificial_b):
        assert all(b is not old for b in buildings)
    assert played == ["merge", "merge"]


def test_control_moving_does_not_skip_the_building_after_a_merge(assets):
    buildings, tilemap = make_grid(assets)
    survivor, sacrificial = _settled_merge(tilemap[0][0])
    tile = tilemap[0][2]
    tile.selected = True
    tile.rect = tile.selected_rect
    other = Building(1, 0, tile, door_side="left", on_payout=None)
    assert tuple(other.rect.topleft) != tuple(map(int, other.selected_position))
    buildings.extend([survivor, sacrificial, other])

    buildings.control_moving()

    # `other` still gets its snap to the selected position in this frame.
    assert tuple(other.rect.topleft) == tuple(map(int, other.selected_position))
    assert other in buildings
    assert [b.tile.column_number for b in buildings] == [1, 3]


def test_control_moving_calls_the_merge_callback_once_per_merge(assets):
    played = []
    buildings, tilemap = make_grid(assets)
    buildings.on_merge = lambda: played.append("merge")
    buildings.extend(_settled_merge(tilemap[0][0]))

    buildings.control_moving()
    buildings.control_moving()  # nothing left to merge on the next frame

    assert played == ["merge"]


def test_payout_callback_is_ready_after_creation_age_change_and_merge(assets):
    paid = []
    buildings = Buildings(
        on_payout=lambda _building, amount: paid.append(amount),
        boosters=BoosterConfig.load(AGES),
    )
    tilemap = Tilemap(size=3, max_size=3)
    buildings.append(buildings.create(1, tilemap[0][0]))
    buildings[0]._payout()

    buildings.set_age(1)
    buildings[0]._payout()
    sacrificial = buildings.create(1, tilemap[0][0])
    sacrificial.merge_into(buildings[0])
    buildings.append(sacrificial)
    buildings.control_moving()
    buildings[0]._payout()

    assert paid == [2, 6, 14]
    assert buildings[0].age_number == 1
    assert buildings[0].level == 2


def test_merge_still_waits_until_the_frame_after_arrival(assets):
    buildings, tilemap = make_grid(assets)
    survivor = place(buildings, tilemap, 1, 1, 1)
    sacrificial = place(buildings, tilemap, 1, 1, 2)
    survivor.level_up(sacrificial)
    sacrificial.rect.topleft = tuple(map(int, sacrificial.target_position))

    buildings.control_moving()
    assert len(buildings) == 2
    assert sacrificial.rigidbody.velocity == (0, 0)

    buildings.control_moving()
    assert len(buildings) == 1
    assert buildings[0].level == 2


def test_move_is_ignored_in_the_frame_after_a_merge_arrives(assets):
    buildings, tilemap = make_grid(assets)
    survivor = place(buildings, tilemap, 1, 1, 1)
    sacrificial = place(buildings, tilemap, 1, 1, 2)
    buildings.move("left", tilemap, MAX_LEVEL)
    sacrificial.rect.topleft = tuple(map(int, sacrificial.target_position))
    buildings.control_moving()  # arrived; the merge finishes next frame
    assert not buildings.is_moving() and buildings.is_busy()

    buildings.move("right", tilemap, MAX_LEVEL)  # must not touch the merge

    assert survivor.tile is tilemap[0][0] and sacrificial.tile is tilemap[0][0]
    buildings.control_moving()
    assert [(b.level, b.tile) for b in buildings] == [(2, tilemap[0][0])]


def test_finish_pending_merges_finishes_a_merge_that_is_still_sliding(assets):
    played = []
    buildings, tilemap = make_grid(assets)
    buildings.on_merge = lambda: played.append("merge")
    place(buildings, tilemap, 1, 1, 1)
    place(buildings, tilemap, 1, 1, 2)
    other = place(buildings, tilemap, 2, 2, 3)
    buildings.move("left", tilemap, MAX_LEVEL)

    buildings.finish_pending_merges()

    assert len(buildings) == 2
    assert other in buildings and other.tile is tilemap[1][0]
    (merged,) = [b for b in buildings if b is not other]
    assert (merged.level, merged.tile) == (2, tilemap[0][0])
    assert not any(b.should_destroy for b in buildings)
    assert played == ["merge"]


def test_a_merge_keeps_the_door_side_of_the_building_that_stays(assets):
    buildings, tilemap = make_grid(assets)
    tile = tilemap[0][0]
    survivor = Building(2, 0, tile, door_side="right", on_payout=None)
    sacrificial = Building(2, 0, tile, door_side="left", on_payout=None)
    sacrificial.should_destroy = True
    sacrificial.merge_target = survivor
    buildings.extend([survivor, sacrificial])

    buildings.control_moving()

    assert buildings[0].level == 3
    assert buildings[0].door_side == "right"


def test_changing_the_age_keeps_every_door_side(assets):
    buildings, tilemap = make_grid(assets)
    buildings.append(Building(3, 0, tilemap[0][0], door_side="right", on_payout=None))
    buildings.append(Building(3, 0, tilemap[1][1], door_side="left", on_payout=None))

    buildings.set_age(2)

    assert [b.door_side for b in buildings] == ["right", "left"]
    assert [b.age for b in buildings] == ["modern", "modern"]


def test_the_top_level_is_eleven_two_tens_merge_and_two_elevens_do_not(assets):
    buildings, tilemap = make_grid(assets)
    place(buildings, tilemap, level=10, row=1, col=1)
    place(buildings, tilemap, level=10, row=1, col=2)
    place(buildings, tilemap, level=11, row=2, col=1)
    place(buildings, tilemap, level=11, row=2, col=2)

    buildings.move("left", tilemap, 11)
    buildings.finish_pending_merges()

    assert sorted(b.level for b in buildings) == [11, 11, 11]


def test_buildings_are_drawn_back_to_front_whatever_order_they_were_added(assets):
    # The wide sprites overlap the building on the neighboring tile of the same column: the one
    # on the tile higher on the screen (row 1) is behind and must be drawn first.
    for first_row in (1, 2):
        buildings, tilemap = make_grid(assets)
        rows = (first_row, 3 - first_row)
        for row in rows:
            place(buildings, tilemap, level=1, row=row, col=1)

        buildings.sort_by_depth()

        assert [b.tile.row_number for b in buildings] == [1, 2], rows


def test_depth_order_ignores_the_hover_lift_of_a_tile(assets):
    buildings, tilemap = make_grid(assets)
    front = place(buildings, tilemap, level=1, row=2, col=1)
    back = place(buildings, tilemap, level=1, row=1, col=1)
    tilemap[1][
        0
    ].rect.y -= 100  # a lifted tile (hover) must not jump ahead of the one behind

    buildings.sort_by_depth()

    assert list(buildings) == [back, front]


def test_a_move_leaves_the_buildings_back_to_front(assets):
    buildings, tilemap = make_grid(assets)
    place(buildings, tilemap, level=1, row=3, col=1)
    place(buildings, tilemap, level=2, row=1, col=2)
    place(buildings, tilemap, level=3, row=2, col=3)

    buildings.move("left", tilemap, MAX_LEVEL)

    keys = [(b.tile.unselected_rect.y, b.tile.unselected_rect.x) for b in buildings]
    assert keys == sorted(keys)


def test_a_building_sliding_toward_the_back_stays_in_front_until_it_passes(assets):
    # Column 1 slides up from row 3 to row 1, past the height of the tile (1, 2): by destination the mover is
    # behind the neighbor at once, but on screen it is still in front until it has passed it.
    buildings, tilemap = make_grid(assets)
    neighbor = place(buildings, tilemap, level=2, row=1, col=2)
    mover = place(buildings, tilemap, level=2, row=3, col=1)
    buildings.sort_by_depth()
    assert buildings.index(mover) > buildings.index(neighbor)

    buildings.move("up", tilemap, MAX_LEVEL)
    assert buildings.is_moving()
    assert mover.tile.row_number == 1

    seen_in_front = False
    for _ in range(400):
        buildings.update()
        if not buildings.is_moving():
            break
        if mover.rect.bottom > neighbor.rect.bottom:
            assert buildings.index(mover) > buildings.index(neighbor)
            seen_in_front = True
        else:
            assert buildings.index(mover) < buildings.index(neighbor)
    assert not buildings.is_moving()
    assert seen_in_front  # it was in front for the first part of the slide
    assert list(buildings) == [mover, neighbor]  # landed: the tile order again
