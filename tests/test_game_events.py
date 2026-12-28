"""The GameEvents and SettingsScreens handlers, over a FakeGame host: the methods
they call on Game/Application are stubbed and logged to `self.calls`, so a test can
assert what got invoked without constructing a real Game() (which needs the full
YAML panel/asset stack for no benefit)."""

from types import SimpleNamespace

import pygame
import pytest

from app.game_events import GameEvents
from app.settings_screens import SettingsScreens
from gameplay.session import GameSession
from ui.ui_scale import DEFAULT_UI_SCALE


class FakeButton:
    def __init__(self, clicked=False, focused=False):
        self.clicked = clicked
        self.focused = focused
        self.base_state = None
        self.active = True

    def is_clicked(self, event, mouse_pos) -> bool:
        return self.clicked

    def set_base_state(self, state) -> None:
        self.base_state = state


class FakeGuiObject:
    """Stand-in for the "info_panel" widget specifically -- a plain active
    flag, distinct from FakeInfoPanel (the InfoPanel wrapper `self.info_panel`
    reparents onto), matching how handle_game_events reads panel["info_panel"].active."""

    def __init__(self, active=False):
        self.active = active
        self.rect = pygame.Rect(
            0, 0, 0, 0
        )  # where the panel is; empty: no click lands on it


class FakeAudio:
    def __init__(self, music=0.5, sfx=0.5, master=1.0):
        self._master = master
        self._music = music
        self._sfx = sfx
        self.played = []

    def master_volume(self) -> float:
        return self._master

    def set_master_volume(self, value) -> None:
        self._master = value

    def music_volume(self) -> float:
        return self._music

    def sfx_volume(self) -> float:
        return self._sfx

    def set_music_volume(self, value) -> None:
        self._music = value

    def set_sfx_volume(self, value) -> None:
        self._sfx = value

    def play_sfx(self, path) -> None:
        self.played.append(path)


class FakeTileSelector:
    def __init__(self, selected_building=None):
        self.is_active = False
        self.update_calls = 0
        self._selected_building = selected_building

    def update_selection(self) -> None:
        self.update_calls += 1

    def get_selected_building(self) -> object | None:
        return self._selected_building


class FakeInfoPanel:
    def __init__(self):
        self.building = None
        self.opened = False
        self.close_calls = 0

    def refresh(self, building) -> None:
        self.building = building

    def open(self) -> None:
        self.opened = True

    def close(self) -> None:
        self.opened = False
        self.close_calls += 1


class FakePanelManager(dict):
    pass


def make_panels() -> FakePanelManager:
    return FakePanelManager(
        {
            "menu": {
                "play_button": FakeButton(),
                "settings_button": FakeButton(),
                "credits_button": FakeButton(),
                "exit_button": FakeButton(),
            },
            "play": {
                "new_game_button": FakeButton(),
                "continue_button": FakeButton(),
                "play_back_button": FakeButton(),
            },
            "settings": {
                "display_settings_button": FakeButton(),
                "audio_settings_button": FakeButton(),
                "game_settings_button": FakeButton(),
                "logs_button": FakeButton(),
                "settings_back_button": FakeButton(),
            },
            "display_settings": {
                "window_mode_minus_button": FakeButton(),
                "window_mode_plus_button": FakeButton(),
                "window_size_minus_button": FakeButton(),
                "window_size_plus_button": FakeButton(),
                "ui_scale_minus_button": FakeButton(),
                "ui_scale_plus_button": FakeButton(),
                "version_label_minus_button": FakeButton(),
                "version_label_plus_button": FakeButton(),
                "ui_scale_reset_button": FakeButton(),
                "display_back_button": FakeButton(),
            },
            "audio_settings": {
                "master_volume_plus_button": FakeButton(),
                "master_volume_minus_button": FakeButton(),
                "music_volume_plus_button": FakeButton(),
                "music_volume_minus_button": FakeButton(),
                "sfx_volume_plus_button": FakeButton(),
                "sfx_volume_minus_button": FakeButton(),
                "cancel_button": FakeButton(),
                "save_button": FakeButton(),
            },
            "game_settings": {
                "language_minus_button": FakeButton(),
                "language_plus_button": FakeButton(),
                "skip_intro_minus_button": FakeButton(),
                "skip_intro_plus_button": FakeButton(),
                "game_settings_back_button": FakeButton(),
            },
            "credits": {"credits_back_button": FakeButton()},
            "game": {
                "info_panel": FakeGuiObject(active=False),
                "sell_button": FakeButton(),
                "close_button": FakeButton(),
                "selection_mode_button": FakeButton(),
                "expand_button": FakeButton(),
                "build_button": FakeButton(),
                "boost_button": FakeButton(),
                "next_age_button": FakeButton(),
            },
        }
    )


