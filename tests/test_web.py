"""Browser startup, navigation and persistence with a real game and a fake page."""

import asyncio
import json
import logging
import platform
import subprocess
import sys
import textwrap
from pathlib import Path
from unittest.mock import Mock

import pygame
import pytest
import yaml

from app.game import WEB_FPS, Game
from app.autosave import AUTOSAVE_DELAY_MS, AUTOSAVE_INTERVAL_MS
from app.storage_notices import STORAGE_NOTICE_REPEAT_MS, STORAGE_NOTICE_TEXT
from pygamine import Application
from pygamine.util.localization import tr


def boot():
    game = Game()
    game._prepare_run()
    return game


def stored(browser, name="highrise-save"):
    """The raw text the page's localStorage holds for a store, or None."""
    items = browser.localStorage.items
    return next((v for k, v in items.items() if k.endswith(f"{name}.json")), None)


def test_browser_boot_does_not_import_sqlite_or_construct_splash(browser):
    script = textwrap.dedent("""
        import builtins, platform, sys
        original = builtins.__import__
        def no_sqlite(name, *args, **kwargs):
            assert not name.startswith(("sqlite3", "pygamine.assets.database")), name
            return original(name, *args, **kwargs)
        builtins.__import__ = no_sqlite
        sys.path[:0] = ["src", "src/pygamine"]
        from types import SimpleNamespace
        from app.game import Game
        storage = SimpleNamespace(
            getItem=lambda key: None, setItem=lambda k, v: None, removeItem=lambda k: None
        )
        platform.window = SimpleNamespace(
            localStorage=storage,
            document=SimpleNamespace(fullscreenElement=None),
            eval=lambda script: None,
        )
        sys.platform = "emscripten"
        game = Game()
        game._prepare_run()
        assert not hasattr(game.saves, "database")
        assert game.splash is None
        assert "sqlite3" not in sys.modules
    """)
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stdout + result.stderr
    game = boot()
    assert not hasattr(game.saves, "database")
    assert game.splash is None
    for panel in (
        "menu",
        "play",
        "settings",
        "display_settings",
        "audio_settings",
        "game_settings",
        "credits",
        "thanks",
        "game",
    ):
        game.open_panel(panel)
        game.update()
        game.draw()


def test_async_run_initializes_world_and_releases_language_listener(
    browser, monkeypatch
):
    calls = []

    async def loop(game):
        assert game.session.tilemap is not None
        assert game.panel_manager.current_panel == "menu"
        assert game._panels_built
        calls.append(game)

    monkeypatch.setattr(Application, "run_async", loop)
    game = Game()
    cleanup = Mock(wraps=game.unwatch_language)
    monkeypatch.setattr(game, "unwatch_language", cleanup)
    asyncio.run(game.run_async())
    assert calls == [game]
    cleanup.assert_called_once()


def test_save_survives_new_game_instance_and_keeps_all_fields(browser):
    game = boot()
    game.session.buildings.age_number = 1
    game.session.add_building(3, 1, 1, "right", income_fraction=0.35)
    game.session.add_building(2, 2, 2, "left", booster=True)
    game.session.player.money = 4321
    game.session.tasks.restore({0}, True)
    game.save_game()
    game.saves.save_language("tr")
    game.saves.save_ui_scale(90)
    game.audio.set_master_volume(0.4)
    game.audio.set_music_volume(0.3)
    game.audio.set_sfx_volume(0.2)
    game.saves.save_audio_settings(0.4, 0.3, 0.2)
    restored = boot()
    _assert_the_saved_session(restored)
    restored.new_game()
    fresh = boot()
    assert fresh.session.player.money == fresh.starting_money
    assert not fresh.session.buildings
    assert fresh.saves.load_settings().language == "tr"
    assert fresh.audio.master_volume() == pytest.approx(0.4)


