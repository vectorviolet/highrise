import pygame
import pytest

from gameplay import lit_city
from gameplay.buildings import sprites
from gameplay.lit_city import CityLights


ALL = [
    (age, level)
    for age in sprites.age_names()
    for level in range(1, sprites.level_count() + 1)
]


@pytest.mark.parametrize("age,level", ALL)
def test_every_window_mask_gives_panes_inside_the_sprite(age, level):
    masks = sprites.window_panes(age, level)
    size = sprites.game_sprite(age, level).get_size()
    sprite_mask = pygame.mask.from_surface(sprites.game_sprite(age, level), 127)
    for mask in masks:
        assert mask.get_size() == size
        assert mask.count() >= sprites.WINDOW_MIN_AREA  # no stray specks
        # the pane is part of the building (an opaque pixel of the sprite)
        assert mask.overlap_area(sprite_mask, (0, 0)) == mask.count()


def test_known_buildings_have_the_windows_their_art_has():
    assert len(sprites.window_panes("wood", 11)) == 8
    assert len(sprites.window_panes("glass", 11)) == 11
    assert len(sprites.window_panes("modern", 7)) == 7
    assert sprites.window_panes("wood", 1) == ()  # a door only
    assert sprites.window_panes("brick", 1) == ()  # a 6 pixel speck is not a window


def test_every_age_has_lit_windows_from_some_level_on():
    for age in sprites.age_names():
        assert any(sprites.window_panes(age, n) for n in range(1, 12)), age


def test_a_booster_has_no_windows():
    for level in range(1, sprites.level_count(booster=True) + 1):
        assert sprites.window_panes("brick", level, True) == ()


def test_the_panes_are_exactly_the_mask_pixels_of_the_windows():
    mask_file = pygame.image.load(
        "assets/images/buildings/wood/masks/11_mask.png"
    ).convert()
    glass = pygame.mask.from_threshold(
        mask_file, (255, 255, 255, 255), (127, 127, 127, 255)
    )
    union = pygame.Mask(glass.get_size())
    for mask in sprites.window_panes("wood", 11):
        union.draw(mask, (0, 0))
    # every glass pixel belongs to a window, except the specks that were dropped
    assert union.count() <= glass.count()
    assert glass.count() - union.count() < 3 * sprites.WINDOW_MIN_AREA


def test_pieces_of_a_window_close_together_are_one_window(monkeypatch):
    # Modern level 7: its windows have glass in several pieces, which join into 7 windows.
    assert len(sprites.window_panes("modern", 7)) == 7
    monkeypatch.setattr(sprites, "WINDOW_JOIN", 0)
    sprites.window_panes.cache_clear()
    try:
        assert len(sprites.window_panes("modern", 7)) == 10  # one window per piece
    finally:
        monkeypatch.undo()
        sprites.window_panes.cache_clear()


def test_panes_are_ordered_left_to_right_and_do_not_overlap():
    masks = sprites.window_panes("wood", 11)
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


def test_the_pool_moves_toward_the_windows_and_not_without_any():
    for age, level in ALL:
        panes = sprites.window_panes(age, level)
        shift = lit_city.pool_shift((age, level, False))
        if not panes:
            assert shift == 0, (age, level)
            continue
        width = sprites.game_sprite(age, level).get_width()
        middle = sum(m.get_bounding_rects()[0].centerx for m in panes) / len(panes)
        assert shift == pytest.approx((middle - width / 2) * lit_city.POOL_SHIFT)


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
    age = "brick"
    is_booster = False

    def __init__(self, level: int, x: int, y: int) -> None:
        self.level = level
        size = sprites.game_sprite("brick", level).get_size()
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
    door_only = _Building(1, 100, 100)  # brick level 1: no window
    city = CityLights([door_only])
    assert city._windows_of(0, door_only) is None