class FakeBuildings:
    """Every building counts as on the board; `busy` mimics a slide or a pending merge."""

    def __init__(self, game):
        self._game = game
        self.busy = False

    def is_busy(self) -> bool:
        return self.busy

    def __contains__(self, building) -> bool:
        return True

    def remove(self, building) -> None:
        self._game.calls.append(("remove", building))


class FakeSession:
    """The real selling rule over a fake board and purse."""

    sell = GameSession.sell

    def __init__(self, game):
        self.buildings = FakeBuildings(game)
        self.player = SimpleNamespace(earn=lambda a: game.calls.append(("earn", a)))


class RecordingSettingsScreens(SettingsScreens):
    """The real handlers, with the setters and labels they call only logged."""

    def set_version_label(self, value):
        self.game.calls.append(("set_version_label", value))

    def cycle_language(self, delta):
        self.game.calls.append(("cycle_language", delta))

    def set_skip_intro(self, value):
        self.game.calls.append(("set_skip_intro", value))

    def step_ui_scale(self, delta):
        self.game.calls.append(("step_ui_scale", delta))

    def set_ui_scale(self, ui_scale):
        self.game.calls.append(("set_ui_scale", ui_scale))

    def set_window_mode_label(self):
        self.game.calls.append("set_window_mode_label")

    def set_window_size_label(self):
        self.game.calls.append("set_window_size_label")

    def set_master_label(self, v):
        self.game.calls.append(("set_master_label", v))

    def set_music_label(self, v):
        self.game.calls.append(("set_music_label", v))

    def set_sfx_label(self, v):
        self.game.calls.append(("set_sfx_label", v))


class FakeGame:
    def __init__(self):
        self.panel_manager = make_panels()
        self.mouse = SimpleNamespace(position=(0, 0))
        self.audio = FakeAudio()
        self.saves = SimpleNamespace(
            save_audio_settings=lambda *volumes: self.calls.append(
                "save_audio_settings"
            )
        )
        self.click_sound_path = "assets/sfx/click.ogg"
        self.action_sounds = SimpleNamespace(sell="assets/sfx/sell.ogg")
        self.sell_effect = SimpleNamespace(
            spawn=lambda rect, now: self.calls.append(("spawn_effect", rect))
        )
        self.background_music_sound_path = (
            "assets/sounds/music.ogg"  # a game with music: its controls work
        )
        self.old_master_volume = 1.0
        self.old_music_volume = 0.5
        self.old_sfx_volume = 0.5
        self.tile_selector = FakeTileSelector()
        self.info_panel = FakeInfoPanel()
        self.session = FakeSession(self)
        self.events = GameEvents(self)
        self.calls: list = []
        self.autosaves = 0
        self.skip_intro = False
        self.version_label = SimpleNamespace(enabled=True)
        self.default_music_volume = self.default_sfx_volume = 0.5
        self.settings_screens = RecordingSettingsScreens(
            self, self.events.clicked, self.events.activate
        )

    def show_gain(self, building, amount):
        self.calls.append(("show_gain", building, amount))

    def request_autosave(self):
        self.autosaves += 1

    def play(self):
        self.calls.append("play")

    def new_game(self):
        self.calls.append("new_game")

    def open_panel(self, tab):
        self.calls.append(("open_panel", tab))

    def cycle_window_mode(self, step):
        self.calls.append(("cycle_window_mode", step))

    def cycle_resolution(self, step):
        self.calls.append(("cycle_resolution", step))

    def expand(self):
        self.calls.append("expand")

    def create_building(self):
        self.calls.append("create_building")

    def next_age(self):
        self.calls.append("next_age")

    def move_buildings(self, rotation):
        self.calls.append(("move_buildings", rotation))

    def update_button_texts(self):
        self.calls.append("update_button_texts")


def click_up() -> pygame.event.Event:
    return pygame.event.Event(pygame.MOUSEBUTTONUP, button=1)


# ── _activate ────────────────────────────────────────────────────────────────


def test_activate_true_on_click_plays_the_click_sound():
    game = FakeGame()
    button = FakeButton(clicked=True)

    assert game.events.activate(button, click_up()) is True
    assert game.audio.played == [game.click_sound_path]


# ── menu ─────────────────────────────────────────────────────────────────────


def test_menu_play_button_calls_play():
    game = FakeGame()
    game.panel_manager["menu"]["play_button"].clicked = True

    game.events.handle_menu_events(click_up())

    assert "play" in game.calls