def _assert_the_saved_session(restored) -> None:
    """Every field test_save_survives_... saved."""
    assert restored.session.player.money == 4321
    assert restored.session.buildings.age_number == 1
    assert [
        (
            b.level,
            b.tile.row_number,
            b.tile.column_number,
            b.is_booster,
            b.income_fraction,
        )
        for b in restored.session.buildings
    ] == [(3, 1, 1, False, 0.35), (2, 2, 2, True, 0.0)]
    assert restored.session.buildings[0].door_side == "right"
    assert restored.session.tasks.done == {0}
    assert restored.session.tasks.boost_unlocked
    assert restored.ui_scale == 90
    assert restored.saves.load_settings().language == "tr"
    assert restored.audio.master_volume() == pytest.approx(0.4)
    assert restored.audio.music_volume() == pytest.approx(0.3)
    assert restored.audio.sfx_volume() == pytest.approx(0.2)


def test_exit_and_escape_stay_in_browser(browser):
    game = boot()
    game.exit = Mock(side_effect=AssertionError("browser must keep running"))
    game.open_panel("exit")
    assert game.panel_manager.current_panel == "thanks"
    game.on_exit_request()
    assert game.panel_manager.current_panel == "menu"
    game.on_exit_request()
    assert game.panel_manager.current_panel == "thanks"
    game.events.handle_thanks_events(
        pygame.event.Event(pygame.KEYUP, key=pygame.K_RETURN)
    )
    browser.open.assert_called_once_with(
        "https://umutcanekinci.itch.io/highrise", "_blank"
    )


def test_hidden_desktop_rows_cannot_be_clicked_and_stay_hidden_after_rebuild(browser):
    game = boot()
    for scale in (80, 100, 125):
        game.settings_screens.set_ui_scale(scale)
        for panel_name, prefix, handler in (
            (
                "display_settings",
                "window_size",
                game.settings_screens.handle_display_settings_events,
            ),
            (
                "game_settings",
                "skip_intro",
                game.settings_screens.handle_game_settings_events,
            ),
        ):
            panel = game.panel_manager[panel_name]
            game.mouse.position = panel[prefix + "_plus_button"].rect.center
            assert not panel[prefix + "_plus_button"].active
            assert not panel[prefix + "_entry_text"].active
            before = game.resolution, game.skip_intro
            handler(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1))
            assert (game.resolution, game.skip_intro) == before


def test_leaving_board_mid_merge_saves_finished_result_for_reload(browser):
    game = boot()
    game.session.add_building(1, 1, 1, "left", income_fraction=0.7)
    game.session.add_building(1, 1, 2, "right", income_fraction=0.8)
    game.open_panel("game")
    game.move_buildings("left")
    assert game.session.buildings.is_busy()
    game.on_exit_request()
    assert game.panel_manager.current_panel == "menu"
    restored = boot()
    assert len(restored.session.buildings) == 1
    building = restored.session.buildings[0]
    assert building.level == 2
    assert building.income_fraction == pytest.approx(0.5)
    assert restored.session.player.money == game.starting_money + 1
    assert not restored.session.buildings.is_busy()


def test_thanks_clears_old_frame_pixels(browser):
    game = boot()
    game.open_panel("exit")
    game.cloud_animation.clear()
    game.window.fill("magenta")
    game.draw()
    assert game.window.get_at((0, 0)) == pygame.Color("yellow")


def press_f11(game):
    game._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))


def test_f11_asks_the_browser_for_fullscreen_and_labels_the_mode_once_it_is_in(browser):
    game = boot()
    press_f11(game)
    assert browser.fullscreen_requests == [True]
    assert game.notice_slot.text == ""  # the browser has not answered yet
    browser.settle()
    game.update()
    game._poll_web_fullscreen()  # the engine's per-frame poll
    assert game.notice_slot.text == tr("window_mode.fullscreen")
    press_f11(game)
    assert browser.fullscreen_requests == [True, False]


def test_a_refused_fullscreen_request_shows_no_label(browser):
    game = boot()
    press_f11(game)
    browser.reject()
    game._poll_web_fullscreen()
    assert game.notice_slot.text == ""
    assert game.window_mode == "windowed"


