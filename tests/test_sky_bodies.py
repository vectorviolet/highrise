import pytest

from gameplay import sky_bodies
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


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080), (800, 600)])
def test_the_arc_is_relative_to_the_surface_and_clear_of_the_bottom(size):
    width, height = size
    left = sky_bodies.position(0, size)
    top = sky_bodies.position(0.5, size)
    right = sky_bodies.position(1, size)
    assert left[0] == 0 and right[0] == pytest.approx(width)
    assert top[0] == pytest.approx(width / 2)
    assert top[1] < left[1] == pytest.approx(right[1])  # up in the middle
    assert 0 < top[1] and left[1] < height / 2  # the HUD bar is at the bottom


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
            assert y + sky_bodies.MOON_RADIUS * size[1] < 354
