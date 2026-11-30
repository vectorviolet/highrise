"""Sun and moon of the day and night prototype (issue #88), drawn in code (no assets).

Both follow the day's time (0 = midnight, 0.25 dawn, 0.5 noon, 0.75 dusk): the sun crosses the
sky from the left edge at dawn to the right edge at dusk, the moon does the same from dusk to
dawn. The arc runs across the canvas, and up and down in pixels of the authored 1080 high layout
(the board is drawn at fixed pixels of the authored 1920x1080 layout, not scaled or centered with
the canvas, so the arc's top stays over the board's middle and its height never follows the canvas
height). The sun is drawn in the sky layer, under the
clouds and the board, so the day and night tint covers it like the rest of the scene. The moon is
drawn after the tint (and the light map), so the night does not dim it; that puts it over the
clouds, but its arc stays above the board (tests/test_sky_bodies.py checks it), and it is drawn
before the HUD.
"""

import math
from typing import Protocol

import pygame
from pygamine import SpriteRenderer2D

from gameplay.day_night import Color, cloud_alpha_at, night_at, sky_color_at

SUN_RISE = 0.25
MOON_RISE = 0.75
HALF_DAY = 0.5  # each body is up for half a day
# A body is drawn while its progress (0 at the left edge, 1 at the right) is in this range, so it
# slides in and out past the edges.
MIN_PROGRESS = -0.15
MAX_PROGRESS = 1.15
# The board is drawn at fixed pixels of the authored 1080 high layout, whatever the canvas
# height, so the arc and the sizes are fractions of this height, not of the canvas (a taller
# canvas would push the moon down into the buildings). Across it is the canvas width.
AUTHORED_HEIGHT = 1080
AUTHORED_WIDTH = 1920
HORIZON = 0.46  # where a body is at the left and right edges
PEAK = 0.13  # where it is at the top of its arc (the HUD bar is at the bottom)
SUN_RADIUS = 0.05
MOON_RADIUS = 0.04
MOON_GLOW_FACTOR = 2.2  # the glow reaches this many radii from the center
WARMTH_LEVELS = 6  # sun colors the cached surfaces are quantized to

SUN_LOW = (255, 150, 70)  # near the horizon
SUN_HIGH = (255, 232, 140)  # high in the sky
MOON_COLOR = (240, 240, 228)
MOON_SHADE = (214, 216, 210)
MOON_GLOW = (190, 205, 255)


def progress(time: float, rise: float) -> float | None:
    """How far across the sky a body that rises at `rise` is at `time` of day: 0 at the left
    edge, 1 at the right edge, outside 0..1 just before it rises and just after it sets; None
    when it is far below the horizon."""
    behind = (time - rise) % 1.0
    if behind > 1 - (-MIN_PROGRESS * HALF_DAY):  # a little before the rise
        behind -= 1.0
    value = behind / HALF_DAY
    return value if MIN_PROGRESS <= value <= MAX_PROGRESS else None


def elevation(value: float) -> float:
    """0 on the horizon, 1 at the top of the arc, 0 outside the arc."""
    return max(0.0, math.sin(math.pi * value))


def position(value: float, size: tuple[int, int]) -> tuple[float, float]:
    """The body's center at `progress` `value` on a canvas of `size`: across the canvas (a
    canvas is as wide as the authored layout or wider; the top of the arc stays over the
    authored layout's middle, where the board is, on a wider one too), and up and down in pixels
    of the authored layout."""
    return (
        AUTHORED_WIDTH / 2 + (value - 0.5) * size[0],
        AUTHORED_HEIGHT * (HORIZON - (HORIZON - PEAK) * elevation(value)),
    )


def sun_warmth(value: float) -> float:
    """0 high in the sky, 1 on the horizon."""
    return 1 - elevation(value)


def _glow_disc(
    radius: int, glow_radius: int, color: tuple[int, int, int], strength: int
) -> pygame.Surface:
    """A soft glow (rings fading outward) around an opaque flat disc."""
    size = glow_radius * 2 + 1
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    center = (glow_radius, glow_radius)
    for ring in range(glow_radius, radius, -1):
        fade = (1 - (ring - radius) / (glow_radius - radius)) ** 2
        pygame.draw.circle(surface, (*color, round(strength * fade)), center, ring)
    pygame.draw.circle(surface, color, center, radius)
    return surface