def test_the_display_page_shows_the_requested_fullscreen_state(browser):
    game = boot()
    game.open_panel("display_settings")
    game.clock = Mock(get_time=lambda: 0)
    entry = game.panel_manager["display_settings"]["window_mode_entry_text"]
    game.update()
    assert entry.text == tr("common.disabled")
    game.cycle_window_mode()  # the page's own window mode arrows
    game.update()
    assert entry.text == tr("common.enabled")  # the request, before the browser answers
    browser.reject()
    game._poll_web_fullscreen()
    game.update()
    assert entry.text == tr("common.disabled")


def test_leaving_fullscreen_with_the_browsers_own_escape_updates_the_display_page(
    browser,
):
    game = boot()
    game.open_panel("display_settings")
    game.clock = Mock(get_time=lambda: 0)
    entry = game.panel_manager["display_settings"]["window_mode_entry_text"]
    game.cycle_window_mode()
    browser.settle()
    game._poll_web_fullscreen()  # the request is over: the browser's state counts
    game.update()
    assert entry.text == tr("common.enabled")

    browser.document.fullscreenElement = None  # Esc: no request of ours is pending
    browser.pygamineFullscreen.changed = True
    game.update()

    assert game.window_mode == "windowed"
    assert entry.text == tr("common.disabled")


def test_empty_expanded_board_can_continue_after_reload(browser):
    game = boot()
    game.session.player.money = 10000
    game.expand()
    game.save_game()
    restored = boot()
    assert restored.has_save_data()
    restored.play()
    assert restored.panel_manager.current_panel == "play"
    assert restored.session.tilemap.row_count == 3
    assert restored.session.player.money == game.session.player.money


def motion_steps_per_second(game, frames, frame_ms):
    """Counts the frame-count motion steps (buildings, both kinds of clouds) over `frames`
    simulated frames of `frame_ms` each on the game panel."""
    game.open_panel("game")
    game.clock = Mock(get_time=lambda: frame_ms)
    counts = {"buildings": 0, "clouds": 0, "transition_clouds": 0}
    for key, owner in (
        ("buildings", game.session.buildings),
        ("clouds", game.panel_manager["game"]["clouds"]),
        ("transition_clouds", game.cloud_animation),
    ):

        def count(key=key):
            counts[key] += 1

        owner.update = count
    for _ in range(frames):
        game.update()
    return counts


def test_the_browser_steps_motion_at_its_own_rate_per_second(browser, monkeypatch):
    web_game = boot()
    rate = web_game.settings["window"]["web_motion_fps"]
    web = motion_steps_per_second(web_game, WEB_FPS, 1000 / WEB_FPS)
    monkeypatch.setattr(sys, "platform", "win32")
    fps = web_game.settings["window"]["fps"]
    desktop = motion_steps_per_second(boot(), fps, 1000 / fps)
    # The desktop steps the buildings twice an update (the panel's and the world's own), at its
    # own cap; the browser steps the same way at `web_motion_fps` (they are separate settings:
    # the desktop cap is the speed the game really ran at under pygamine 1.0, the browser's
    # rate is what it has always run).
    assert desktop == {
        "buildings": 2 * fps,
        "clouds": fps,
        "transition_clouds": fps,
    }
    expected = {
        "buildings": 2 * rate,
        "clouds": rate,
        "transition_clouds": rate,
    }
    for key, steps in expected.items():
        assert abs(web[key] - steps) <= 2, (key, web, expected)


def test_a_long_stall_does_not_make_the_browser_catch_up_for_ever(browser):
    game = boot()
    counts = motion_steps_per_second(game, 1, 60_000)
    assert counts["transition_clouds"] <= 9


