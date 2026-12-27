"""The four Settings pages on a real Game, driven by real clicks and keys: what
Cancel, Escape and Save do to the volumes, and what a language or UI scale
change does to the open page. The window loop and splash are stubbed out."""

import pygame
import pytest

import pygamine
from app.game import Game


@pytest.fixture(autouse=True)
def headless_run(monkeypatch) -> None:
    monkeypatch.setattr(pygamine.Application, "run", lambda self: None)
    monkeypatch.setattr(Game, "show_splash", lambda self: None)


def started_game(panel: str = "settings") -> Game:
    game = Game()
    game.set_windowed()
    game.set_resolution((1920, 1080))
    game.run()
    game.open_panel(panel)
    return game


def click(game: Game, name: str) -> None:
    """A real left click at the middle of the open panel's widget."""
    center = game.panel_manager[game.panel_manager.current_panel][name].rect.center
    game.mouse.position = center
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        game.handle_event(pygame.event.Event(kind, button=1, pos=center))


def text(game: Game, panel: str, name: str) -> str:
    return game.panel_manager[panel][name].text


def volumes(game: Game) -> tuple[float, float, float]:
    audio = game.audio
    return audio.master_volume(), audio.music_volume(), audio.sfx_volume()


def volume_labels(game: Game) -> tuple[str, ...]:
    return tuple(
        text(game, "audio_settings", f"{channel}_volume_entry_text")
        for channel in ("master", "music", "sfx")
    )


def lower_every_volume(game: Game) -> None:
    for channel in ("master", "music", "sfx"):
        click(game, f"{channel}_volume_minus_button")


@pytest.mark.parametrize("leave", ["cancel_button", "escape"])
def test_cancel_and_escape_restore_the_volumes_and_their_labels(leave):
    game = started_game()
    click(game, "audio_settings_button")
    before, labels = volumes(game), volume_labels(game)
    lower_every_volume(game)
    assert all(new < old for new, old in zip(volumes(game), before, strict=True))
    assert volume_labels(game) != labels

    if leave == "escape":
        game.on_exit_request()
    else:
        click(game, leave)

    assert game.panel_manager.current_panel == "settings"
    assert volumes(game) == pytest.approx(before)
    assert volume_labels(game) == labels


def test_save_keeps_the_volumes_for_the_next_visit_and_the_next_launch():
    game = started_game()
    click(game, "audio_settings_button")
    lower_every_volume(game)
    lowered, labels = volumes(game), volume_labels(game)

    click(game, "save_button")
    assert volumes(game) == pytest.approx(lowered)

    # The next visit's Cancel goes back to the saved volumes, not older ones.
    click(game, "audio_settings_button")
    lower_every_volume(game)
    click(game, "cancel_button")
    assert volumes(game) == pytest.approx(lowered)
    assert volume_labels(game) == labels

    assert volumes(started_game()) == pytest.approx(lowered)


def test_cycling_the_language_re_texts_the_labels_of_every_settings_page():
    game = started_game("game_settings")
    labels = (
        ("game_settings", "language_entry_text"),
        ("game_settings", "skip_intro_entry_text"),
        ("display_settings", "version_label_entry_text"),
        ("display_settings", "window_mode_entry_text"),
        ("display_settings", "ui_scale_entry_text"),
        ("audio_settings", "master_volume_entry_text"),
        ("audio_settings", "music_volume_entry_text"),
        ("audio_settings", "sfx_volume_entry_text"),
    )
    english = [text(game, *label) for label in labels]

    game.watch_language()  # run() stops watching when the (stubbed) loop ends
    try:
        click(game, "language_plus_button")
        turkish = [text(game, *label) for label in labels]
        click(game, "language_minus_button")
    finally:
        game.unwatch_language()

    assert all(tr != en for tr, en in zip(turkish, english, strict=True))
    assert turkish[0] == "TÜRKÇE"
    assert [text(game, *label) for label in labels] == english
    assert game.panel_manager.current_panel == "game_settings"


def test_a_ui_scale_step_rebuilds_the_open_page_with_its_labels():
    game = started_game("display_settings")
    before = game.panel_manager["display_settings"]["ui_scale_entry_text"]
    mode = text(game, "display_settings", "window_mode_entry_text")

    click(game, "ui_scale_plus_button")

    panel = game.panel_manager["display_settings"]
    assert panel["ui_scale_entry_text"] is not before  # rebuilt
    assert game.panel_manager.current_panel == "display_settings"
    assert panel["ui_scale_entry_text"].text == "110%"
    assert panel["window_size_entry_text"].text == "1920x1080"
    assert panel["window_mode_entry_text"].text == mode
    assert panel["version_label_entry_text"].text == "ON"
    assert game.saves.load_settings().ui_scale == 110


def test_the_game_settings_steppers_toggle_and_save_skip_intro():
    game = started_game("game_settings")

    click(game, "skip_intro_plus_button")

    assert game.skip_intro is True
    assert text(game, "game_settings", "skip_intro_entry_text") == "ON"
    assert game.saves.load_settings().skip_intro is True
