"""Sun and moon of the day and night prototype (issue #88), drawn in code (no assets).

Both follow the day's time (0 = midnight, 0.25 dawn, 0.5 noon, 0.75 dusk): the sun crosses the
sky from the left edge at dawn to the right edge at dusk, the moon does the same from dusk to
dawn. The arc runs across the canvas, and up and down in pixels of the authored 1080 high layout
(the board is drawn at fixed pixels of the authored 1920x1080 layout, not scaled or centered with
the canvas, so the arc's top stays over the board's middle and its height never follows the canvas
height). The moon's arc is the sun's raised by MOON_RAISE (see `body_position`). The sun is drawn in the sky layer, under the
clouds and the board, so the day and night tint covers it like the rest of the scene. The moon is
drawn after the tint (and the light map), so the night does not dim it; that puts it over the
clouds, but its disc stays clear of every tower, and its glow of every tower that is not selected
(a selected one may touch the glow's faintest edge), and it stays above the board
(tests/test_sky_bodies.py checks it), and it is drawn before the HUD.
"""

import math
from typing import Protocol

import pygame
from pygamine import SpriteRenderer2D

from gameplay.day_night import (
    Color,
    cloud_alpha_at,
    sky_ease,
    sky_paint_at,
    sky_weight_at,
)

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
# The moon's whole path is this many pixels (of the authored 1080 layout) higher than the sun's,
# same shape and timing: at the top of the sun's arc the moon's glow touched the spire of a level 11
# tower on the back corner tile. 40 px still left 6 px of glow on a tower; 60 px would cut more of
# the glow off the top of the screen.
MOON_RAISE = 50
SUN_RADIUS = 0.05
MOON_RADIUS = 0.04
MOON_GLOW_FACTOR = 2.2  # the glow reaches this many radii from the center
WARMTH_LEVELS = (
    6  # sun surfaces cached; the sun blends between neighbors, so no steps show
)
FADE_STEPS = 64  # the blend between two levels is redone every 1/this of the way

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
    """The sun's center at `progress` `value` on a canvas of `size` (the moon's is `body_position`):
    across the canvas (a canvas is as wide as the authored layout or wider; the top of the arc
    stays over the authored layout's middle, where the board is, on a wider one too), and up and
    down in pixels of the authored layout."""
    return (
        AUTHORED_WIDTH / 2 + (value - 0.5) * size[0],
        AUTHORED_HEIGHT * (HORIZON - (HORIZON - PEAK) * elevation(value)),
    )


def body_position(
    which: str, value: float, size: tuple[int, int]
) -> tuple[float, float]:
    """Where `which` (SUN or MOON) is drawn at `progress` `value` on a canvas of `size`: the
    sun's `position`, the moon's raised by MOON_RAISE. The one place the game and the tests get a
    body's position from."""
    x, y = position(value, size)
    return (x, y - MOON_RAISE) if which == MOON else (x, y)


def sun_warmth(value: float) -> float:
    """0 high in the sky, 1 on the horizon."""
    return 1 - elevation(value)


def warmth_blend(warmth: float) -> tuple[int, int, float]:
    """The two neighboring cached sun levels a `warmth` (0..1) falls between and how far it is
    toward the second (0..1), so the sun can be blended smoothly instead of jumping."""
    position = min(max(warmth, 0.0), 1.0) * (WARMTH_LEVELS - 1)
    lower = min(int(position), WARMTH_LEVELS - 1)
    return lower, min(lower + 1, WARMTH_LEVELS - 1), position - lower


def level_warmth(level: int) -> float:
    return level / (WARMTH_LEVELS - 1)


def sun_color(warmth: float) -> tuple[int, int, int]:
    """The sun's color: pale yellow high in the sky, orange on the horizon."""
    return (
        round(SUN_HIGH[0] + (SUN_LOW[0] - SUN_HIGH[0]) * warmth),
        round(SUN_HIGH[1] + (SUN_LOW[1] - SUN_HIGH[1]) * warmth),
        round(SUN_HIGH[2] + (SUN_LOW[2] - SUN_HIGH[2]) * warmth),
    )


def sun_glow_radius(radius: int, warmth: float) -> int:
    """The glow reaches this far from the center: bigger near the horizon."""
    return round(radius * (1.8 + 1.2 * warmth))


