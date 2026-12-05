import pygame
import pytest

from gameplay import sky_bodies
from gameplay.buildings import sprites
from gameplay.tiles.tile import Tile
from gameplay.sky_bodies import MOON_RISE, SUN_RISE


def test_the_sun_crosses_from_the_left_edge_at_dawn_to_the_right_edge_at_dusk():
    assert sky_bodies.progress(0.25, SUN_RISE) == pytest.approx(0)
    assert sky_bodies.progress(0.5, SUN_RISE) == pytest.approx(0.5)
    assert sky_bodies.progress(0.75, SUN_RISE) == pytest.approx(1)


def test_the_moon_crosses_during_the_night_and_wraps_past_midnight():
    assert sky_bodies.progress(0.75, MOON_RISE) == pytest.approx(0)
    assert sky_bodies.progress(0.0, MOON_RISE) == pytest.approx(0.5)
    assert sky_bodies.progress(0.25, MOON_RISE) == pytest.approx(1)
    assert sky_bodies.progress(1.0, MOON_RISE) == pytest.approx(0.5)


def test_a_body_is_gone_while_the_other_is_high():
    assert sky_bodies.progress(0.0, SUN_RISE) is None
    assert sky_bodies.progress(0.5, MOON_RISE) is None


def test_bodies_slide_in_and_out_past_the_edges_and_overlap_briefly():
    assert sky_bodies.progress(0.24, SUN_RISE) < 0  # rising, before the edge
    assert sky_bodies.progress(0.76, SUN_RISE) > 1  # setting, past the edge
    assert sky_bodies.progress(0.76, MOON_RISE) > 0  # the moon is already coming up


@pytest.mark.parametrize(
    "size", [(1920, 1080), (1920, 1440), (2304, 1080), (2560, 1080)]
)
def test_the_arc_spans_the_canvas_with_its_top_over_the_authored_middle(size):
    width, _height = size
    left = sky_bodies.position(0, size)
    top = sky_bodies.position(0.5, size)
    right = sky_bodies.position(1, size)
    assert right[0] - left[0] == pytest.approx(width)
    assert top[0] == pytest.approx(sky_bodies.AUTHORED_WIDTH / 2)  # over the board
    assert top[1] < left[1] == pytest.approx(right[1])  # up in the middle
    # the same pixels on every canvas: the board does not move with the canvas size either
    assert top[1] == pytest.approx(sky_bodies.position(0.5, (1920, 1080))[1])
    assert sky_bodies.position(0, (1920, 1080))[0] == 0
    assert sky_bodies.position(1, (1920, 1080))[0] == pytest.approx(1920)


@pytest.mark.parametrize(
    "size",
    [
        (1920, 1080),
        (1920, 1200),
        (1920, 1440),
        (2304, 1080),
        (2560, 1080),
        (2560, 1440),
    ],
)
def test_the_moon_never_touches_a_building(size):
    # The moon is drawn over the board, so its disc must miss the tallest building (level 11, of
    # every age) on every tile of the biggest board (selected: 10 px up). The glow around the disc
    # may graze the top of a tower on one of the three back-left tiles: the cover-style towers are
    # up to 212 px tall (the Kenney ones were 154), and the glow is soft light, not a shape.
    radius = round(sky_bodies.MOON_RADIUS * sky_bodies.AUTHORED_HEIGHT)
    disc_surface = pygame.Surface((2 * radius + 1, 2 * radius + 1), pygame.SRCALPHA)
    pygame.draw.circle(disc_surface, (255, 255, 255, 255), (radius, radius), radius)
    disc = pygame.mask.from_surface(disc_surface)
    tile_middle = Tile(1, 1).rect.width // 2  # sprites are centered on their tile
    towers = []
    for age in sprites.age_names():
        sprite = sprites.game_sprite(age, sprites.level_count())
        towers.append(
            (
                sprite.get_width(),
                sprite.get_height(),
                pygame.mask.from_surface(sprite, 127),
            )
        )
    for row in range(1, 8):
        for column in range(1, 8):
            tile_x, tile_y = Tile.get_position(row, column)
            for width, height, solid in towers:
                left = tile_x + tile_middle - width // 2
                top = tile_y + 52 - height - 10
                for i in range(401):
                    x, y = sky_bodies.position(i / 400, size)
                    offset = (round(left - (x - radius)), round(top - (y - radius)))
                    assert disc.overlap(solid, offset) is None, (
                        size,
                        x,
                        y,
                        row,
                        column,
                    )


def test_warmth_is_highest_on_the_horizon():
    assert sky_bodies.sun_warmth(0) == pytest.approx(1)
    assert sky_bodies.sun_warmth(0.5) == pytest.approx(0)


def test_the_moon_arc_stays_above_the_board():
    # The tilemap's top corner is at 354/1080 of the height and its widest part is lower still.
    # While the moon is over the board's width (x from 26% to 74%) its disc stays above that.
    size = (1920, 1080)
    for i in range(101):
        value = i / 100
        x, y = sky_bodies.position(value, size)
        if 0.26 * size[0] <= x <= 0.74 * size[0]:
            assert y + sky_bodies.MOON_RADIUS * sky_bodies.AUTHORED_HEIGHT < 354


def test_the_warmth_blend_picks_neighboring_levels_and_covers_every_warmth():
    last = sky_bodies.WARMTH_LEVELS - 1
    for i in range(0, 1001):
        warmth = i / 1000
        lower, upper, fraction = sky_bodies.warmth_blend(warmth)
        assert 0 <= lower <= upper <= last and upper - lower <= 1
        assert 0 <= fraction < 1 or (lower == upper == last and fraction == 0)
        assert lower + fraction == pytest.approx(warmth * last)
    assert sky_bodies.warmth_blend(-1) == (0, 1, 0)
    assert sky_bodies.warmth_blend(2) == (last, last, 0)


def test_the_sun_parameters_change_continuously_with_warmth():
    radius = 54
    previous = None
    for i in range(0, 1001):
        warmth = i / 1000
        now = (
            *sky_bodies.sun_color(warmth),
            sky_bodies.sun_glow_radius(radius, warmth),
            sky_bodies.sun_glow_strength(warmth),
        )
        if previous is not None:
            assert all(abs(a - b) <= 1 for a, b in zip(now, previous))
        previous = now


class _Clock:
    time = 0.5

    def advance(self, now_ms: int) -> None:
        pass


def test_the_drawn_sun_changes_without_steps_along_its_whole_arc():
    bodies = sky_bodies.SkyBodies(_Clock(), "sun")
    previous = None
    for i in range(0, 501):
        sun = bodies._sun(i / 1000)  # from the horizon to the top of the arc
        reach = sun.get_width() // 2
        samples = [
            tuple(sun.get_at((reach + dx, reach)))
            for dx in (
                0,
                40,
                60,
                80,
                100,
                130,
                150,
            )  # the disc, then out through the glow
        ]
        if previous is not None:
            for now, before in zip(samples, previous):
                assert all(abs(a - b) <= 3 for a, b in zip(now, before)), i
        previous = samples


def test_every_sun_level_is_the_same_size_so_the_disc_never_moves():
    bodies = sky_bodies.SkyBodies(_Clock(), "sun")
    sizes = {
        bodies._sun_level(level).get_size() for level in range(sky_bodies.WARMTH_LEVELS)
    }
    assert len(sizes) == 1
    assert bodies._sun(0.0).get_size() == bodies._sun(0.5).get_size() == sizes.pop()