class _Clock(Protocol):
    time: float

    def advance(self, now_ms: int) -> None: ...


SUN = "sun"
MOON = "moon"


class SkyBodies:
    """A panel object: draws the sun or the moon (`which`) on its arc."""

    def __init__(self, clock: _Clock, which: str) -> None:
        assert which in (SUN, MOON)
        self.clock = clock
        self.which = which
        self._cache: dict[tuple, pygame.Surface] = {}

    def draw(self, surface: pygame.Surface) -> None:
        # Whichever object draws first in a frame (the sky fill) moves the clock; the tint and the moon,
        # drawn later in the frame, find it already moved (advancing twice in a frame changes
        # nothing), so everything shows the same time.
        self.clock.advance(pygame.time.get_ticks())
        rise = SUN_RISE if self.which == SUN else MOON_RISE
        value = progress(self.clock.time, rise)
        if value is None:
            return
        size = surface.get_size()
        body = self._sun(value) if self.which == SUN else self._moon()
        x, y = position(value, size)
        surface.blit(body, body.get_rect(center=(round(x), round(y))))

    def _sun(self, value: float) -> pygame.Surface:
        level = round(sun_warmth(value) * (WARMTH_LEVELS - 1))
        radius = round(SUN_RADIUS * AUTHORED_HEIGHT)
        key = ("sun", radius, level)
        if key not in self._cache:
            warmth = level / (WARMTH_LEVELS - 1)
            color = (
                round(SUN_HIGH[0] + (SUN_LOW[0] - SUN_HIGH[0]) * warmth),
                round(SUN_HIGH[1] + (SUN_LOW[1] - SUN_HIGH[1]) * warmth),
                round(SUN_HIGH[2] + (SUN_LOW[2] - SUN_HIGH[2]) * warmth),
            )
            # Bigger and stronger near the horizon.
            glow = round(radius * (1.8 + 1.2 * warmth))
            self._cache[key] = _glow_disc(radius, glow, color, 120 + round(60 * warmth))
        return self._cache[key]

    def _moon(self) -> pygame.Surface:
        radius = round(MOON_RADIUS * AUTHORED_HEIGHT)
        key = ("moon", radius)
        if key not in self._cache:
            glow = round(radius * MOON_GLOW_FACTOR)
            moon = _glow_disc(radius, glow, MOON_GLOW, 120)
            center = (glow, glow)
            pygame.draw.circle(moon, MOON_COLOR, center, radius)
            for dx, dy, size in (
                (-0.35, -0.2, 0.22),
                (0.25, 0.1, 0.3),
                (-0.05, 0.45, 0.15),
            ):
                pygame.draw.circle(
                    moon,
                    MOON_SHADE,
                    (round(center[0] + dx * radius), round(center[1] + dy * radius)),
                    max(1, round(size * radius)),
                )
            self._cache[key] = moon
        return self._cache[key]


class SkyFill:
    """A panel object: paints the sky darker toward night (the board keeps its own tint). It is
    painted under the overlay, so the color is worked out to show NIGHT_SKY at deep night."""

    def __init__(self, clock: _Clock, base: Color) -> None:
        self.clock = clock
        self.base = base

    def draw(self, surface: pygame.Surface) -> None:
        self.clock.advance(pygame.time.get_ticks())
        if night_at(self.clock.time) > 0:
            surface.fill(sky_color_at(self.clock.time, self.base))


class CloudFade:
    """A panel object drawn just before the clouds: sets every cloud's opacity from the clock
    (fully visible by day, gone at deep night). It touches every cloud each frame, so clouds
    spawned in the dark are faded too."""

    def __init__(self, clock: _Clock, clouds) -> None:
        self.clock = clock
        self.clouds = clouds

    def draw(self, _surface: pygame.Surface) -> None:
        self.clock.advance(pygame.time.get_ticks())
        alpha = round(255 * cloud_alpha_at(self.clock.time))
        for cloud in self.clouds:
            cloud.require_component(SpriteRenderer2D).require_image().set_alpha(alpha)
