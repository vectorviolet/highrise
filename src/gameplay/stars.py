"""Twinkling stars of the day and night prototype (issue #88), drawn in code (no assets).

They fade in over dusk and out over dawn with the day's time (none by day), sit in the sky layer
under the sun, the clouds, the board and the moon, and are tinted by the night like the rest of
the scene. Positions come from a fixed seed and are fractions of the window, so they never
reshuffle and a resize only moves them with it. Each star twinkles with its own phase, speed and
depth in real time (so they also move while the clock is paused); a few sparkle brighter now and
then.
"""

import math
import random
from dataclasses import dataclass
from typing import Protocol

import pygame

from gameplay.day_night import glow_at

SEED = 88
MAX_STARS = 120
# Stars per pixel: about 100 at 1920x1080.
DENSITY = 100 / (1920 * 1080)
MIN_STARS = 20
# Stars stay above the HUD bar (a fraction of the window height).
SKY_BOTTOM = 0.86
# The glow strength (see day_night.glow_at) at which stars start to show and are fully shown.
FADE_START = 0.3
FADE_FULL = 0.9

CORE_COLOR = (255, 250, 225)
GLOW_ALPHA = 120
# (kind, radius as a fraction of the window height, chance): mostly tiny; the big ones sparkle.
KINDS = (
    ("tiny", 0.0019, 0.72),
    ("small", 0.0032, 0.22),
    ("big", 0.0058, 0.06),
)
SPARKLE_CHANCE = 0.12  # of all stars, besides the big ones
SPARKLE_SECONDS = 0.9


@dataclass(frozen=True)
class Star:
    x: float  # fractions of the window width and height
    y: float
    kind: str
    phase: float  # 0..1 of a twinkle cycle
    speed: float  # cycles per second
    depth: float  # how far the twinkle dims the star, 0..1
    sparkles: bool
    sparkle_period: float  # seconds between bright sparkles
    sparkle_offset: float


def strength_at_glow(glow: float) -> float:
    """How visible the stars are (0..1) for a window glow strength (the night strength)."""
    return min(1.0, max(0.0, (glow - FADE_START) / (FADE_FULL - FADE_START)))


def count_for(size: tuple[int, int]) -> int:
    """How many stars a window of `size` shows (the first ones of the fixed list)."""
    return min(MAX_STARS, max(MIN_STARS, round(DENSITY * size[0] * size[1])))


def make_stars(seed: int = SEED) -> list[Star]:
    """The fixed list of stars for `seed`; always the same."""
    rng = random.Random(seed)
    stars = []
    for _ in range(MAX_STARS):
        pick = rng.random()
        kind = KINDS[-1][0]
        total = 0.0
        for name, _radius, chance in KINDS:
            total += chance
            if pick < total:
                kind = name
                break
        stars.append(
            Star(
                x=rng.random(),
                y=rng.random() * SKY_BOTTOM,
                kind=kind,
                phase=rng.random(),
                speed=rng.uniform(0.15, 0.45),
                depth=rng.uniform(0.25, 0.6),
                sparkles=kind == "big" or rng.random() < SPARKLE_CHANCE,
                sparkle_period=rng.uniform(6.0, 14.0),
                sparkle_offset=rng.uniform(0.0, 14.0),
            )
        )
    return stars


def brightness(star: Star, seconds: float) -> float:
    """The star's brightness (0..1) at `seconds` of real time: a slow sine pulse, plus a brief
    brighter sparkle now and then for the stars that sparkle."""
    wave = 0.5 + 0.5 * math.sin(2 * math.pi * (star.phase + star.speed * seconds))
    value = 1 - star.depth + star.depth * wave
    if star.sparkles:
        into = ((seconds + star.sparkle_offset) % star.sparkle_period) / SPARKLE_SECONDS
        if into < 1:
            value += (1 - value) * math.sin(math.pi * into) ** 2
    return min(1.0, max(0.0, value))


def _radius(kind: str, height: int) -> int:
    fraction = next(radius for name, radius, _chance in KINDS if name == kind)
    return max(1, round(fraction * height))


def _sprite(kind: str, radius: int) -> pygame.Surface:
    """A bright core with a soft glow; the big stars add a four-point sparkle."""
    reach = radius * (8 if kind == "big" else 3)
    size = reach * 2 + 1
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    center = (reach, reach)
    for ring in range(radius * 3, radius, -1):
        fade = (1 - (ring - radius) / (radius * 2)) ** 2
        pygame.draw.circle(
            surface, (*CORE_COLOR, round(GLOW_ALPHA * fade)), center, ring
        )
    if kind == "big":
        thin = max(1, radius // 3)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            tip = (reach + dx * (reach - 1), reach + dy * (reach - 1))
            side = (thin * abs(dy), thin * abs(dx))
            pygame.draw.polygon(
                surface,
                (*CORE_COLOR, 230),
                [
                    (center[0] + side[0], center[1] + side[1]),
                    tip,
                    (center[0] - side[0], center[1] - side[1]),
                ],
            )
    pygame.draw.circle(surface, CORE_COLOR, center, radius)
    return surface


class _Clock(Protocol):
    time: float

    def advance(self, now_ms: int) -> None: ...


class Stars:
    """A panel object: the stars, drawn in the sky layer."""

    def __init__(self, clock: _Clock) -> None:
        self.clock = clock
        self.stars = make_stars()
        self._cache: dict[tuple[str, int], pygame.Surface] = {}

    def draw(self, surface: pygame.Surface) -> None:
        ticks = pygame.time.get_ticks()
        # Drawn first in the frame: moves the clock like the sun does (advancing again in the
        # same frame changes nothing).
        self.clock.advance(ticks)
        strength = strength_at_glow(glow_at(self.clock.time))
        if strength <= 0:
            return
        width, height = surface.get_size()
        seconds = ticks / 1000
        for star in self.stars[: count_for((width, height))]:
            sprite = self._get(star.kind, _radius(star.kind, height))
            sprite.set_alpha(round(255 * strength * brightness(star, seconds)))
            surface.blit(
                sprite,
                sprite.get_rect(center=(round(star.x * width), round(star.y * height))),
            )

    def _get(self, kind: str, radius: int) -> pygame.Surface:
        key = (kind, radius)
        if key not in self._cache:
            self._cache[key] = _sprite(kind, radius)
        return self._cache[key]
