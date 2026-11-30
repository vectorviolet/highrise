"""Day and night cycle PROTOTYPE (issue #88): a time of day drives a color curve that
tints the board (sky, clouds, tiles, buildings; never the HUD) and, in look B, lights windows.

Dev only and off by default. Switched on by the environment (see `from_env`):

    HIGHRISE_DAYNIGHT=a   tint only (look A)
    HIGHRISE_DAYNIGHT=b   tint plus window glow at night (look B)
    HIGHRISE_DAYNIGHT_SECONDS=240   real seconds per full day (default 240)

Keys while it is on, on the game panel: F6 pause or resume, F7 and F8 step the time back or
forward by an eighth of a day, F9 switch between the looks. Nothing here is saved or has any
effect on play. Throw it away or extend it once the owner has picked a look.
"""

import math
from collections.abc import Mapping, Sequence
from typing import Protocol

import pygame

ENV_LOOK = "HIGHRISE_DAYNIGHT"
ENV_SECONDS = "HIGHRISE_DAYNIGHT_SECONDS"
DEFAULT_DAY_SECONDS = 240.0
LOOKS = ("a", "b")
# Time of day is a fraction of a day: 0 is midnight, 0.25 dawn, 0.5 noon, 0.75 dusk.
START_TIME = 0.25
STEP = 1 / 8
# The clock only advances while the board is drawn: after a menu, the time spent away is dropped
# (a frame never moves it by more than this).
MAX_STEP_MS = 100

Color = tuple[int, int, int]

# (time, overlay color, overlay strength 0..1, window glow 0..1). The overlay is laid over the
# scene with that opacity, so the sky keeps a sane hue (a multiply turns cyan green at dusk).
# The curve wraps around: the last key (1.0) repeats the first. Gentle on purpose: buildings
# stay readable at night.
KEYS: tuple[tuple[float, Color, float, float], ...] = (
    (0.00, (20, 30, 72), 0.50, 1.0),  # midnight: dark navy
    (0.20, (25, 35, 80), 0.45, 0.8),
    (0.25, (255, 170, 120), 0.28, 0.3),  # dawn: warm
    (0.33, (255, 200, 150), 0.10, 0.0),
    (0.42, (255, 255, 255), 0.0, 0.0),  # day: clear
    (0.58, (255, 255, 255), 0.0, 0.0),
    (0.67, (255, 200, 140), 0.10, 0.0),
    (0.75, (255, 120, 50), 0.30, 0.4),  # dusk: orange
    (0.83, (60, 40, 110), 0.40, 0.9),
    (1.00, (20, 30, 72), 0.50, 1.0),
)
# Look B multiplies a darker ambient light map on top; its window lights bring the windows back.
AMBIENT_DARKEN = 0.45
LIGHT_COLOR: Color = (255, 196, 110)
LIGHT_MAP_SCALE = 4  # the light map is this much smaller than the scene
# The night strength (see `night_at`) starts at this window glow and is full at the second.
NIGHT_FADE_START = 0.3
NIGHT_FADE_FULL = 0.9
# The sky at the deepest night, as it shows after the night overlay (look A): very dark blue.
NIGHT_SKY: Color = (10, 15, 36)


def _lerp(a: float, b: float, amount: float) -> float:
    return a + (b - a) * amount


def _smooth(amount: float) -> float:
    return amount * amount * (3 - 2 * amount)


def _blend(a: Color, b: Color, amount: float) -> Color:
    return (
        round(_lerp(a[0], b[0], amount)),
        round(_lerp(a[1], b[1], amount)),
        round(_lerp(a[2], b[2], amount)),
    )


def _segment(time: float) -> tuple[int, float]:
    """The key before `time` (wrapped into [0, 1)) and how far it is toward the next one."""
    time %= 1.0
    for index in range(len(KEYS) - 1):
        start, end = KEYS[index][0], KEYS[index + 1][0]
        if start <= time <= end:
            return index, (time - start) / (end - start)
    raise AssertionError("KEYS covers 0..1")


