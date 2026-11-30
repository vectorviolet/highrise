import pytest

from gameplay import day_night, stars


def _strength(time: float) -> float:
    return stars.strength_at_glow(day_night.glow_at(time))


def test_no_stars_by_day_all_of_them_at_night():
    assert _strength(0.5) == 0
    assert _strength(0.4) == 0
    assert _strength(0.0) == 1


def test_stars_fade_in_over_dusk_and_out_over_dawn():
    dusk = [_strength(t) for t in (0.75, 0.78, 0.81, 0.84, 0.88)]
    assert dusk == sorted(dusk) and dusk[0] < 0.5 and dusk[-1] == 1
    dawn = [_strength(t) for t in (0.0, 0.2, 0.23, 0.25, 0.3)]
    assert dawn == sorted(dawn, reverse=True) and dawn[0] == 1 and dawn[-1] == 0


def test_the_stars_come_from_a_fixed_seed():
    assert stars.make_stars() == stars.make_stars()
    assert stars.make_stars(1) != stars.make_stars(2)
    assert len(stars.make_stars()) == stars.MAX_STARS


def test_positions_are_inside_the_sky_above_the_hud_bar():
    for star in stars.make_stars():
        assert 0 <= star.x < 1
        assert 0 <= star.y < stars.SKY_BOTTOM < 1


def test_most_stars_are_tiny_and_a_few_are_big():
    kinds = [star.kind for star in stars.make_stars()]
    assert kinds.count("tiny") > kinds.count("small") > kinds.count("big") > 0
    assert all(s.sparkles for s in stars.make_stars() if s.kind == "big")


def test_the_count_follows_the_window_area_and_is_a_prefix_of_the_list():
    assert stars.count_for((1920, 1080)) == 100
    assert stars.count_for((1280, 720)) == 44
    assert stars.count_for((100, 100)) == stars.MIN_STARS
    assert stars.count_for((7680, 4320)) == stars.MAX_STARS  # the list is the cap


def test_twinkle_stays_in_range_varies_and_is_smooth():
    for star in stars.make_stars():
        values = [stars.brightness(star, i / 20) for i in range(400)]
        assert all(0 <= v <= 1 for v in values)
        assert max(values) - min(values) > 0.1
    star = stars.make_stars()[0]
    steps = [
        abs(stars.brightness(star, (i + 1) / 50) - stars.brightness(star, i / 50))
        for i in range(500)
    ]
    assert max(steps) < 0.25  # no flicker jumps (a sparkle rises over about a second)


def test_stars_twinkle_independently():
    first, second = stars.make_stars()[:2]
    pairs = [
        (stars.brightness(first, t), stars.brightness(second, t)) for t in range(30)
    ]
    assert any(a != pytest.approx(b) for a, b in pairs)