@pytest.mark.parametrize("raw", ["{broken", "[]", "null"])
def test_unreadable_save_is_kept_until_an_explicit_new_game(browser, raw, caplog):
    path = boot().saves.board_store.path.as_posix()
    browser.localStorage.setItem(f"pygamine:{path}", raw)
    with caplog.at_level(logging.WARNING):
        restored = boot()
    assert "unreadable" in caplog.text
    assert restored.saves.save_is_invalid
    game_notice(restored, "storage.invalid_save")
    assert not restored.session.buildings
    assert restored.has_save_data()
    restored.play()
    assert restored.panel_manager.current_panel == "play"
    assert not restored.panel_manager["play"]["continue_button"].active
    restored.save_game()
    assert browser.localStorage.getItem(f"pygamine:{path}") == raw
    restored.new_game()
    assert not restored.saves.save_is_invalid
    assert restored.panel_manager["play"]["continue_button"].active
    assert browser.localStorage.getItem(f"pygamine:{path}") is None


def test_damaged_values_are_held_to_valid_ones_before_the_board_changes(browser):
    game = boot()
    game.saves.board_store.save(
        {
            "age": 999,
            "size": 999999,
            "money": None,
            "buildings": [
                {"row": 1, "column": 1, "level": 1},
                {"row": 2, "level": 1},  # no column
                {"row": 1, "column": 1, "level": 2},  # same tile again
                {"row": 9, "column": 9, "level": 1},  # off the board
                {"row": 2, "column": 2, "level": 99, "income_fraction": "x"},
                "bad",
            ],
        }
    )
    game.saves.settings_store.save(
        {"master_volume": None, "music_volume": "bad", "sfx_volume": []}
    )
    restored = boot()
    assert (
        restored.session.buildings.age_number
        == restored.session.buildings.max_age_number
    )
    assert restored.session.tilemap.row_count == restored.session.max_size
    assert restored.session.player.money == restored.starting_money
    assert [
        (b.tile.row_number, b.tile.column_number) for b in restored.session.buildings
    ] == [
        (1, 1),
        (2, 2),
    ]
    assert restored.session.buildings[1].level == restored.session.max_building_level
    assert restored.audio.master_volume() == 1.0
    assert restored.audio.music_volume() == restored.default_music_volume
    assert restored.audio.sfx_volume() == restored.default_sfx_volume


def test_bad_task_indices_are_dropped_and_the_good_one_kept(browser):
    boot().saves.board_store.save({"tasks_done": [0, "bad", {}, None, True, -1, 999]})
    assert boot().session.tasks.done == {0}


def test_corrupt_settings_are_logged_and_the_game_still_starts(browser, caplog):
    game = boot()
    path = game.saves.settings_store.path.as_posix()
    browser.localStorage.setItem(f"pygamine:{path}", "{broken")
    with caplog.at_level(logging.WARNING):
        restored = boot()
    assert "settings are unreadable" in caplog.text
    assert restored.ui_scale == restored.saves.load_settings().ui_scale


def test_board_changes_save_after_a_short_wait(browser, monkeypatch):
    now = {"t": 10_000}
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now["t"])
    game = boot()
    game.open_panel("game")
    game.create_building()
    game.create_building()  # joins the first wait: one write
    assert stored(browser) is None
    game.update()
    assert stored(browser) is None
    now["t"] += AUTOSAVE_DELAY_MS
    game.update()
    assert len(json.loads(stored(browser))["buildings"]) == 2
    building = game.session.buildings[0]
    game.info_panel.building = building
    game.events._sell(building)
    now["t"] += AUTOSAVE_DELAY_MS
    game.update()
    assert len(json.loads(stored(browser))["buildings"]) == 1


def test_autosave_waits_for_a_merge_to_finish(browser, monkeypatch):
    now = {"t": 10_000}
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now["t"])
    game = boot()
    game.session.add_building(1, 1, 1, "left")
    game.session.add_building(1, 1, 2, "right")
    game.open_panel("game")
    game.move_buildings("left")
    game.request_autosave()
    now["t"] += AUTOSAVE_DELAY_MS
    assert game.session.buildings.is_busy()
    game._autosave_if_due()
    assert stored(browser) is None
    for _ in range(600):
        game.update()
        if not game.session.buildings.is_busy():
            break
    game.update()
    assert [b["level"] for b in json.loads(stored(browser))["buildings"]] == [2]