def sun_glow_strength(warmth: float) -> int:
    """The glow's opacity (0..255) next to the disc: stronger near the horizon."""
    return 120 + round(60 * warmth)


def _glow_disc(
    radius: int,
    glow_radius: int,
    color: tuple[int, int, int],
    strength: int,
    reach: int | None = None,
) -> pygame.Surface:
    """A soft glow (rings fading outward) around an opaque flat disc, centered on a surface
    `reach` pixels from the middle to the edge (the glow's own radius by default). Everything
    outside the glow is transparent but already `color`, so two of these blend (see
    `blend_levels`) without a dark fringe."""
    reach = glow_radius if reach is None else reach
    size = reach * 2 + 1
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    surface.fill((*color, 0))
    center = (reach, reach)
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
        self._sun_blend: tuple[tuple, pygame.Surface] | None = None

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
        x, y = body_position(self.which, value, size)
        surface.blit(body, body.get_rect(center=(round(x), round(y))))

    def _sun_level(self, level: int) -> pygame.Surface:
        """The sun at a warmth level, on a surface big enough for the biggest glow (so levels
        can be blended)."""
        radius = round(SUN_RADIUS * AUTHORED_HEIGHT)
        key = ("sun", radius, level)
        if key not in self._cache:
            warmth = level_warmth(level)
            self._cache[key] = _glow_disc(
                radius,
                sun_glow_radius(radius, warmth),
                sun_color(warmth),
                sun_glow_strength(warmth),
                reach=sun_glow_radius(radius, 1.0),
            )
        return self._cache[key]

    def _sun(self, value: float) -> pygame.Surface:
        """The sun for this point on its arc: its two neighboring cached levels blended in
        proportion (the color, the glow's size and its opacity all change continuously). The
        blend is rebuilt only when the proportion moves by 1/FADE_STEPS."""
        lower, upper, fraction = warmth_blend(sun_warmth(value))
        step = round(fraction * FADE_STEPS)
        key = (lower, upper, step)
        if self._sun_blend is None or self._sun_blend[0] != key:
            weight = step / FADE_STEPS
            blended = self._sun_level(lower).copy()
            blended.fill(
                (round(255 * (1 - weight)),) * 4, special_flags=pygame.BLEND_RGBA_MULT
            )
            other = self._sun_level(upper).copy()
            other.fill((round(255 * weight),) * 4, special_flags=pygame.BLEND_RGBA_MULT)
            blended.blit(other, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)
            self._sun_blend = (key, blended)
        return self._sun_blend[1]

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


SKY_ROW_HEIGHT = (
    2  # the gradient is painted in bands this high (a band differs by under a
)
# color level from the next, so nothing shows)


class SkyFill:
    """A panel object: paints the sky as a vertical gradient from the zenith (the top of the
    screen) to the horizon (the sun's horizon line, HORIZON of the authored height, and
    everything below it); the board keeps its own tint. It is painted under the overlay, so the
    colors are worked out to show the sky colors wanted at that time (see `sky_paint_at`). Each
    frame it is a handful of band fills (no per-pixel work), and the colors move continuously
    with the clock, so nothing steps."""

    def __init__(self, clock: _Clock, base: Color) -> None:
        self.clock = clock
        self.base = base
        self._ease = [
            sky_ease(y / (HORIZON * AUTHORED_HEIGHT))
            for y in range(0, round(HORIZON * AUTHORED_HEIGHT), SKY_ROW_HEIGHT)
        ]

    def draw(self, surface: pygame.Surface) -> None:
        self.clock.advance(pygame.time.get_ticks())
        if sky_weight_at(self.clock.time) <= 0:
            return
        zenith, horizon = sky_paint_at(self.clock.time, self.base)
        width, height = surface.get_size()
        for row, ease in enumerate(self._ease):
            color = (
                round(zenith[0] + (horizon[0] - zenith[0]) * ease),
                round(zenith[1] + (horizon[1] - zenith[1]) * ease),
                round(zenith[2] + (horizon[2] - zenith[2]) * ease),
            )
            surface.fill(color, (0, row * SKY_ROW_HEIGHT, width, SKY_ROW_HEIGHT))
        line = len(self._ease) * SKY_ROW_HEIGHT
        surface.fill(horizon, (0, line, width, height - line))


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
