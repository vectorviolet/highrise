import pygame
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


def test_falloff_is_one_in_the_middle_and_zero_at_the_radius():
    assert day_night.falloff(0, 10) == 1
    assert day_night.falloff(10, 10) == 0
    assert day_night.falloff(50, 10) == 0
    assert 0 < day_night.falloff(5, 10) < 1
    assert day_night.falloff(1, 0) == 0


def test_light_surface_is_brightest_in_the_middle():
    light = day_night.light_surface(6)
    assert light.get_size() == (13, 13)
    assert light.get_at((6, 6))[:3] == day_night.LIGHT_COLOR
    assert light.get_at((0, 6))[:3] == (0, 0, 0)


def test_env_off_by_default_and_parsed_when_set():
    assert day_night.parse_env({}) is None
    assert day_night.parse_env({"HIGHRISE_DAYNIGHT": "off"}) is None
    assert day_night.parse_env({"HIGHRISE_DAYNIGHT": "B"}) == ("b", 120.0)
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
    def __init__(self, rect: pygame.Rect) -> None:
        self.rect = rect


def _drawn(look: str, time: float, color: tuple[int, int, int]) -> pygame.Surface:
    clock = DayNight(look, 100.0, [_Box(pygame.Rect(80, 60, 40, 60))])
    clock.paused = True
    clock.time = time
    surface = pygame.Surface((200, 160))
    surface.fill(color)
    clock.draw(surface)
    return surface


def test_look_b_lights_a_building_at_night_and_leaves_the_far_corner_dark():
    surface = _drawn("b", 0.0, (200, 200, 200))
    lit = surface.get_at((100, 84))[:3]
    far = surface.get_at((5, 150))[:3]
    assert sum(lit) > sum(far)
    assert lit[0] - far[0] > lit[2] - far[2]  # the light adds more red than blue


def test_look_a_has_no_window_glow_at_night():
    surface = _drawn("a", 0.0, (200, 200, 200))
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
        _Box(pygame.Rect(12 * i, 20, 8, 10)) for i in range(49)
    ]  # a full 7x7 board
    clock = DayNight("b", 100.0, boxes)
    clock.paused = True
    clock.time = 0.5
    surface = pygame.Surface((600, 160))
    surface.fill((90, 90, 90))
    clock.draw(surface)
    assert clock._light_map is None
    clock.time = 0.0
    clock.draw(surface)
    last = boxes[-1].rect
    assert surface.get_at((last.centerx, last.y + 4)) != surface.get_at(
        (last.centerx, 120)
    )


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


def _shown(time: float, base=(72, 218, 233)) -> tuple[int, int, int]:
    """The sky as it shows in look A: the paint with the overlay laid over it."""
    paint = day_night.sky_color_at(time, base)
    color, strength = day_night.overlay_at(time)
    return tuple(round(p * (1 - strength) + c * strength) for p, c in zip(paint, color))


def test_the_sky_is_the_base_color_by_day_and_very_dark_blue_at_deep_night():
    assert day_night.sky_color_at(0.5, (72, 218, 233)) == (72, 218, 233)
    night = _shown(0.0)
    assert all(abs(a - b) <= 2 for a, b in zip(night, day_night.NIGHT_SKY))
    assert max(night) < 40 and night[2] > night[0]


def test_the_sky_blends_between_day_and_night_without_jumps():
    previous = _shown(0.0)
    for i in range(1, 1001):
        shown = _shown(i / 1000)
        assert all(abs(a - b) < 14 for a, b in zip(shown, previous))
        previous = shown


def test_window_light_fades_in_smoothly_with_no_step():
    boxes = [_Box(pygame.Rect(80, 60, 40, 60))]
    values = []
    for i in range(0, 60):
        clock = DayNight("b", 100.0, boxes)
        clock.paused = True
        clock.time = 0.74 + i * 0.0015  # across dusk
        surface = pygame.Surface((200, 160))
        surface.fill((200, 200, 200))
        clock.draw(surface)
        values.append(surface.get_at((100, 84))[0])
    # The light changes by small steps only: nothing jumps in at a threshold.
    assert all(abs(b - a) <= 6 for a, b in zip(values, values[1:]))