def game_notice(game, key):
    """Runs a frame's update and asserts the shared slot shows the storage notice `key`."""
    game.update()
    assert game.notice_slot.text == tr(key)
    assert game.notice_slot.owner is game.notice


def test_refused_write_shows_the_notice_again_only_after_a_minute(browser, monkeypatch):
    now = {"t": 10_000}
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now["t"])
    game = boot()
    game.session.add_building(1, 1, 1, "left")
    game.save_game()
    before = stored(browser)
    original = browser.localStorage.setItem
    monkeypatch.setattr(
        browser.localStorage, "setItem", Mock(side_effect=RuntimeError("quota"))
    )
    game.session.player.money += 5
    game.save_game()
    assert stored(browser) == before
    game_notice(game, "storage.unavailable")
    shown = Mock(wraps=game.notice.show)
    monkeypatch.setattr(game.notice, "show", shown)
    _assert_repeated_only_after_a_minute(game, shown, now)
    monkeypatch.setattr(browser.localStorage, "setItem", original)
    _assert_the_warning_stopped(browser, game, shown, now)
    monkeypatch.setattr(
        browser.localStorage, "setItem", Mock(side_effect=RuntimeError("quota"))
    )
    game.session.player.money += 1
    game.save_game()  # a new failure is news again, at once
    game.update()
    shown.assert_called_once()


def _assert_repeated_only_after_a_minute(game, shown, now) -> None:
    """While writes are refused the warning comes back once a minute, no sooner."""
    now["t"] += STORAGE_NOTICE_REPEAT_MS - 1
    game.save_game()  # still refused, but the player was told a moment ago
    game.update()
    shown.assert_not_called()
    now["t"] += 1
    game.save_game()  # still refused, and a minute has passed
    game.update()
    shown.assert_called_once_with(
        "storage.unavailable", STORAGE_NOTICE_TEXT["storage.unavailable"]
    )
    shown.reset_mock()
    now["t"] += STORAGE_NOTICE_REPEAT_MS - 1
    game.save_game()  # the minute counts from the last showing
    game.update()
    shown.assert_not_called()


def _assert_the_warning_stopped(browser, game, shown, now) -> None:
    """Once a save works again the warning is gone and is not repeated."""
    game.save_game()  # works: nothing applies any more
    assert json.loads(stored(browser))["money"] == game.session.player.money
    game.update()
    now["t"] += STORAGE_NOTICE_REPEAT_MS
    game.save_game()
    game.update()
    shown.assert_not_called()  # it stopped applying: nothing to repeat
    assert game.notice_slot.opacity() == 0


def test_a_warning_on_screen_is_hidden_when_a_later_save_works(browser, monkeypatch):
    game = boot()
    original = browser.localStorage.setItem
    monkeypatch.setattr(
        browser.localStorage, "setItem", Mock(side_effect=RuntimeError("quota"))
    )
    game.save_game()
    game_notice(game, "storage.unavailable")

    monkeypatch.setattr(browser.localStorage, "setItem", original)
    game.save_game()

    assert game.notice_slot.text == ""
    assert game.notice_slot.opacity() == 0


def test_a_kept_unreadable_save_and_a_refused_write_show_one_after_the_other(
    browser, monkeypatch
):
    now = {"t": 10_000}
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now["t"])
    path = boot().saves.board_store.path.as_posix()
    browser.localStorage.setItem(f"pygamine:{path}", "{broken")
    game = boot()
    game.saves.storage_ok = False
    game._show_storage_notice()

    game_notice(game, "storage.unavailable")  # the worse news first
    now["t"] += 1_000
    game.update()
    assert game.notice_slot.text == tr("storage.unavailable")  # still on screen
    now["t"] += 10_000
    game_notice(game, "storage.invalid_save")  # then the other, not lost
    now["t"] += 10_000
    game.update()
    assert (
        game.notice_slot.opacity() == 0
    )  # and nothing is shown until a minute has passed
    game._show_storage_notice()
    game.update()
    assert game.notice_slot.opacity() == 0
    now["t"] += STORAGE_NOTICE_REPEAT_MS
    game._show_storage_notice()  # both are due again, the worse news first
    game_notice(game, "storage.unavailable")


