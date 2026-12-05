"""Building sprites: finished images, loaded once per (age, level, booster).

The art lives in `assets/images/buildings/<age>/` (the layout is in config/buildings.yaml): one
game-size picture per level and per booster level, drawn as it is (no outline and no mirrored
side; the art has its own). `game_sprite` is the one drawn in the world, `panel_sprite` the one
the info panel shows. Both are cached, so nothing is built per frame.
"""

from functools import cache
import pygame
import yaml
from pygamine import ImagePath
from pygamine import load_image
from pygamine import resource_path

CONFIG_PATH = resource_path("config", "buildings.yaml")  # from any folder
SPRITE_FOLDER = "buildings"


@cache
def _config() -> dict:
    with open(CONFIG_PATH, encoding="utf-8") as file:
        return yaml.safe_load(file)


def age_names() -> tuple[str, ...]:
    """The ages in order (age number N is entry N)."""
    return tuple(_config()["ages"])


def level_count(booster: bool = False) -> int:
    """How many levels there are sprites for (the building ladder, or the booster's)."""
    return _config()["booster_levels" if booster else "levels"]


def checked_max_level(max_level: int) -> int:
    """`max_level` itself, if there is a sprite for every level up to it."""
    if max_level > level_count():
        raise ValueError(
            f"max_building_level {max_level} is more than the {level_count()} levels "
            f"in config/buildings.yaml"
        )
    return max_level


def sprite_name(level: int, booster: bool = False) -> str:
    """The file name (without extension) of a level's sprite in its age folder."""
    assert 1 <= level <= level_count(booster), (level, booster)
    return f"booster{level}" if booster else f"{level:02d}"


def sprite_path(age: str, level: int, booster: bool = False) -> ImagePath:
    assert age in age_names(), age
    return ImagePath(sprite_name(level, booster), f"{SPRITE_FOLDER}/{age}")


@cache
def game_sprite(age: str, level: int, booster: bool = False) -> pygame.Surface:
    """The sprite at its size in the world."""
    return load_image(sprite_path(age, level, booster))


@cache
def tallest_world_height() -> int:
    """The height of the tallest sprite in the world, over every age and level (boosters too)."""
    return max(
        game_sprite(age, level, booster).get_height()
        for booster in (False, True)
        for age in age_names()
        for level in range(1, level_count(booster) + 1)
    )


@cache
def widest_world_width() -> int:
    """The width of the widest sprite in the world, over every age and level (boosters too)."""
    return max(
        game_sprite(age, level, booster).get_width()
        for booster in (False, True)
        for age in age_names()
        for level in range(1, level_count(booster) + 1)
    )


@cache
def panel_sprite(
    age: str, level: int, box: tuple[int, int], booster: bool = False
) -> pygame.Surface:
    """The building as the info panel shows it: the board's own sprite, enlarged by one factor
    for every level (the tallest and the widest sprite just fit the box, so level growth shows
    like on the board), on a transparent surface of the box's size, centered, its roof tip at the
    top (every building hangs from the same line)."""
    sprite = game_sprite(age, level, booster)
    factor = min(box[1] / tallest_world_height(), box[0] / widest_world_width())
    size = (round(sprite.get_width() * factor), round(sprite.get_height() * factor))
    if size != sprite.get_size():
        # Scaled from the board's sprite by one factor; smooth, since the art is painted.
        sprite = pygame.transform.smoothscale(sprite, size)
    result = pygame.Surface(box, pygame.SRCALPHA)
    result.blit(sprite, ((box[0] - size[0]) // 2, 0))
    return result