def test_menu_navigation_buttons():
    for button_name, dest in (
        ("settings_button", "settings"),
        ("credits_button", "credits"),
        ("exit_button", "exit"),
    ):
        game = FakeGame()
        game.panel_manager["menu"][button_name].clicked = True
        game.events.handle_menu_events(click_up())
        assert ("open_panel", dest) in game.calls


# ── play ─────────────────────────────────────────────────────────────────────


def test_play_panel_buttons():
    game = FakeGame()
    game.panel_manager["play"]["new_game_button"].clicked = True
    game.events.handle_play_events(click_up())
    assert "new_game" in game.calls

    game2 = FakeGame()
    game2.panel_manager["play"]["continue_button"].clicked = True
    game2.events.handle_play_events(click_up())
    assert ("open_panel", "game") in game2.calls

    game3 = FakeGame()
    game3.panel_manager["play"]["play_back_button"].clicked = True
    game3.events.handle_play_events(click_up())
    assert ("open_panel", "menu") in game3.calls


# ── settings ─────────────────────────────────────────────────────────────────


def test_settings_navigation():
    for button_name, dest in (
        ("display_settings_button", "display_settings"),
        ("game_settings_button", "game_settings"),
        ("settings_back_button", "menu"),
    ):
        game = FakeGame()
        game.panel_manager["settings"][button_name].clicked = True
        game.settings_screens.handle_settings_events(click_up())
        assert ("open_panel", dest) in game.calls


def test_settings_audio_settings_button_snapshots_the_current_volumes():
    game = FakeGame()
    game.audio._master, game.audio._music, game.audio._sfx = 0.8, 0.7, 0.3
    game.settings_screens.old_master_volume = game.settings_screens.old_music_volume = (
        game.settings_screens.old_sfx_volume
    ) = 0.0
    game.panel_manager["settings"]["audio_settings_button"].clicked = True

    game.settings_screens.handle_settings_events(click_up())

    assert (
        game.settings_screens.old_master_volume,
        game.settings_screens.old_music_volume,
        game.settings_screens.old_sfx_volume,
    ) == (
        0.8,
        0.7,
        0.3,
    )
    assert ("open_panel", "audio_settings") in game.calls


# ── display settings ─────────────────────────────────────────────────────────


def test_display_settings_window_mode_buttons():
    game = FakeGame()
    game.panel_manager["display_settings"]["window_mode_minus_button"].clicked = True
    game.settings_screens.handle_display_settings_events(click_up())
    assert ("cycle_window_mode", -1) in game.calls
    assert "set_window_mode_label" in game.calls
    assert "set_window_size_label" in game.calls

    game2 = FakeGame()
    game2.panel_manager["display_settings"]["window_mode_plus_button"].clicked = True
    game2.settings_screens.handle_display_settings_events(click_up())
    assert ("cycle_window_mode", 1) in game2.calls


def test_display_settings_window_size_buttons():
    game = FakeGame()
    game.panel_manager["display_settings"]["window_size_minus_button"].clicked = True
    game.settings_screens.handle_display_settings_events(click_up())
    assert ("cycle_resolution", -1) in game.calls
    assert "set_window_size_label" in game.calls

    game2 = FakeGame()
    game2.panel_manager["display_settings"]["window_size_plus_button"].clicked = True
    game2.settings_screens.handle_display_settings_events(click_up())
    assert ("cycle_resolution", 1) in game2.calls


def test_display_settings_back_button():
    game = FakeGame()
    game.panel_manager["display_settings"]["display_back_button"].clicked = True

    game.settings_screens.handle_display_settings_events(click_up())

    assert ("open_panel", "settings") in game.calls


# ── audio settings ───────────────────────────────────────────────────────────


def test_audio_settings_volume_buttons_adjust_by_a_tenth():
    game = FakeGame()
    game.audio._music = 0.5
    game.panel_manager["audio_settings"]["music_volume_plus_button"].clicked = True
    game.settings_screens.handle_audio_settings_events(click_up())
    assert game.audio._music == pytest.approx(0.6)
    assert ("set_music_label", pytest.approx(0.6)) in game.calls

    game2 = FakeGame()
    game2.audio._sfx = 0.5
    game2.panel_manager["audio_settings"]["sfx_volume_minus_button"].clicked = True
    game2.settings_screens.handle_audio_settings_events(click_up())
    assert game2.audio._sfx == pytest.approx(0.4)


@pytest.mark.parametrize(
    ("button", "delta"),
    [("master_volume_plus_button", 0.1), ("master_volume_minus_button", -0.1)],
)
def test_audio_settings_master_buttons_adjust_the_master_by_a_tenth(button, delta):
    game = FakeGame()
    game.audio._master = 0.5
    game.audio._music = game.audio._sfx = 0.4
    game.panel_manager["audio_settings"][button].clicked = True

    game.settings_screens.handle_audio_settings_events(click_up())

    assert game.audio._master == pytest.approx(0.5 + delta)
    assert ("set_master_label", pytest.approx(0.5 + delta)) in game.calls
    assert (game.audio._music, game.audio._sfx) == (0.4, 0.4)  # their own values