def test_the_english_fallbacks_of_the_storage_notices_equal_the_language_file():
    english = yaml.safe_load(Path("config/lang/en.yaml").read_text(encoding="utf-8"))

    assert set(STORAGE_NOTICE_TEXT) == {
        f"storage.{name}" for name in english["storage"]
    }
    for key, text in STORAGE_NOTICE_TEXT.items():
        assert text == english["storage"][key.split(".")[1]]


def test_the_storage_notice_comes_after_the_engines_private_window_notice(browser):
    game = boot()
    game.saves.storage_ok = False
    game._show_storage_notice()
    game.notice.show("notice.private_window", "engine")  # the first frame's notice
    game_notice(game, "storage.unavailable")  # the newest message wins


def test_idle_income_is_saved_by_the_periodic_check(browser, monkeypatch):
    now = {"t": 10_000}
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now["t"])
    game = boot()
    game.open_panel("game")
    game.update()
    assert stored(browser) is None  # nothing changed: no write
    game.session.player.money += 77  # a payout: nobody asked for a save
    now["t"] += AUTOSAVE_INTERVAL_MS
    game.update()
    assert json.loads(stored(browser))["money"] == game.session.player.money
    writes = Mock(wraps=game.saves.board_store.save)
    monkeypatch.setattr(game.saves.board_store, "save", writes)
    now["t"] += AUTOSAVE_INTERVAL_MS
    game.update()
    writes.assert_not_called()  # unchanged since the last save


def test_a_move_without_a_merge_is_saved(browser, monkeypatch):
    now = {"t": 10_000}
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now["t"])
    game = boot()
    game.session.add_building(1, 1, 1, "left")
    game.open_panel("game")
    game.move_buildings("right")
    for _ in range(600):
        game.update()
        if not game.session.buildings.is_busy():
            break
    now["t"] += AUTOSAVE_DELAY_MS
    game.update()
    assert json.loads(stored(browser))["buildings"][0]["column"] == 2


def test_blocked_storage_shows_the_notice_even_though_saving_seems_to_work(
    browser, monkeypatch
):
    class Blocked:
        document = browser.document

        def eval(self, script):
            pass

        @property
        def localStorage(self):  # noqa: N802
            raise RuntimeError("SecurityError")

    monkeypatch.setattr(platform, "window", Blocked())
    game = boot()
    game_notice(game, "storage.unavailable")
    game.save_game()  # SaveStore keeps it in memory: the read-back matches
    assert game.saves.board_store.load()["money"] == game.session.player.money


def test_a_new_game_does_not_read_the_stored_settings_again(browser, monkeypatch):
    game = boot()
    game.audio.set_music_volume(0.3)
    game.saves.save_audio_settings(1.0, 0.3, 1.0)
    reads = Mock(wraps=game.saves.settings_store.load)
    monkeypatch.setattr(game.saves.settings_store, "load", reads)
    game.new_game()
    reads.assert_not_called()
    assert game.audio.music_volume() == pytest.approx(0.3)


def test_a_hidden_continue_is_out_of_the_play_menus_navigation(browser):
    game = boot()
    game.saves.board_store.save({"age": 0})
    path = game.saves.board_store.path.as_posix()
    browser.localStorage.setItem(f"pygamine:{path}", "{broken")
    game = boot()
    controller = game.menu_controllers["play"]
    panel = game.panel_manager["play"]
    assert panel["continue_button"] not in controller.buttons
    assert controller.focused is panel["new_game_button"]
    game.new_game()  # replaces the unreadable save: Continue is back, first in line
    assert controller.buttons[0] is panel["continue_button"]
    assert controller.focused is panel["continue_button"]
    assert not panel["new_game_button"].focused