def overlay_at(time: float) -> tuple[Color, float]:
    """The overlay color and its opacity (0..1) at `time` of day."""
    index, amount = _segment(time)
    smooth = _smooth(amount)
    return (
        _blend(KEYS[index][1], KEYS[index + 1][1], smooth),
        _lerp(KEYS[index][2], KEYS[index + 1][2], smooth),
    )


def glow_at(time: float) -> float:
    """How strongly windows glow at `time` of day (0 by day, 1 at night)."""
    index, amount = _segment(time)
    return _lerp(KEYS[index][3], KEYS[index + 1][3], _smooth(amount))


def ambient_at(time: float) -> Color:
    """Look B's base of the light map: white by day, darker and bluer the stronger the glow."""
    glow = glow_at(time)
    level = 255 * (1 - AMBIENT_DARKEN * glow)
    return (
        round(level * (1 - 0.1 * glow)),
        round(level * (1 - 0.05 * glow)),
        round(min(255, level * (1 + 0.1 * glow))),
    )


def night_at(time: float) -> float:
    """How night it is (0..1): 0 by day, rising over dusk, 1 at deep night, falling over dawn.
    The stars, the sky color and the clouds share this curve."""
    amount = (glow_at(time) - NIGHT_FADE_START) / (NIGHT_FADE_FULL - NIGHT_FADE_START)
    return min(1.0, max(0.0, amount))


def cloud_alpha_at(time: float) -> float:
    """The clouds' opacity (0..1): fully visible by day, gone at deep night."""
    return 1 - night_at(time)


def sky_color_at(time: float, base: Color) -> Color:
    """The sky color to paint under the overlay, so that it shows `base` by day and `NIGHT_SKY`
    at deep night (the overlay's own color and opacity are worked out of the paint)."""
    color, strength = KEYS[0][1], KEYS[0][2]
    deep = tuple(
        round(min(255, max(0, (NIGHT_SKY[i] - color[i] * strength) / (1 - strength))))
        for i in range(3)
    )
    return _blend(base, (deep[0], deep[1], deep[2]), night_at(time))


def falloff(distance: float, radius: float) -> float:
    """A light's strength at `distance` from its center: 1 in the middle, 0 at `radius`."""
    if radius <= 0 or distance >= radius:
        return 0.0
    return (1 - distance / radius) ** 2


def light_surface(radius: int) -> pygame.Surface:
    """A soft warm disc of `radius` pixels at full strength (black outside), for additive
    blending."""
    size = radius * 2 + 1
    surface = pygame.Surface((size, size))
    for y in range(size):
        for x in range(size):
            strength = falloff(math.hypot(x - radius, y - radius), radius)
            surface.set_at(
                (x, y),
                (
                    round(LIGHT_COLOR[0] * strength),
                    round(LIGHT_COLOR[1] * strength),
                    round(LIGHT_COLOR[2] * strength),
                ),
            )
    return surface


def parse_env(environ: Mapping[str, str]) -> tuple[str, float] | None:
    """(look, seconds per day) from the environment, None when the prototype is off.
    A wrong value is an error, not a silent default."""
    look = environ.get(ENV_LOOK, "").strip().lower()
    if look in ("", "off", "0"):
        return None
    if look not in LOOKS:
        raise ValueError(f"{ENV_LOOK} must be 'a' or 'b' (or unset), not {look!r}")
    raw = environ.get(ENV_SECONDS, "").strip()
    try:
        seconds = float(raw) if raw else DEFAULT_DAY_SECONDS
    except ValueError:
        raise ValueError(f"{ENV_SECONDS} must be a number, not {raw!r}") from None
    if not math.isfinite(seconds) or not seconds > 0:
        raise ValueError(
            f"{ENV_SECONDS} must be a positive, finite number, not {raw!r}"
        )
    return look, seconds


class _HasRect(Protocol):
    rect: pygame.Rect


