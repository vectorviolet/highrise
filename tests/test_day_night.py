import pygame

from gameplay.buildings import sprites
import pytest

from gameplay import day_night
from gameplay.day_night import DayNight, STEP, START_TIME


def test_day_is_clear_and_night_is_dark_with_glowing_windows():
    assert day_night.overlay_at(0.5)[1] == 0
    assert day_night.glow_at(0.5) == 0
    color, strength = day_night.overlay_at(0.0)
    assert strength > 0.3 and color[2] > color[0]  # a bluish overlay
    assert day_night.glow_at(0.0) == 1


def test_dusk_is_warmer_than_night():
    dusk, _ = day_night.overlay_at(0.75)
    night, _ = day_night.overlay_at(0.0)
    assert dusk[0] > dusk[2] and dusk[0] > night[0]


def test_the_curve_wraps_and_has_no_jumps():
    assert day_night.overlay_at(1.0) == day_night.overlay_at(0.0)
    assert day_night.overlay_at(1.25) == day_night.overlay_at(0.25)
    assert day_night.overlay_at(-0.25) == day_night.overlay_at(0.75)
    previous = day_night.overlay_at(0.0)
    for i in range(1, 1001):
        color, strength = day_night.overlay_at(i / 1000)
        assert all(abs(a - b) < 12 for a, b in zip(color, previous[0]))
        assert abs(strength - previous[1]) < 0.02
        previous = (color, strength)


def test_ambient_is_white_by_day_and_darker_at_night():
    assert day_night.ambient_at(0.5) == (255, 255, 255)
    assert max(day_night.ambient_at(0.0)) < 255


def test_env_off_by_default_and_parsed_when_set():
    assert day_night.parse_env({}) is None
    assert day_night.parse_env({"HIGHRISE_DAYNIGHT": "off"}) is None
    assert day_night.parse_env({"HIGHRISE_DAYNIGHT": "B"}) == ("b", 240.0)
    env = {"HIGHRISE_DAYNIGHT": "a", "HIGHRISE_DAYNIGHT_SECONDS": "30"}
    assert day_night.parse_env(env) == ("a", 30.0)


@pytest.mark.parametrize(
    "env",
    [
        {"HIGHRISE_DAYNIGHT": "c"},
        {"HIGHRISE_DAYNIGHT": "a", "HIGHRISE_DAYNIGHT_SECONDS": "fast"},
        {"HIGHRISE_DAYNIGHT": "a", "HIGHRISE_DAYNIGHT_SECONDS": "0"},
        {"HIGHRISE_DAYNIGHT": "a", "HIGHRISE_DAYNIGHT_SECONDS": "-5"},
        {"HIGHRISE_DAYNIGHT": "a", "HIGHRISE_DAYNIGHT_SECONDS": "nan"},
        {"HIGHRISE_DAYNIGHT": "a", "HIGHRISE_DAYNIGHT_SECONDS": "inf"},
        {"HIGHRISE_DAYNIGHT": "a", "HIGHRISE_DAYNIGHT_SECONDS": "-inf"},
    ],
)
def test_wrong_env_values_fail_early(env):
    with pytest.raises(ValueError):
        day_night.parse_env(env)


def _key(key: int) -> pygame.event.Event:
    return pygame.event.Event(pygame.KEYUP, key=key)


def test_clock_advances_by_real_time_and_pauses():
    clock = DayNight("a", 1.0, [])  # a 1 s day
    clock.advance(1000)
    clock.advance(1050)  # 50 ms of it
    assert clock.time == pytest.approx(START_TIME + 0.05)
    clock.handle_event(_key(pygame.K_F6))
    clock.advance(1100)
    assert clock.time == pytest.approx(START_TIME + 0.05)


def test_keys_step_the_time_and_switch_the_look():
    clock = DayNight("a", 100.0, [])
    clock.handle_event(_key(pygame.K_F8))
    assert clock.time == pytest.approx(START_TIME + STEP)
    clock.handle_event(_key(pygame.K_F7))
    clock.handle_event(_key(pygame.K_F7))
    assert clock.time == pytest.approx(START_TIME - STEP)
    clock.handle_event(_key(pygame.K_F9))
    assert clock.look == "b"
    clock.handle_event(_key(pygame.K_F9))
    assert clock.look == "a"


class _Box:
    """A building as the lights see it: a level 5 brick building."""

    age = "brick"
    level = 5
    is_booster = False

    def __init__(self, rect: pygame.Rect) -> None:
        self.rect = rect


BOX = pygame.Rect((75, 40), sprites.game_sprite("brick", 5).get_size())


