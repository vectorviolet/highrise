"""The session log (#136): started by both entry points, the Settings page's LOGS button,
and the game's own lines in it."""

import logging
import runpy
from pathlib import Path
from unittest.mock import Mock

import pygame
import pytest

import pygamine
from app import session_log
from app.game import Game
from pygamine.app import logs
from pygamine.app.notice import Notice
from pygamine.assets.version import game_version
from pygamine.util.localization import localization, tr

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def headless_run(monkeypatch) -> None:
    monkeypatch.setattr(pygamine.Application, "run", lambda self: None)
    monkeypatch.setattr(Game, "show_splash", lambda self: None)


def started_game() -> Game:
    pygame.display.set_mode((1920, 1080))
    game = Game()
    game.set_windowed()
    game.set_resolution((1920, 1080))
    game.run()
    return game


def click(game: Game, panel: str, name: str) -> None:
    center = game.panel_manager[panel][name].rect.center
    game.mouse.position = center
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        game.handle_event(pygame.event.Event(kind, button=1, pos=center))


def test_the_log_starts_with_the_game_name_and_the_version(monkeypatch):
    setup = Mock()
    monkeypatch.setattr(logs, "setup", setup)

    session_log.start_session_log()

    setup.assert_called_once_with("highrise", game_version())


def test_the_entry_point_starts_the_log_before_the_game(monkeypatch):
    monkeypatch.chdir(ROOT)
    calls = []
    monkeypatch.setattr(logs, "setup", lambda *args: calls.append("setup"))
    monkeypatch.setattr(Game, "__init__", lambda self: calls.append("game"))
    monkeypatch.setattr(Game, "run", lambda self: calls.append("run"))
    main = runpy.run_path(str(ROOT / "__main__.py"), run_name="not_main")["main"]

    main()

    assert calls == ["setup", "game", "run"]


def test_without_a_logs_folder_the_button_is_hidden_and_go_back_takes_its_place(
    monkeypatch,
):
    monkeypatch.setattr(logs, "can_open_logs_folder", lambda: False)
    game = started_game()
    panel = game.panel_manager["settings"]

    assert not panel["logs_button"].active
    assert not panel["logs_button_text"].active
    assert not panel["settings_panel"].active
    assert panel["settings_panel_no_logs"].active
    back = panel["settings_back_button"]
    assert back.rect.top == panel["logs_button"].rect.top
    assert back.rect.contains(panel["settings_back_button_text"].rect)  # moved along
    assert back.rect.bottom < panel["settings_panel_no_logs"].rect.bottom
    assert panel["logs_button"] not in game.menu_controllers["settings"].buttons


def test_the_logs_button_opens_the_logs_folder(monkeypatch):
    opened = Mock(return_value=True)
    monkeypatch.setattr(logs, "can_open_logs_folder", lambda: True)
    monkeypatch.setattr(logs, "open_logs_folder", opened)
    game = started_game()
    game.open_panel("settings")
    panel = game.panel_manager["settings"]

    assert panel["logs_button"].active
    assert panel["settings_panel"].active
    assert not panel["settings_panel_no_logs"].active
    assert panel["game_settings_button"].rect.bottom < panel["logs_button"].rect.top
    assert panel["logs_button"].rect.bottom < panel["settings_back_button"].rect.top
    assert (
        panel["settings_back_button"].rect.bottom < panel["settings_panel"].rect.bottom
    )
    assert panel["logs_button"] in game.menu_controllers["settings"].buttons

    click(game, "settings", "logs_button")

    opened.assert_called_once_with()
    assert game.panel_manager.current_panel == "settings"


def test_the_board_and_the_saved_settings_are_logged(caplog):
    caplog.set_level(logging.INFO)
    game = started_game()

    game.new_game()
    game.on_exit_request()  # Escape on the board saves and leaves it
    game.settings_screens.change_language("tr")
    game.open_panel("audio_settings")
    click(game, "audio_settings", "save_button")

    board = "age 1, 2x2 tiles, 0 buildings, highest level 0, money "
    board += str(game.session.player.money)
    for line in (
        f"Save loaded: {board}",
        "New game: the saved board is deleted",
        f"Board opened: {board}",
        f"Leaving the board, saving: {board}",
        "Setting saved: language tr",
        "Setting saved: volume master ",
    ):
        assert line in caplog.text


def test_every_language_translates_the_engine_notices():
    for code in localization.languages():
        localization.set_language(code)
        for key in Notice.TEXT_KEYS:
            assert tr(key) != key, f"{code}: {key}"
