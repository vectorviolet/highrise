"""The mouse cursor is pygamine's hardware cursor: one state whose hotspot is the pointer's tip."""

from pathlib import Path

import pygame
import yaml

from app.game import CURSOR_HOTSPOT, CURSOR_STATE
from pygamine.app.mouse import Mouse
from test_game import make_game


def _registered(assets, **kwargs) -> Mouse:
    game = make_game(assets)
    game.mouse = Mouse()
    game.register_cursor(**kwargs)
    return game.mouse


def test_the_cursor_state_is_registered_and_active(assets):
    mouse = _registered(assets)
    assert mouse.cursor_state == CURSOR_STATE
    assert mouse.cursor is None  # no sprite cursor drawn by hand any more


def test_the_hotspot_is_on_the_pointers_tip(assets):
    image = pygame.image.load(assets.image_path("cursor"))
    x, y = CURSOR_HOTSPOT
    assert image.get_at((x, y)).a == 255
    # the tip sits on the opaque diagonal nearest the top-left corner: nothing opaque is closer
    nearest = min(
        px + py
        for px in range(image.get_width())
        for py in range(image.get_height())
        if image.get_at((px, py)).a == 255
    )
    assert x + y == nearest


def test_the_software_path_draws_the_image_at_the_hotspot(assets):
    """What the screenshot script uses: the opaque tip lands exactly on the mouse position."""
    mouse = _registered(assets, software=True)
    mouse.position = (100, 50)
    window = pygame.Surface((200, 100), pygame.SRCALPHA)
    mouse.draw(window)
    assert window.get_at((100, 50)).a == 255
    assert window.get_at((99, 49)).a == 0


def test_no_cursor_size_setting_is_left():
    settings = yaml.safe_load(Path("config/settings.yaml").read_text())
    assert "cursor_size" not in settings["ui"]
