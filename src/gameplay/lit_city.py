"""Look B of the day and night prototype (issue #88): a lit city at night.

Two parts, both only for buildings (not boosters):
- warm light on the ground around every building's base: a soft isometric ellipse in the light
  map (drawn at a quarter of the resolution), kept to the board's tiles, and not over any
  building's body, so the sky and the walls get none;
- lit window panes: the pane pixels of the building's window pieces (`sprites.window_panes`),
  drawn after the tint so they are bright. About one pane in five is dark, picked from a seed per
  building so it never flickers. A window a building in front covers stays covered.

Prototype code, like day_night.py: throw away or extend once the owner has picked a look.
"""

import math
import random
from functools import cache
from collections.abc import Callable, Sequence
from typing import Protocol

import pygame

from gameplay.buildings import sprites

LIGHT_COLOR = (255, 196, 110)  # the ground light
WINDOW_COLOR = (255, 210, 122)  # a lit pane (each pane varies a little)
DARK_SHARE = 0.2  # about this share of a building's panes is dark
# The pool of light on the ground: a half-width in pixels at the full resolution, and the
# height of the ellipse as a share of its width (an isometric tile is twice as wide as high).
POOL_RADIUS = 96
POOL_RATIO = 0.5
# Where the pool sits under a building: this far above its bottom edge (the middle of its tile),
# and how far it moves toward its windows' side (a share of how far off-center they are).
POOL_LIFT = 8
POOL_SHIFT = 0.6


class LitBuilding(Protocol):
    """What the lights need of a building (read-only, so `Building` fits)."""

    @property
    def rect(self) -> pygame.Rect: ...

    @property
    def age(self) -> str: ...

    @property
    def level(self) -> int: ...

    @property
    def door_side(self) -> str: ...

    @property
    def is_booster(self) -> bool: ...


Key = tuple[str, int, str, bool]


def falloff(distance: float, radius: float) -> float:
    """A light's strength at `distance` from its center: 1 in the middle, 0 at `radius`."""
    if radius <= 0 or distance >= radius:
        return 0.0
    return (1 - distance / radius) ** 1.5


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


def lit_pattern(seed: int, count: int) -> tuple[bool, ...]:
    """Which of a building's `count` panes are lit: about DARK_SHARE of them are dark, chosen
    from `seed` alone (so always the same), and never all of them."""
    rng = random.Random(seed * 7919 + count)
    lit = [rng.random() >= DARK_SHARE for _ in range(count)]
    if count and not any(lit):
        lit[rng.randrange(count)] = True
    return tuple(lit)


def pane_color(seed: int, index: int) -> tuple[int, int, int]:
    """A lit pane's color: the window color, a little warmer or paler pane by pane."""
    rng = random.Random(seed * 104729 + index)
    return (255, 200 + round(rng.random() * 20), 105 + round(rng.random() * 35))


def key_of(building: LitBuilding) -> Key:
    return (building.age, building.level, building.door_side, building.is_booster)


@cache
def pool_shift(key: Key) -> float:
    """How far (pixels, full resolution) the building's pool moves toward its windows: a share
    of how far the windows' middle is from the sprite's middle. 0 without windows."""
    panes = sprites.window_panes(*key)
    if not panes:
        return 0.0
    width = sprites.game_sprite(*key).get_width()
    middle = sum(mask.get_bounding_rects()[0].centerx for mask in panes) / len(panes)
    return (middle - width / 2) * POOL_SHIFT