def test_audio_settings_master_buttons_work_without_music():
    game = FakeGame()
    game.background_music_sound_path = None
    game.audio._master = 0.5
    game.panel_manager["audio_settings"]["master_volume_minus_button"].clicked = True

    game.settings_screens.handle_audio_settings_events(click_up())

    assert game.audio._master == pytest.approx(0.4)


def test_audio_settings_cancel_restores_the_snapshotted_volumes():
    game = FakeGame()
    game.audio._master, game.audio._music, game.audio._sfx = 0.1, 0.9, 0.9
    (
        game.settings_screens.old_master_volume,
        game.settings_screens.old_music_volume,
        game.settings_screens.old_sfx_volume,
    ) = 0.6, 0.2, 0.3
    game.panel_manager["audio_settings"]["cancel_button"].clicked = True

    game.settings_screens.handle_audio_settings_events(click_up())

    assert (game.audio._master, game.audio._music, game.audio._sfx) == (0.6, 0.2, 0.3)
    assert ("open_panel", "settings") in game.calls


def test_audio_settings_save_persists_and_returns_to_settings():
    game = FakeGame()
    game.panel_manager["audio_settings"]["save_button"].clicked = True

    game.settings_screens.handle_audio_settings_events(click_up())

    assert "save_audio_settings" in game.calls
    assert ("open_panel", "settings") in game.calls


# ── game settings / credits ─────────────────────────────────────────────────


def test_game_settings_back_button():
    game = FakeGame()
    game.panel_manager["game_settings"]["game_settings_back_button"].clicked = True

    game.settings_screens.handle_game_settings_events(click_up())

    assert ("open_panel", "settings") in game.calls


@pytest.mark.parametrize(
    ("button", "delta"), [("language_minus_button", -1), ("language_plus_button", 1)]
)
def test_language_steppers_cycle_the_language(button, delta):
    game = FakeGame()
    game.panel_manager["game_settings"][button].clicked = True

    game.settings_screens.handle_game_settings_events(click_up())

    assert game.calls == [("cycle_language", delta)]


@pytest.mark.parametrize(
    "button", ["skip_intro_minus_button", "skip_intro_plus_button"]
)
@pytest.mark.parametrize("before", [False, True])
def test_skip_intro_steppers_toggle_the_setting(button, before):
    game = FakeGame()
    game.skip_intro = before
    game.panel_manager["game_settings"][button].clicked = True

    game.settings_screens.handle_game_settings_events(click_up())

    assert game.calls == [("set_skip_intro", not before)]


def test_credits_back_button():
    game = FakeGame()
    game.panel_manager["credits"]["credits_back_button"].clicked = True

    game.events.handle_credits_events(click_up())

    assert ("open_panel", "menu") in game.calls


# ── game panel ───────────────────────────────────────────────────────────────


def test_game_events_updates_selection_while_the_selector_is_active():
    game = FakeGame()
    game.tile_selector.is_active = True

    game.events.handle_game_events(pygame.event.Event(pygame.MOUSEMOTION, pos=(0, 0)))

    assert game.tile_selector.update_calls == 1


def test_game_events_info_panel_open_sell_button_sells_the_building():
    game = FakeGame()
    game.panel_manager["game"]["info_panel"].active = True
    game.info_panel.building = SimpleNamespace(
        sell_price=42, rect=pygame.Rect(1, 2, 3, 4)
    )
    game.panel_manager["game"]["sell_button"].clicked = True

    game.events.handle_game_events(click_up())

    assert ("remove", game.info_panel.building) in game.calls
    assert ("earn", 42) in game.calls
    assert ("show_gain", game.info_panel.building, 42) in game.calls
    assert ("spawn_effect", pygame.Rect(1, 2, 3, 4)) in game.calls
    # The sale has its own sound, not the UI click.
    assert game.audio.played == [game.action_sounds.sell]
    assert game.info_panel.close_calls == 1
    assert "update_button_texts" in game.calls
    assert game.autosaves == 1  # the browser saves the sale a moment later


def test_game_events_info_panel_open_close_button_just_closes_it():
    game = FakeGame()
    game.panel_manager["game"]["info_panel"].active = True
    game.panel_manager["game"]["close_button"].clicked = True

    game.events.handle_game_events(click_up())

    assert game.info_panel.close_calls == 1
    assert not any(c[0] == "remove" for c in game.calls if isinstance(c, tuple))