def _drawn(look: str, time: float, color: tuple[int, int, int]) -> pygame.Surface:
    clock = DayNight(look, 100.0, [_Box(BOX.copy())])
    clock.paused = True
    clock.time = time
    surface = pygame.Surface((200, 160))
    surface.fill(color)
    clock.draw(surface)
    clock.draw_windows(surface)  # the panel's next object draws these
    return surface


def _warm_pixels(surface: pygame.Surface, rect: pygame.Rect) -> int:
    """How many pixels in `rect` look like a lit pane (bright and warm)."""
    count = 0
    for y in range(rect.top, rect.bottom):
        for x in range(rect.left, rect.right):
            red, green, blue = surface.get_at((x, y))[:3]
            if red > 200 and green > 150 and blue < red - 60:
                count += 1
    return count


def test_look_b_lights_the_windows_at_night_and_nothing_else_is_warm():
    surface = _drawn("b", 0.0, (200, 200, 200))
    assert _warm_pixels(surface, BOX) > 0
    assert _warm_pixels(surface, pygame.Rect(0, 0, 60, 160)) == 0  # off to the side


def test_look_a_has_no_window_glow_at_night():
    surface = _drawn("a", 0.0, (200, 200, 200))
    assert _warm_pixels(surface, BOX) == 0
    assert surface.get_at((100, 84)) == surface.get_at((5, 150))


def test_day_leaves_the_scene_alone_in_both_looks():
    for look in ("a", "b"):
        surface = _drawn(look, 0.5, (123, 200, 50))
        assert surface.get_at((100, 84))[:3] == (123, 200, 50)
        assert surface.get_at((5, 150))[:3] == (123, 200, 50)


def test_the_full_size_buffer_follows_a_surface_whose_quarter_size_is_the_same():
    clock = DayNight("b", 100.0, [])
    clock.paused = True
    clock.time = 0.0
    for size in ((1366, 768), (1364, 768)):  # both 341x192 at a quarter
        surface = pygame.Surface(size)
        surface.fill((200, 200, 200))
        clock.draw(surface)  # a stale buffer of the other size would raise or mis-scale
        assert clock._full is not None and clock._full.get_size() == size


def test_time_spent_away_from_the_board_is_not_added():
    clock = DayNight("a", 100.0, [])
    clock.advance(1000)
    clock.advance(600_000)  # ten minutes in a menu, then the board is drawn again
    assert clock.time == pytest.approx(START_TIME + day_night.MAX_STEP_MS / 1000 / 100)


def test_the_sky_and_the_tint_of_one_frame_show_the_same_time(monkeypatch):
    from gameplay.sky_bodies import SkyBodies

    clock = DayNight("a", 100.0, [])
    clock.advance(0)
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: 50)
    surface = pygame.Surface((200, 160))
    SkyBodies(clock, "sun").draw(surface)  # the first thing drawn moves the clock
    after_sky = clock.time
    clock.draw(surface)  # the tint, drawn later in the same frame
    assert after_sky == pytest.approx(START_TIME + 0.05 / 100)
    assert clock.time == after_sky


def test_look_b_by_day_builds_no_light_map_and_lights_all_49_buildings_at_night():
    boxes = [
        _Box(pygame.Rect(52 * i, 20, 50, 94)) for i in range(49)
    ]  # a full 7x7 board
    clock = DayNight("b", 100.0, boxes)
    clock.paused = True
    clock.time = 0.5
    surface = pygame.Surface((52 * 49 + 20, 160))
    surface.fill((90, 90, 90))
    clock.draw(surface)
    assert clock._light_map is None
    clock.time = 0.0
    clock.draw(surface)
    clock.draw_windows(surface)
    assert _warm_pixels(surface, boxes[-1].rect) > 0


def test_the_shell_environment_does_not_leak_into_tests():
    # conftest's autouse fixture removed any value the developer's shell had
    import os

    assert day_night.ENV_LOOK not in os.environ
    assert day_night.ENV_SECONDS not in os.environ


def test_night_strength_is_zero_by_day_and_full_at_night_and_fades_smoothly():
    assert day_night.night_at(0.5) == 0
    assert day_night.night_at(0.0) == 1
    dusk = [day_night.night_at(0.75 + i / 400) for i in range(41)]
    assert dusk == sorted(dusk) and dusk[0] < 0.5 and dusk[-1] == 1
    assert all(b - a < 0.05 for a, b in zip(dusk, dusk[1:]))


