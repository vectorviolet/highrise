import pygame
import pytest

from gameplay import lit_city
from gameplay.buildings import sprites
from gameplay.lit_city import CityLights


def _windows_in_recipe(level: int) -> int:
    kinds = sprites.recipes()["levels"][level - 1]["floors"]
    return sum(
        {"door_window": 1, "window": 1, "windows": 2}.get(kind, 0) for kind in kinds
    )


ALL = [
    (age, level, side)
    for age in sprites.recipes()["ages"]
    for level in range(1, sprites.level_count() + 1)
    for side in sprites.DOOR_SIDES
]


@pytest.mark.parametrize("age,level,side", ALL)
def test_every_window_of_every_sprite_has_a_pane_mask_inside_the_sprite(
    age, level, side
):
    masks = sprites.window_panes(age, level, side)
    assert len(masks) == _windows_in_recipe(level)  # doors and gates are not windows
    size = sprites.game_sprite(age, level, side).get_size()
    sprite_mask = pygame.mask.from_surface(sprites.game_sprite(age, level, side), 127)
    for mask in masks:
        assert mask.get_size() == size
        assert mask.count() > 0
        # the pane is part of the building (an opaque pixel of the sprite)
        assert mask.overlap_area(sprite_mask, (0, 0)) == mask.count()


def test_a_booster_has_no_windows():
    for level in range(1, sprites.level_count(booster=True) + 1):
        assert sprites.window_panes("rock", level, "left", True) == ()


def test_panes_are_ordered_left_to_right_and_do_not_overlap():
    masks = sprites.window_panes("wood", 11, "left")
    lefts = [mask.get_bounding_rects()[0].x for mask in masks]
    assert lefts == sorted(lefts)
    total = sum(mask.count() for mask in masks)
    union = pygame.Mask(masks[0].get_size())
    for mask in masks:
        union.draw(mask, (0, 0))
    assert union.count() == total


def test_the_dark_panes_of_a_building_are_stable_and_about_a_fifth():
    assert lit_city.lit_pattern(5, 6) == lit_city.lit_pattern(5, 6)
    patterns = [lit_city.lit_pattern(seed, 6) for seed in range(400)]
    assert len(set(patterns)) > 10  # it varies from building to building
    assert all(any(pattern) for pattern in patterns)  # never a fully dark building
    dark = sum(not lit for pattern in patterns for lit in pattern) / (400 * 6)
    assert 0.12 < dark < 0.28
    assert all(lit_city.lit_pattern(seed, 1) == (True,) for seed in range(50))
    assert lit_city.lit_pattern(3, 0) == ()


def test_pane_colors_are_stable_and_warm():
    assert lit_city.pane_color(4, 1) == lit_city.pane_color(4, 1)
    for seed in range(20):
        red, green, blue = lit_city.pane_color(seed, 0)
        assert red > green > blue


def test_the_pool_moves_toward_the_side_with_the_windows():
    # A door on the right leaves the window on the left face, and the other way around; two
    # windows are centered.
    right = lit_city.pool_shift(("rock", 2, "right", False))
    left = lit_city.pool_shift(("rock", 2, "left", False))
    assert right < 0 < left
    assert abs(lit_city.pool_shift(("rock", 5, "left", False))) < abs(left)
    assert lit_city.pool_shift(("rock", 1, "left", False)) == 0  # no window


def test_falloff_is_one_in_the_middle_and_zero_at_the_radius():
    assert lit_city.falloff(0, 10) == 1
    assert lit_city.falloff(10, 10) == 0
    assert lit_city.falloff(50, 10) == 0
    assert 0 < lit_city.falloff(5, 10) < 1
    assert lit_city.falloff(1, 0) == 0


def test_light_surface_is_brightest_in_the_middle():
    light = lit_city.light_surface(6)
    assert light.get_size() == (13, 13)
    assert light.get_at((6, 6))[:3] == lit_city.LIGHT_COLOR
    assert light.get_at((0, 6))[:3] == (0, 0, 0)


class _Building:
    age = "rock"
    door_side = "left"
    is_booster = False

    def __init__(self, level: int, x: int, y: int) -> None:
        self.level = level
        size = sprites.game_sprite("rock", level, "left").get_size()
        self.rect = pygame.Rect((x, y), size)


def test_a_building_in_front_covers_the_windows_of_the_one_behind():
    behind, front = _Building(5, 100, 100), _Building(5, 100, 100)
    city = CityLights([behind, front])
    assert pygame.mask.from_surface(city._windows_of(0, behind)).count() == 0
    assert pygame.mask.from_surface(city._windows_of(1, front)).count() > 0


def test_a_building_beside_it_does_not_cover_the_windows():
    left, right = _Building(5, 100, 100), _Building(5, 400, 100)
    city = CityLights([left, right])
    assert pygame.mask.from_surface(city._windows_of(0, left)).count() > 0


def test_serials_follow_the_order_buildings_are_first_seen_and_stay():
    first, second = _Building(2, 0, 0), _Building(3, 0, 0)
    city = CityLights([first, second])
    assert (city.serial(first), city.serial(second)) == (0, 1)
    assert (city.serial(second), city.serial(first)) == (1, 0)


def test_a_building_without_windows_draws_no_lit_panes():
    door_only = _Building(1, 100, 100)
    city = CityLights([door_only])
    assert city._windows_of(0, door_only) is None