def test_game_events_info_panel_open_ignores_expand_build_and_hotkeys():
    game = FakeGame()
    game.panel_manager["game"]["info_panel"].active = True
    game.panel_manager["game"][
        "expand_button"
    ].clicked = True  # should be ignored -- info panel owns input

    game.events.handle_game_events(click_up())

    assert "expand" not in game.calls


def test_game_events_selection_mode_button_toggles_tile_selector():
    game = FakeGame()
    game.panel_manager["game"]["selection_mode_button"].clicked = True

    game.events.handle_game_events(click_up())

    assert game.tile_selector.is_active is True
    assert game.panel_manager["game"]["selection_mode_button"].base_state == "on"

    game.panel_manager["game"]["selection_mode_button"].clicked = True
    game.events.handle_game_events(click_up())

    assert game.tile_selector.is_active is False
    assert game.panel_manager["game"]["selection_mode_button"].base_state == "off"


def test_game_events_clicking_a_selected_building_opens_the_info_panel():
    game = FakeGame()
    game.tile_selector.is_active = True
    building = SimpleNamespace(name="tower")
    game.tile_selector._selected_building = building

    game.events.handle_game_events(click_up())

    assert game.info_panel.building is building
    assert game.info_panel.opened is True
    assert game.audio.played == [str(game.click_sound_path)]


def test_game_events_expand_build_and_next_age_buttons():
    game = FakeGame()
    game.panel_manager["game"]["expand_button"].clicked = True
    game.events.handle_game_events(click_up())
    assert "expand" in game.calls

    game2 = FakeGame()
    game2.panel_manager["game"]["build_button"].clicked = True
    game2.events.handle_game_events(click_up())
    assert "create_building" in game2.calls

    game3 = FakeGame()
    game3.panel_manager["game"]["next_age_button"].clicked = True
    game3.events.handle_game_events(click_up())
    assert "next_age" in game3.calls


def test_game_events_keyboard_shortcuts():
    cases = [
        (pygame.K_SPACE, "create_building"),
        (pygame.K_RIGHT, ("move_buildings", "right")),
        (pygame.K_d, ("move_buildings", "right")),
        (pygame.K_LEFT, ("move_buildings", "left")),
        (pygame.K_a, ("move_buildings", "left")),
        (pygame.K_UP, ("move_buildings", "up")),
        (pygame.K_w, ("move_buildings", "up")),
        (pygame.K_DOWN, ("move_buildings", "down")),
        (pygame.K_s, ("move_buildings", "down")),
    ]
    for key, expected in cases:
        game = FakeGame()
        game.events.handle_game_events(pygame.event.Event(pygame.KEYUP, key=key))
        assert expected in game.calls


# ── characterization: order and edge cases of the split handlers ─────────────


def key_up(key) -> pygame.event.Event:
    return pygame.event.Event(pygame.KEYUP, key=key)


def test_game_events_hover_update_runs_even_while_the_info_panel_is_open():
    game = FakeGame()
    game.tile_selector.is_active = True
    game.panel_manager["game"]["info_panel"].active = True

    game.events.handle_game_events(click_up())

    assert game.tile_selector.update_calls == 1
    assert game.info_panel.opened is False  # no tile pick behind the panel


def test_game_events_hover_update_uses_the_state_before_the_toggle():
    game = FakeGame()
    game.panel_manager["game"]["selection_mode_button"].clicked = True

    game.events.handle_game_events(click_up())

    assert game.tile_selector.is_active is True
    assert game.tile_selector.update_calls == 0


def test_game_events_info_panel_sell_wins_over_close():
    game = FakeGame()
    panel = game.panel_manager["game"]
    panel["info_panel"].active = True
    game.info_panel.building = SimpleNamespace(
        sell_price=5, rect=pygame.Rect(0, 0, 1, 1)
    )
    panel["sell_button"].clicked = True
    panel["close_button"].clicked = True

    game.events.handle_game_events(click_up())

    assert game.calls == [
        ("remove", game.info_panel.building),
        ("earn", 5),
        ("show_gain", game.info_panel.building, 5),
        ("spawn_effect", pygame.Rect(0, 0, 1, 1)),
        "update_button_texts",
    ]
    assert game.info_panel.close_calls == 1
    assert game.audio.played == [game.action_sounds.sell]


def test_game_events_info_panel_open_ignores_everything_else():
    game = FakeGame()
    panel = game.panel_manager["game"]
    panel["info_panel"].active = True
    for name in (
        "selection_mode_button",
        "expand_button",
        "build_button",
        "next_age_button",
    ):
        panel[name].clicked = True

    game.events.handle_game_events(click_up())
    game.events.handle_game_events(key_up(pygame.K_SPACE))
    game.events.handle_game_events(key_up(pygame.K_RIGHT))

    assert game.calls == []
    assert game.tile_selector.is_active is False
    assert panel["selection_mode_button"].base_state is None
    assert game.audio.played == []