def test_clouds_are_visible_by_day_gone_at_night_and_fade_over_dusk_and_dawn():
    assert day_night.cloud_alpha_at(0.5) == 1
    assert day_night.cloud_alpha_at(0.0) == 0
    dusk = [day_night.cloud_alpha_at(0.75 + i / 400) for i in range(41)]
    assert dusk == sorted(dusk, reverse=True) and dusk[0] > 0.5 and dusk[-1] == 0
    dawn = [day_night.cloud_alpha_at(0.2 + i / 400) for i in range(41)]
    assert dawn == sorted(dawn) and dawn[0] < 0.5 and dawn[-1] == 1
    assert all(b - a < 0.05 for a, b in zip(dusk, dusk[1:]))
    assert all(0 <= day_night.cloud_alpha_at(i / 100) <= 1 for i in range(100))


BASE = (72, 218, 233)


def _on_screen(paint: tuple[int, int, int], time: float) -> tuple[float, ...]:
    """A painted color as it shows in look A: the overlay laid over it."""
    color, strength = day_night.overlay_at(time)
    return tuple(p * (1 - strength) + c * strength for p, c in zip(paint, color))


def _shown_pair(time: float) -> tuple[tuple[float, ...], tuple[float, ...]]:
    zenith, horizon = day_night.sky_paint_at(time, BASE)
    return _on_screen(zenith, time), _on_screen(horizon, time)


def test_the_sky_is_the_base_color_by_day_and_very_dark_blue_at_deep_night():
    assert day_night.sky_paint_at(0.5, BASE) == (BASE, BASE)
    zenith, horizon = _shown_pair(0.0)
    assert all(abs(a - b) <= 2 for a, b in zip(zenith, day_night.NIGHT_SKY))
    assert max(zenith) < 40 and zenith[2] > zenith[0]
    assert sum(horizon) >= sum(zenith)  # the horizon a touch lighter
    assert max(horizon) < 70  # but still very dark


def test_the_sky_blends_between_day_and_night_without_jumps():
    previous = _shown_pair(0.0)
    for i in range(1, 1001):
        now = _shown_pair(i / 1000)
        for part, before in zip(now, previous):
            assert all(abs(a - b) < 14 for a, b in zip(part, before)), i
        previous = now


def test_the_sky_ease_runs_smoothly_from_the_zenith_to_the_horizon_line():
    assert day_night.sky_ease(0) == 0 and day_night.sky_ease(1) == 1
    assert day_night.sky_ease(-1) == 0 and day_night.sky_ease(2) == 1
    steps = [day_night.sky_ease(i / 200) for i in range(201)]
    assert steps == sorted(steps)
    assert all(b - a < 0.02 for a, b in zip(steps, steps[1:]))


def test_window_light_fades_in_smoothly_with_no_step():
    values = []
    for i in range(0, 60):
        clock = DayNight("b", 100.0, [_Box(BOX.copy())])
        clock.paused = True
        clock.time = 0.74 + i * 0.0015  # across dusk
        surface = pygame.Surface((200, 160))
        surface.fill((200, 200, 200))
        clock.draw(surface)
        clock.draw_windows(surface)
        values.append(pygame.transform.average_color(surface, BOX)[0])
    # The light changes by small steps only: nothing jumps in at a threshold.
    assert all(abs(b - a) <= 4 for a, b in zip(values, values[1:]))


def test_the_windows_layer_draws_look_b_windows_after_the_tint_only_at_night():
    from gameplay.day_night import LitWindows

    clock = DayNight("b", 100.0, [_Box(BOX.copy())])
    clock.paused = True
    layer = LitWindows(clock)
    for time, warm in ((0.0, True), (0.5, False)):
        clock.time = time
        surface = pygame.Surface((200, 160))
        surface.fill((200, 200, 200))
        clock.draw(surface)
        assert _warm_pixels(surface, BOX) == 0  # the tint and light map draw none
        layer.draw(surface)
        assert (_warm_pixels(surface, BOX) > 0) is warm
    clock.look = "a"
    clock.time = 0.0
    surface = pygame.Surface((200, 160))
    layer.draw(surface)
    assert _warm_pixels(surface, BOX) == 0


def _warmth(time: float) -> float:
    """How strongly the board is tinted warm: the overlay's opacity times how orange it is."""
    color, strength = day_night.overlay_at(time)
    return strength * max(0, color[0] - color[2]) / 255


def test_the_light_warms_toward_sunset_and_is_warmest_when_the_sun_touches_the_horizon():
    assert _warmth(0.5) == 0 and _warmth(0.45) == 0
    assert _warmth(0.70) > _warmth(0.65) > _warmth(0.62) > 0
    assert _warmth(0.70) > 0.12  # clearly warm at golden hour
    grid = [0.4 + i / 1000 for i in range(0, 401)]
    warmest = max(grid, key=_warmth)
    assert abs(warmest - 0.75) < 0.005


