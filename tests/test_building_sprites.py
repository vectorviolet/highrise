"""Building sprites: the finished images under assets/images/buildings/<age>/."""

from pathlib import Path

import pygame
import pytest
import yaml

from gameplay.buildings import sprites
from gameplay.buildings.boosters import BoosterConfig
from gameplay.buildings.building import AGES, Building, Buildings
from gameplay.buildings.door_side import DOOR_SIDES, default_door_side
from gameplay.tiles.tile import Tile

ROOT = Path(__file__).resolve().parent.parent
SPRITES = ROOT / "assets" / "images" / "buildings"


def covered(surface: pygame.Surface) -> pygame.Rect:
    """The bounding box of the opaque pixels."""
    return (
        pygame.mask.from_surface(surface)
        .get_bounding_rects()[0]
        .unionall(pygame.mask.from_surface(surface).get_bounding_rects())
    )


def test_the_ages_are_the_four_cover_style_ones_in_order():
    assert AGES == ["wood", "brick", "modern", "glass"]
    assert sorted(p.name for p in SPRITES.iterdir()) == sorted(AGES)


def test_the_counts_in_the_config_match_the_settings():
    settings = yaml.safe_load(
        (ROOT / "config/settings.yaml").read_text(encoding="utf-8")
    )
    assert sprites.level_count() == settings["gameplay"]["max_building_level"] == 11
    assert sprites.level_count(booster=True) == len(settings["boosters"]["multipliers"])
    assert set(settings["boosters"]["price"]) == set(AGES)


def test_every_age_has_exactly_the_files_the_config_asks_for():
    expected = {f"{n:02d}.png" for n in range(1, sprites.level_count() + 1)}
    expected |= {f"booster{n}.png" for n in range(1, sprites.level_count(True) + 1)}
    expected.add("masks")
    for age in AGES:
        assert {p.name for p in (SPRITES / age).iterdir()} == expected, age
        masks = {p.name for p in (SPRITES / age / "masks").iterdir()}
        assert masks == {
            f"{n:02d}_mask.png" for n in range(1, sprites.level_count() + 1)
        }


@pytest.mark.parametrize("booster", [False, True])
def test_every_age_and_level_sprite_loads(assets, booster):
    for age in AGES:
        for level in range(1, sprites.level_count(booster) + 1):
            sprite = sprites.game_sprite(age, level, booster)
            assert sprite.get_width() > 0 and sprite.get_height() > 0, (age, level)
            assert covered(sprite).height > sprite.get_height() // 2, (age, level)


def test_every_level_mask_is_as_big_as_its_sprite(assets):
    for age in AGES:
        for level in range(1, sprites.level_count() + 1):
            mask = pygame.image.load(SPRITES / age / "masks" / f"{level:02d}_mask.png")
            assert mask.get_size() == sprites.game_sprite(age, level).get_size()


def test_checked_max_level_rejects_a_level_without_a_sprite():
    assert sprites.checked_max_level(sprites.level_count()) == sprites.level_count()
    with pytest.raises(ValueError, match="levels"):
        sprites.checked_max_level(sprites.level_count() + 1)


def test_a_level_outside_the_ladder_or_an_unknown_age_is_refused(assets):
    with pytest.raises(AssertionError):
        sprites.game_sprite("wood", sprites.level_count() + 1)
    with pytest.raises(AssertionError):
        sprites.game_sprite("wood", 0)
    with pytest.raises(AssertionError):
        sprites.game_sprite("rock", 1)


def test_buildings_grow_taller_with_every_level(assets):
    for age in AGES:
        heights = [
            sprites.game_sprite(age, n).get_height()
            for n in range(1, sprites.level_count() + 1)
        ]
        assert heights == sorted(heights) and len(set(heights)) > 6, age


def test_a_sprite_is_loaded_once_and_shared_by_every_building(assets):
    assert sprites.game_sprite("brick", 4) is sprites.game_sprite("brick", 4)
    assert sprites.game_sprite("brick", 4) is not sprites.game_sprite("brick", 4, True)
    first = Building(4, 1, Tile(1, 1), door_side="left", on_payout=None)
    second = Building(4, 1, Tile(2, 2), door_side="right", on_payout=None)
    assert first.sprite is second.sprite  # one orientation: the door side is not drawn