def test_game_events_toggling_selection_on_picks_a_tile_in_the_same_click():
    game = FakeGame()
    building = SimpleNamespace(name="tower")
    game.tile_selector._selected_building = building
    game.panel_manager["game"]["selection_mode_button"].clicked = True

    game.events.handle_game_events(click_up())

    assert game.info_panel.building is building
    assert game.info_panel.opened is True
    # One click sound from the toggle button, one from the tile pick.
    assert game.audio.played == [game.click_sound_path, str(game.click_sound_path)]


def test_game_events_toggling_selection_off_does_not_pick_a_tile():
    game = FakeGame()
    game.tile_selector.is_active = True
    game.tile_selector._selected_building = SimpleNamespace(name="tower")
    game.panel_manager["game"]["selection_mode_button"].clicked = True

    game.events.handle_game_events(click_up())

    assert game.tile_selector.is_active is False
    assert game.info_panel.opened is False


def test_game_events_tile_pick_needs_a_mouse_up_and_a_building():
    game = FakeGame()
    game.tile_selector.is_active = True
    game.tile_selector._selected_building = SimpleNamespace(name="tower")
    game.events.handle_game_events(
        pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(0, 0))
    )
    assert game.info_panel.opened is False

    game2 = FakeGame()
    game2.tile_selector.is_active = True
    game2.events.handle_game_events(click_up())
    assert game2.info_panel.opened is False
    assert game2.audio.played == []


def test_game_events_tile_pick_does_not_block_toolbar_or_keys():
    game = FakeGame()
    game.tile_selector.is_active = True
    game.tile_selector._selected_building = SimpleNamespace(name="tower")
    game.panel_manager["game"]["build_button"].clicked = True

    game.events.handle_game_events(click_up())

    assert game.info_panel.opened is True
    assert game.calls == ["create_building"]


def test_game_events_toolbar_checks_expand_then_build_then_next_age():
    game = FakeGame()
    panel = game.panel_manager["game"]
    panel["expand_button"].clicked = True
    panel["build_button"].clicked = True
    panel["next_age_button"].clicked = True
    game.events.handle_game_events(click_up())
    assert game.calls == ["expand"]

    game2 = FakeGame()
    panel2 = game2.panel_manager["game"]
    panel2["build_button"].clicked = True
    panel2["next_age_button"].clicked = True
    game2.events.handle_game_events(click_up())
    assert game2.calls == ["create_building"]


def test_game_events_toolbar_buttons_play_no_click_sound_themselves():
    game = FakeGame()
    game.panel_manager["game"]["expand_button"].clicked = True

    game.events.handle_game_events(click_up())

    assert game.audio.played == []


def test_game_events_toolbar_click_and_key_both_apply():
    game = FakeGame()
    game.panel_manager["game"]["expand_button"].clicked = True

    game.events.handle_game_events(key_up(pygame.K_LEFT))

    assert game.calls == ["expand", ("move_buildings", "left")]


def test_game_events_space_on_focused_selection_button_toggles_and_builds():
    game = FakeGame()
    game.panel_manager["game"]["selection_mode_button"].focused = True

    game.events.handle_game_events(key_up(pygame.K_SPACE))

    assert game.tile_selector.is_active is True
    assert game.calls == ["create_building"]


def test_game_events_keys_only_act_on_key_up():
    game = FakeGame()
    for key in (pygame.K_SPACE, pygame.K_RIGHT, pygame.K_w):
        game.events.handle_game_events(pygame.event.Event(pygame.KEYDOWN, key=key))

    assert game.calls == []


def test_game_events_other_keys_do_nothing():
    game = FakeGame()
    for key in (pygame.K_q, pygame.K_RETURN, pygame.K_ESCAPE, pygame.K_e):
        game.events.handle_game_events(key_up(key))

    assert game.calls == []
    assert game.audio.played == []


# ── characterization: settings handlers ──────────────────────────────────────