def test_the_light_agrees_with_the_sun_all_afternoon():
    from gameplay import sky_bodies

    times = [0.5 + i / 1000 for i in range(0, 251)]  # noon to sunset
    sun = [
        sky_bodies.sun_warmth(sky_bodies.progress(t, sky_bodies.SUN_RISE))
        for t in times
    ]
    light = [_warmth(t) for t in times]
    assert sun == sorted(sun) and light == sorted(light)  # both only rise toward sunset
    # the sun is orange-red (warmth near 1) exactly where the light is strongest
    assert sun[-1] == pytest.approx(1) and light[-1] == max(light)


def test_the_morning_mirrors_the_evening_but_softer_and_pinker():
    morning = [_warmth(0.22 + i / 1000) for i in range(0, 200)]
    assert max(morning) < _warmth(0.75)
    sunrise, _ = day_night.overlay_at(0.25)
    sunset, _ = day_night.overlay_at(0.75)
    assert (
        sunrise[1] > sunset[1] and sunrise[2] > sunset[2]
    )  # more green and blue: pinker
    assert _warmth(0.40) == 0  # clear by 0.40


def test_every_key_is_continuous():
    for keys in (day_night.KEYS, day_night.SKY_KEYS):
        times = sorted({key[0] for key in keys})
        assert times[0] == 0 and times[-1] == 1  # the curve closes on itself
    for time in sorted({key[0] for key in day_night.KEYS})[1:-1]:
        before, after = (
            day_night.overlay_at(time - 1e-7),
            day_night.overlay_at(time + 1e-7),
        )
        assert all(abs(a - b) <= 1 for a, b in zip(before[0], after[0]))
        assert abs(before[1] - after[1]) < 1e-3
    for time in sorted({key[0] for key in day_night.SKY_KEYS})[1:-1]:
        before = day_night.sky_shown_at(time - 1e-7, BASE)
        after = day_night.sky_shown_at(time + 1e-7, BASE)
        for part_before, part_after in zip(before, after):  # the zenith and the horizon
            assert all(abs(a - b) <= 1 for a, b in zip(part_before, part_after)), time
    assert day_night.glow_at(0.99999) == pytest.approx(day_night.glow_at(0.0), abs=1e-3)
    for part_end, part_start in zip(
        day_night.sky_shown_at(0.99999, BASE), day_night.sky_shown_at(0.0, BASE)
    ):
        assert all(abs(a - b) <= 1 for a, b in zip(part_end, part_start))


def test_the_sky_is_a_gradient_warmest_at_the_horizon_at_golden_hour_and_sunset():
    assert day_night.sky_shown_at(0.5, BASE) == (BASE, BASE)
    assert day_night.sky_weight_at(0.5) == 0
    for time in (0.70, 0.75):
        zenith, horizon = day_night.sky_shown_at(time, BASE)
        assert horizon[0] - horizon[2] > zenith[0] - zenith[2]  # the horizon is warmer
        assert (
            horizon[0] > horizon[2] and zenith[2] > zenith[0]
        )  # warm below, blue above
    # at sunset the zenith has turned purple-blue, darker than the day's sky
    sunset_zenith, sunset_horizon = day_night.sky_shown_at(0.75, BASE)
    assert sunset_zenith[1] < BASE[1] and sum(sunset_horizon) > sum(sunset_zenith)
    # twilight: navy above, purple below
    twilight_zenith, twilight_horizon = day_night.sky_shown_at(0.79, BASE)
    assert twilight_zenith[2] > twilight_zenith[0] and max(twilight_zenith) < 120
    assert twilight_horizon[0] > twilight_zenith[0]


def test_the_sky_shows_its_key_colors_under_the_overlay():
    # painted under the overlay, the colors show as wanted (the paint is never clamped here)
    for time in (0.25, 0.29, 0.68, 0.72, 0.75, 0.79, 0.83, 0.0):
        wanted = day_night.sky_shown_at(time, BASE)
        for shown, want in zip(_shown_pair(time), wanted):
            assert all(abs(a - b) <= 3 for a, b in zip(shown, want)), time


def test_the_sun_stands_out_from_the_sky_behind_it_in_the_evening_and_the_morning():
    import math

    from gameplay import sky_bodies

    for time in [0.62 + i / 100 for i in range(0, 14)] + [0.26, 0.27, 0.3]:
        value = sky_bodies.progress(time, sky_bodies.SUN_RISE)
        assert value is not None
        _x, y = sky_bodies.position(value, (1920, 1080))
        zenith, horizon = day_night.sky_shown_at(time, BASE)
        ease = day_night.sky_ease(y / (sky_bodies.HORIZON * sky_bodies.AUTHORED_HEIGHT))
        sky = tuple(z + (h - z) * ease for z, h in zip(zenith, horizon))
        sun = _on_screen(sky_bodies.sun_color(sky_bodies.sun_warmth(value)), time)
        assert math.dist(sun, sky) >= 70, time