def test_a_building_is_centered_on_its_tile_with_its_foot_52_px_down(assets):
    tile = Tile(2, 3)
    for age in range(len(AGES)):
        for level in (1, 5, 11):
            b = Building(level, age, tile, door_side="left", on_payout=None)
            assert b.width == b.sprite.get_width()
            assert b.unselected_position.x == tile.rect.centerx - b.width // 2
            assert b.unselected_position.y + b.height == tile.rect.y + 52
            assert b.selected_position == b.unselected_position - (0, 10)


def test_panel_sprite_is_the_board_sprite_at_one_scale_for_every_level(assets):
    tall, wide = sprites.tallest_world_height(), sprites.widest_world_width()
    for box in [(wide, tall), (round(wide * 1.1), round(tall * 1.1)), (wide, tall * 2)]:
        factor = min(box[1] / tall, box[0] / wide)
        for age in AGES:
            for level in range(1, sprites.level_count() + 1):
                shown = sprites.panel_sprite(age, level, box)
                world = sprites.game_sprite(age, level)
                assert shown.get_size() == box
                bounds, own = covered(shown), covered(world)
                left = (box[0] - round(world.get_width() * factor)) // 2
                # The picture as the board draws it, scaled by one factor, hanging from the
                # top and centered (its own transparent margins scale with it).
                assert bounds.height == pytest.approx(own.height * factor, abs=4)
                assert bounds.width == pytest.approx(own.width * factor, abs=4)
                assert bounds.top == pytest.approx(own.top * factor, abs=3)
                assert bounds.left == pytest.approx(left + own.left * factor, abs=3)


def test_panel_sprite_at_the_natural_size_is_the_unscaled_board_sprite(assets):
    box = (sprites.widest_world_width(), sprites.tallest_world_height())
    shown = sprites.panel_sprite("glass", 11, box)
    world = sprites.game_sprite("glass", 11)
    x = (box[0] - world.get_width()) // 2
    assert pygame.image.tobytes(
        shown.subsurface((x, 0, *world.get_size())), "RGBA"
    ) == (pygame.image.tobytes(world, "RGBA"))


def test_panel_sprite_is_cached(assets):
    box = (60, 185)
    assert sprites.panel_sprite("brick", 5, box) is sprites.panel_sprite(
        "brick", 5, box
    )


def test_the_panel_box_math_uses_the_real_extremes_and_no_sprite_is_wider_than_a_tile(
    assets,
):
    assert sprites.tallest_world_height() == max(
        sprites.game_sprite(a, n, b).get_height()
        for b in (False, True)
        for a in AGES
        for n in range(1, sprites.level_count(b) + 1)
    )
    assert sprites.widest_world_width() <= Tile(1, 1).rect.width


def test_new_buildings_get_a_random_side_and_a_given_side_is_kept(assets, monkeypatch):
    from gameplay.buildings import door_side

    buildings = Buildings(boosters=BoosterConfig.load(AGES))
    tile = Tile(1, 1)
    monkeypatch.setattr(door_side, "choice", lambda sides: sides[1])
    assert buildings.create(1, tile).door_side == "right"
    monkeypatch.setattr(door_side, "choice", lambda sides: sides[0])
    assert buildings.create(1, tile).door_side == "left"
    assert buildings.create(1, tile, door_side="right").door_side == "right"


def test_default_door_side_is_deterministic_and_uses_both_sides():
    assert default_door_side(1, 1) == default_door_side(1, 1)
    assert {default_door_side(r, c) for r in (1, 2) for c in (1, 2)} == set(DOOR_SIDES)


def test_importing_the_buildings_from_another_folder_finds_the_config(tmp_path):
    import os
    import subprocess
    import sys

    src = ROOT / "src"
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(src), str(src / "pygamine")]),
        "SDL_VIDEODRIVER": "dummy",
    }
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from gameplay.buildings.building import AGES; print(AGES)",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "'glass'" in result.stdout