def test_display_settings_exact_calls_per_button():
    cases = {
        "window_mode_minus_button": [
            ("cycle_window_mode", -1),
            "set_window_mode_label",
            "set_window_size_label",
        ],
        "window_mode_plus_button": [
            ("cycle_window_mode", 1),
            "set_window_mode_label",
            "set_window_size_label",
        ],
        "window_size_minus_button": [
            ("cycle_resolution", -1),
            "set_window_size_label",
        ],
        "window_size_plus_button": [
            ("cycle_resolution", 1),
            "set_window_size_label",
        ],
        "ui_scale_minus_button": [("step_ui_scale", -1)],
        "ui_scale_plus_button": [("step_ui_scale", 1)],
        "version_label_minus_button": [("set_version_label", False)],
        "version_label_plus_button": [("set_version_label", False)],
    }
    for name, expected in cases.items():
        game = FakeGame()
        game.panel_manager["display_settings"][name].clicked = True
        game.settings_screens.handle_display_settings_events(click_up())
        assert game.calls == expected, name
        # The stepper buttons use raw is_clicked: no click sound of their own.
        assert game.audio.played == [], name


def test_display_settings_reset_button_restores_the_default_ui_scale():
    game = FakeGame()
    game.panel_manager["display_settings"]["ui_scale_reset_button"].clicked = True

    game.settings_screens.handle_display_settings_events(click_up())

    assert game.calls == [
        ("set_ui_scale", DEFAULT_UI_SCALE),
        ("set_version_label", True),
    ]
    assert game.audio.played == [game.click_sound_path]


def test_display_settings_only_the_first_clicked_button_acts():
    game = FakeGame()
    for button in game.panel_manager["display_settings"].values():
        button.clicked = True

    game.settings_screens.handle_display_settings_events(click_up())

    assert game.calls == [
        ("cycle_window_mode", -1),
        "set_window_mode_label",
        "set_window_size_label",
    ]


def test_display_settings_back_button_plays_the_click_sound():
    game = FakeGame()
    game.panel_manager["display_settings"]["display_back_button"].clicked = True

    game.settings_screens.handle_display_settings_events(click_up())

    assert game.audio.played == [game.click_sound_path]


def test_display_settings_focused_steppers_ignore_space():
    game = FakeGame()
    for name in ("window_mode_minus_button", "window_size_plus_button"):
        game.panel_manager["display_settings"][name].focused = True

    game.settings_screens.handle_display_settings_events(key_up(pygame.K_SPACE))

    assert game.calls == []


def test_audio_settings_exact_calls_per_volume_button():
    cases = {
        "music_volume_plus_button": ("music", 0.6),
        "music_volume_minus_button": ("music", 0.4),
        "sfx_volume_plus_button": ("sfx", 0.6),
        "sfx_volume_minus_button": ("sfx", 0.4),
    }
    for name, (channel, expected) in cases.items():
        game = FakeGame()
        game.panel_manager["audio_settings"][name].clicked = True
        game.settings_screens.handle_audio_settings_events(click_up())
        assert game.calls == [(f"set_{channel}_label", pytest.approx(expected))]
        volume = game.audio._music if channel == "music" else game.audio._sfx
        other = game.audio._sfx if channel == "music" else game.audio._music
        assert volume == pytest.approx(expected), name
        assert other == 0.5, name
        assert game.audio.played == [], name


def test_audio_settings_volume_steps_are_unclamped_here():
    # Clamping is done by the audio layer and the label, not the handler.
    game = FakeGame()
    game.audio._sfx = 1.0
    game.panel_manager["audio_settings"]["sfx_volume_plus_button"].clicked = True

    game.settings_screens.handle_audio_settings_events(click_up())

    assert game.audio._sfx == pytest.approx(1.1)


def test_audio_settings_only_the_first_clicked_button_acts():
    game = FakeGame()
    for button in game.panel_manager["audio_settings"].values():
        button.clicked = True

    game.settings_screens.handle_audio_settings_events(click_up())

    assert game.calls == [("set_master_label", pytest.approx(1.1))]
    assert game.audio._music == game.audio._sfx == 0.5


def test_audio_settings_without_music_ignores_music_buttons():
    game = FakeGame()
    game.background_music_sound_path = None
    panel = game.panel_manager["audio_settings"]
    panel["music_volume_plus_button"].clicked = True
    panel["music_volume_minus_button"].clicked = True
    panel["sfx_volume_minus_button"].clicked = True

    game.settings_screens.handle_audio_settings_events(click_up())

    assert game.audio._music == 0.5
    assert game.calls == [("set_sfx_label", pytest.approx(0.4))]


def test_audio_settings_cancel_exact_calls():
    game = FakeGame()
    (
        game.settings_screens.old_master_volume,
        game.settings_screens.old_music_volume,
        game.settings_screens.old_sfx_volume,
    ) = 0.6, 0.2, 0.3
    game.panel_manager["audio_settings"]["cancel_button"].clicked = True

    game.settings_screens.handle_audio_settings_events(click_up())

    assert game.calls == [
        ("set_master_label", 0.6),
        ("set_music_label", 0.2),
        ("set_sfx_label", 0.3),
        ("open_panel", "settings"),
    ]
    assert game.audio.played == [game.click_sound_path]


