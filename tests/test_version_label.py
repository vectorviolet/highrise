"""The version label (#114): on every menu page, never on the board, switched by the DISPLAY
page's VERSION LABEL row, saved, and clear of every menu button at every UI scale. Real Game and
the real config/panels.yaml; the window loop and splash are stubbed out, as in test_ui_scale.py."""

from pathlib import Path

import pygame
import pytest
import yaml

import pygamine
from app.game import Game
from pygamine.assets.version import game_version
from pygamine.util.localization import localization, tr
from ui.ui_scale import UI_SCALES

MENU_PANELS = (
    "menu",
    "play",
    "settings",
    "display_settings",
    "audio_settings",
    "game_settings",
    "credits",
    "thanks",
)


@pytest.fixture(autouse=True)
def headless_run(monkeypatch) -> None:
    monkeypatch.setattr(pygamine.Application, "run", lambda self: None)
    monkeypatch.setattr(Game, "show_splash", lambda self: None)


def started_game(resolution=(1920, 1080)) -> Game:
    # A standalone run starts with conftest's 1x1 surface; use a real canvas first.
    pygame.display.set_mode(resolution)
    game = Game()
    game.set_windowed()
    game.set_resolution(resolution)
    game.run()
    return game


def click(game: Game, name: str, panel: str = "display_settings") -> None:
    button = game.panel_manager[panel][name]
    center = button.rect.center
    game.mouse.position = center
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        game.handle_event(pygame.event.Event(kind, button=1, pos=center))


def clear_clouds(game: Game) -> None:
    """Lets the transition clouds of a panel change drift off: they cover the label."""
    for _ in range(600):
        if not game.cloud_animation:
            return
        game.update()
    raise AssertionError("the clouds never left")


def frame(game: Game) -> bytes:
    game.window.fill("black")
    game.draw()
    return pygame.image.tobytes(game.window, "RGB")


def drawn(game: Game) -> bool:
    """True when the open panel's frame differs with the label on and off."""
    clear_clouds(game)
    enabled = game.version_label.enabled
    game.version_label.enabled = True
    on = frame(game)
    game.version_label.enabled = False
    off = frame(game)
    game.version_label.enabled = enabled
    return on != off


def button_names(panel: str) -> list[str]:
    config = yaml.safe_load(Path("config/panels.yaml").read_text(encoding="utf-8"))
    return [
        name
        for name in config["panels"][panel]["objects"]
        if name.endswith("_button") or name in ("thanks_link", "thanks_back")
    ]


def test_the_label_is_on_by_default_and_shows_the_version_from_pyproject():
    game = started_game()

    assert game.version_label.enabled
    assert game.version_label.text == game_version()
    assert game.version_label.text.startswith("v")


def test_a_menu_fails_loudly_when_the_version_source_is_missing(monkeypatch, tmp_path):
    # What a build that forgot to bundle pyproject.toml would do (the file is the engine's
    # `project_file()`): the first menu frame raises instead of showing a wrong number.
    monkeypatch.setattr(
        "pygamine.assets.version.project_file", lambda: tmp_path / "pyproject.toml"
    )
    game = started_game()
    game.open_panel("menu")

    with pytest.raises(RuntimeError, match="pyproject.toml"):
        game.draw()


@pytest.mark.parametrize("panel", MENU_PANELS)
def test_every_menu_page_draws_the_label(panel):
    game = started_game()
    game.open_panel(panel)

    assert drawn(game)


def _luminance(rgb) -> float:
    def channel(c: float) -> float:
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@pytest.mark.parametrize("panel", MENU_PANELS)
def test_the_label_is_readable_on_every_menu_background(panel):
    # The engine's default light gray was unreadable on the yellow menus (owner play-test).
    # Blend the label's color over the panel's background at its opacity and require WCAG's
    # 4.5:1 for normal text.
    settings = yaml.safe_load(Path("config/settings.yaml").read_text(encoding="utf-8"))
    background = pygame.Color(settings["ui"]["background_colors"][panel])[:3]
    style = started_game().version_label.style
    alpha = style.opacity / 255
    shown = [alpha * fg + (1 - alpha) * bg for fg, bg in zip(style.color, background)]
    light, dark = sorted((_luminance(shown), _luminance(background)), reverse=True)

    assert (light + 0.05) / (dark + 0.05) >= 4.5


def test_the_board_never_draws_the_label():
    game = started_game()
    game.open_panel("game")

    assert not drawn(game)


def test_the_row_switches_the_label_saves_it_and_resets():
    game = started_game()
    game.open_panel("display_settings")
    entry = game.panel_manager["display_settings"]["version_label_entry_text"]
    assert entry.text == tr("common.enabled")

    click(game, "version_label_plus_button")

    assert not game.version_label.enabled
    assert entry.text == tr("common.disabled")
    assert not game.saves.load_settings().version_label  # saved the moment it changed
    assert not game.version_label.enabled
    assert not started_game().version_label.enabled  # and survives a restart

    click(game, "ui_scale_reset_button")

    assert game.version_label.enabled
    assert game.saves.load_settings().version_label
    assert entry.text == tr("common.enabled")


def test_an_old_settings_table_without_the_column_keeps_the_label_on():
    game = started_game()
    game.saves.database.execute_safely("ALTER TABLE settings DROP COLUMN version_label")

    game.saves.load_settings()

    assert game.saves.load_settings().version_label


def test_the_row_is_saved_in_the_browser_too(monkeypatch):
    from conftest import FakeWindow
    import platform
    import sys

    monkeypatch.setattr(platform, "window", FakeWindow(), raising=False)
    monkeypatch.setattr(sys, "platform", "emscripten")
    game = Game()
    game._prepare_run()
    assert game.saves.load_settings().version_label

    game.settings_screens.set_version_label(False)

    assert not game.saves.load_settings().version_label
    assert not game.saves.settings_store.load()["version_label"]


@pytest.mark.parametrize("language", ["en", "tr"])
def test_the_row_is_translated(language):
    game = started_game()
    localization.set_language(language)
    game.open_panel("display_settings")

    label = game.panel_manager["display_settings"]["version_label_text"]

    assert label.text == tr("display_settings.version_label")
    assert (language == "tr") == (label.text == "SÜRÜMÜ GÖSTER")


@pytest.mark.parametrize("resolution", [(1280, 720), (1920, 1080)])
@pytest.mark.parametrize("scale", UI_SCALES)
def test_the_label_follows_the_ui_scale_and_covers_no_menu_button(resolution, scale):
    game = started_game(resolution)
    game.settings_screens.set_ui_scale(scale)

    assert game.version_label.ui_scale == scale / 100
    for panel in MENU_PANELS:
        game.open_panel(panel)
        label = game.version_label.rect(game.window)
        for name in button_names(panel):
            button = game.panel_manager[panel][name]
            if button.active:
                assert not label.colliderect(button.rect), (
                    panel,
                    name,
                    scale,
                    resolution,
                )