class CityLights:
    """The ground light and the lit windows of the buildings (`buildings` is the board's list,
    in the order they are drawn). `ground` returns the board's tile outlines (polygons in
    window pixels); without it the pools are not kept to the board."""

    def __init__(
        self,
        buildings: Sequence[LitBuilding],
        ground: Callable[[], list[list[tuple[float, float]]]] | None = None,
    ) -> None:
        self.buildings = buildings
        self.ground = ground
        self._serials: dict[int, tuple[LitBuilding, int]] = {}
        self._next_serial = 0
        self._pools: dict[int, pygame.Surface] = {}
        self._board: tuple[tuple, pygame.Surface] | None = None
        self._silhouettes: dict[Key, pygame.Surface] = {}
        self._patches: dict[Key, pygame.Surface] = {}
        self._patch_ambient: tuple[int, int, int] | None = None
        self._inverse: dict[Key, pygame.Surface] = {}
        self._visible: dict[int, tuple[tuple, pygame.Surface]] = {}

    def serial(self, building: LitBuilding) -> int:
        """A number for this building, handed out in the order buildings are first seen (so a
        run is repeatable), kept for as long as the building lives."""
        known = self._serials.get(id(building))
        if known is not None and known[0] is building:
            return known[1]
        self._serials[id(building)] = (building, self._next_serial)
        self._next_serial += 1
        return self._next_serial - 1

    def _forget_gone(self) -> None:
        alive = {id(building) for building in self.buildings}
        for key in [key for key in self._serials if key not in alive]:
            del self._serials[key]
            self._visible.pop(key, None)

    # -- ground light ---------------------------------------------------------------

    def _pool(self, radius: int) -> pygame.Surface:
        if radius not in self._pools:
            disc = light_surface(radius)
            size = (radius * 2 + 1, max(1, round((radius * 2 + 1) * POOL_RATIO)))
            self._pools[radius] = pygame.transform.smoothscale(disc, size)
        return self._pools[radius]

    def _board_mask(self, size: tuple[int, int], scale: int) -> pygame.Surface | None:
        if self.ground is None:
            return None
        polygons = self.ground()
        key = (size, len(polygons), polygons[0][0] if polygons else None)
        if self._board is None or self._board[0] != key:
            mask = pygame.Surface(size)
            for polygon in polygons:
                pygame.draw.polygon(
                    mask, (255, 255, 255), [(x / scale, y / scale) for x, y in polygon]
                )
            self._board = (key, mask)
        return self._board[1]

    def _solid(self, key: Key) -> pygame.Surface:
        """The sprite's silhouette: opaque white inside, transparent outside."""
        if key not in self._silhouettes:
            solid = pygame.mask.from_surface(sprites.game_sprite(*key), 127)
            self._silhouettes[key] = solid.to_surface(
                setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0)
            )
        return self._silhouettes[key]

    def draw_ground(self, lights: pygame.Surface, scale: int) -> None:
        """Adds every building's pool to `lights` (black, `scale` times smaller than the
        window), at full strength, then keeps it to the board's tiles."""
        pool = self._pool(POOL_RADIUS // scale)
        for building in self.buildings:
            if building.is_booster:
                continue
            rect = building.rect
            shift = pool_shift(key_of(building))
            center = (
                round((rect.centerx + shift) / scale),
                round((rect.bottom - POOL_LIFT) / scale),
            )
            lights.blit(
                pool, pool.get_rect(center=center), special_flags=pygame.BLEND_RGB_ADD
            )
        board = self._board_mask(lights.get_size(), scale)
        if board is not None:
            lights.blit(board, (0, 0), special_flags=pygame.BLEND_RGB_MULT)

    def flatten_bodies(
        self, light: pygame.Surface, ambient: tuple[int, int, int]
    ) -> None:
        """Puts the plain ambient light over every building's body in `light` (the light map at
        the window's size), so the ground light never washes the walls."""
        if (
            ambient != self._patch_ambient
        ):  # the patches are kept while the ambient holds
            self._patches.clear()
            self._patch_ambient = ambient
        for building in self.buildings:
            key = key_of(building)
            patch = self._patches.get(key)
            if patch is None:
                patch = self._solid(key).copy()
                patch.fill((*ambient, 255), special_flags=pygame.BLEND_RGBA_MULT)
                self._patches[key] = patch
            light.blit(patch, building.rect.topleft)

    # -- lit windows ----------------------------------------------------------------

    def _inverse_of(self, key: Key) -> pygame.Surface:
        """The sprite's silhouette, transparent inside and opaque white outside (to cut a
        building out of the windows of the buildings behind it)."""
        if key not in self._inverse:
            solid = pygame.mask.from_surface(sprites.game_sprite(*key), 127)
            self._inverse[key] = solid.to_surface(
                setcolor=(255, 255, 255, 0), unsetcolor=(255, 255, 255, 255)
            )
        return self._inverse[key]

    def _windows_of(self, index: int, building: LitBuilding) -> pygame.Surface | None:
        """The building's lit panes, minus what a building drawn after it covers; built again
        only when something about it changes."""
        key = key_of(building)
        panes = sprites.window_panes(*key)
        if not panes:
            return None
        pattern = lit_pattern(self.serial(building), len(panes))
        rect = building.rect
        covers = tuple(
            (other.rect.x - rect.x, other.rect.y - rect.y, key_of(other))
            for other in self.buildings[index + 1 :]
            if other.rect.colliderect(rect)
        )
        state = (key, pattern, covers)
        known = self._visible.get(id(building))
        if known is not None and known[0] == state:
            return known[1]
        surface = pygame.Surface(sprites.game_sprite(*key).get_size(), pygame.SRCALPHA)
        seed = self.serial(building)
        for number, (mask, lit) in enumerate(zip(panes, pattern)):
            if lit:
                mask.to_surface(
                    surface,
                    setcolor=(*pane_color(seed, number), 255),
                    unsetcolor=None,
                )
        for dx, dy, other_key in covers:
            surface.blit(
                self._inverse_of(other_key),
                (dx, dy),
                special_flags=pygame.BLEND_RGBA_MIN,
            )
        self._visible[id(building)] = (state, surface)
        return surface

    def draw_windows(self, surface: pygame.Surface, strength: float) -> None:
        """Draws every lit pane over `surface` with `strength` (0..1) opacity."""
        self._forget_gone()
        alpha = round(255 * strength)
        for index, building in enumerate(self.buildings):
            windows = self._windows_of(index, building)
            if windows is None:
                continue
            windows.set_alpha(alpha)
            surface.blit(windows, building.rect.topleft)