def test_audio_settings_cancel_wins_over_save():
    game = FakeGame()
    panel = game.panel_manager["audio_settings"]
    panel["cancel_button"].clicked = True
    panel["save_button"].clicked = True

    game.settings_screens.handle_audio_settings_events(click_up())

    assert "save_audio_settings" not in game.calls


def test_settings_snapshot_happens_only_for_the_audio_button():
    game = FakeGame()
    game.audio._music, game.audio._sfx = 0.7, 0.3
    game.settings_screens.old_music_volume, game.settings_screens.old_sfx_volume = (
        0.0,
        0.0,
    )
    game.panel_manager["settings"]["display_settings_button"].clicked = True

    game.settings_screens.handle_settings_events(click_up())

    assert (
        game.settings_screens.old_music_volume,
        game.settings_screens.old_sfx_volume,
    ) == (0.0, 0.0)


# ── switching the info panel to another building ─────────────────────────────


def _open_panel_game(shown: object) -> FakeGame:
    game = FakeGame()
    game.panel_manager["game"]["info_panel"].active = True
    game.tile_selector.is_active = True
    game.info_panel.building = shown
    game.info_panel.opened = True
    return game


def test_clicking_another_building_switches_the_open_panel_to_it():
    normal = SimpleNamespace(name="house", is_booster=False)
    booster = SimpleNamespace(name="booster", is_booster=True)
    game = _open_panel_game(normal)
    game.tile_selector._selected_building = booster

    game.events.handle_game_events(click_up())

    assert game.info_panel.building is booster  # normal -> booster
    assert game.info_panel.opened is True
    assert game.audio.played == [str(game.click_sound_path)]

    game.tile_selector._selected_building = normal
    game.events.handle_game_events(click_up())

    assert game.info_panel.building is normal  # booster -> normal


def test_the_sell_button_sells_the_building_the_panel_was_switched_to():
    first = SimpleNamespace(sell_price=10, rect=pygame.Rect(0, 0, 1, 1))
    second = SimpleNamespace(sell_price=77, rect=pygame.Rect(5, 6, 7, 8))
    game = _open_panel_game(first)
    game.tile_selector._selected_building = second
    game.events.handle_game_events(click_up())

    game.tile_selector._selected_building = None
    game.panel_manager["game"]["sell_button"].clicked = True
    game.events.handle_game_events(click_up())

    assert ("remove", second) in game.calls
    assert ("earn", 77) in game.calls
    assert ("remove", first) not in game.calls


def test_a_click_on_an_empty_tile_keeps_the_panel_as_it_is():
    shown = SimpleNamespace(name="house")
    game = _open_panel_game(shown)
    game.tile_selector._selected_building = None  # the tile under the mouse is empty

    game.events.handle_game_events(click_up())

    assert game.info_panel.building is shown
    assert game.info_panel.opened is True
    assert game.info_panel.close_calls == 0
    assert game.audio.played == []


def test_a_click_on_the_panel_never_reaches_a_building_behind_it():
    shown = SimpleNamespace(name="house")
    behind = SimpleNamespace(name="behind the panel")
    game = _open_panel_game(shown)
    game.panel_manager["game"]["info_panel"].rect = pygame.Rect(0, 0, 300, 460)
    game.mouse.position = (100, 100)  # on the panel
    game.tile_selector._selected_building = behind

    game.events.handle_game_events(click_up())

    assert game.info_panel.building is shown
    assert game.audio.played == []


def test_an_open_panel_ignores_building_clicks_outside_selection_mode():
    shown = SimpleNamespace(name="house")
    game = _open_panel_game(shown)
    game.tile_selector.is_active = False
    game.tile_selector._selected_building = SimpleNamespace(name="other")

    game.events.handle_game_events(click_up())

    assert game.info_panel.building is shown


def test_only_a_mouse_up_switches_the_panel():
    shown = SimpleNamespace(name="house")
    game = _open_panel_game(shown)
    game.tile_selector._selected_building = SimpleNamespace(name="other")

    game.events.handle_game_events(key_up(pygame.K_RIGHT))

    assert game.info_panel.building is shown


def test_an_inactive_button_is_never_clicked_or_activated():
    game = FakeGame()
    button = game.panel_manager["play"]["continue_button"]
    button.clicked = True
    button.focused = True
    button.active = False

    game.events.handle_play_events(click_up())
    game.events.handle_play_events(
        pygame.event.Event(pygame.KEYUP, key=pygame.K_RETURN)
    )

    assert ("open_panel", "game") not in game.calls
    assert game.audio.played == []