class DayNight:
    """The clock and the drawing. A panel draws it (`draw`) over the world, under the HUD."""

    def __init__(
        self, look: str, day_seconds: float, buildings: Sequence[_HasRect]
    ) -> None:
        assert look in LOOKS
        self.look = look
        self.day_seconds = day_seconds
        self.buildings = buildings
        self.time = START_TIME
        self.paused = False
        self._last_ms: int | None = None
        self._cache: dict[int, pygame.Surface] = {}
        self._overlay: pygame.Surface | None = None
        self._light_map: pygame.Surface | None = None
        self._lights: pygame.Surface | None = None
        self._full: pygame.Surface | None = None

    @classmethod
    def from_env(
        cls, environ: Mapping[str, str], buildings: Sequence[_HasRect]
    ) -> "DayNight | None":
        parsed = parse_env(environ)
        return None if parsed is None else cls(parsed[0], parsed[1], buildings)

    def handle_event(
        self, event: pygame.event.Event, mouse_position: object = None
    ) -> None:
        """Called by the panel (its objects get every event and the mouse position)."""
        if event.type != pygame.KEYUP:
            return
        if event.key == pygame.K_F6:
            self.paused = not self.paused
        elif event.key == pygame.K_F7:
            self.time = (self.time - STEP) % 1.0
        elif event.key == pygame.K_F8:
            self.time = (self.time + STEP) % 1.0
        elif event.key == pygame.K_F9:
            self.look = LOOKS[(LOOKS.index(self.look) + 1) % len(LOOKS)]

    def advance(self, now_ms: int) -> None:
        """Moves the clock by the real time since the last call (nothing while paused, at most
        MAX_STEP_MS at once). Calling it again with the same time changes nothing."""
        if self._last_ms is not None and not self.paused:
            step_ms = min(max(now_ms - self._last_ms, 0), MAX_STEP_MS)
            self.time = (self.time + step_ms / 1000 / self.day_seconds) % 1
        self._last_ms = now_ms

    def draw(self, surface: pygame.Surface) -> None:
        self.advance(pygame.time.get_ticks())
        self._draw_overlay(surface)
        if self.look == "b":
            self._draw_lit(surface)

    def _draw_overlay(self, surface: pygame.Surface) -> None:
        color, strength = overlay_at(self.time)
        if strength <= 0:
            return
        if self._overlay is None or self._overlay.get_size() != surface.get_size():
            self._overlay = pygame.Surface(surface.get_size())
        self._overlay.fill(color)
        self._overlay.set_alpha(round(strength * 255))
        surface.blit(self._overlay, (0, 0))

    def _gradient(self, radius: int) -> pygame.Surface:
        if radius not in self._cache:
            self._cache[radius] = light_surface(radius)
        return self._cache[radius]

    def _draw_lit(self, surface: pygame.Surface) -> None:
        glow = glow_at(self.time)
        if glow <= 0:
            return  # by day the ambient is white and no window glows: nothing to draw
        size = surface.get_size()
        small = (size[0] // LIGHT_MAP_SCALE, size[1] // LIGHT_MAP_SCALE)
        if self._light_map is None or self._light_map.get_size() != small:
            self._light_map = pygame.Surface(small)
            self._lights = pygame.Surface(small)
        if self._full is None or self._full.get_size() != size:
            self._full = pygame.Surface(size)
        assert self._full is not None and self._lights is not None
        # The lights are added at full strength, then scaled by the glow in 256 steps (so they
        # fade in smoothly over dusk), then added to the ambient light.
        self._lights.fill((0, 0, 0))
        for building in self.buildings:
            rect = building.rect
            radius = max(rect.width, rect.height) * 3 // 5 // LIGHT_MAP_SCALE
            light = self._gradient(max(radius, 4))
            center = (
                rect.centerx // LIGHT_MAP_SCALE,
                (rect.top + rect.height * 2 // 5) // LIGHT_MAP_SCALE,
            )
            self._lights.blit(
                light, light.get_rect(center=center), special_flags=pygame.BLEND_RGB_ADD
            )
        level = round(255 * glow)
        self._lights.fill((level, level, level), special_flags=pygame.BLEND_MULT)
        self._light_map.fill(ambient_at(self.time))
        self._light_map.blit(self._lights, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        pygame.transform.smoothscale(self._light_map, size, self._full)
        surface.blit(self._full, (0, 0), special_flags=pygame.BLEND_MULT)
