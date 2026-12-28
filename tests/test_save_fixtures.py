"""Saves made by released versions (tests/fixtures/saves/, see its README) load through
today's code, and saving them again changes nothing. A real Game, headless."""

import json
import shutil
from pathlib import Path
from unittest.mock import Mock

import pygame
import pytest

from app.game import Game
from pygamine import Database, SaveStore
from pygamine.util.localization import localization

FIXTURES = Path(__file__).parent / "fixtures" / "saves"
TABLES = ("game", "buildings", "tasks", "settings")

# What each release was made to save: STATES in fixtures/saves/make_fixture.py.
# Buildings: (level, row, column, door side, booster, held-back income).
EXPECTED = {
    "v1.0.0": dict(
        age=1,
        size=4,
        money=12345,
        done={0, 2},
        buildings={
            (3, 1, 1, "left", False, 0.25),
            (1, 2, 3, "right", False, 0.0),
            (2, 3, 2, "left", True, 0.0),
            (5, 4, 4, "right", False, 0.75),
        },
        language="tr",
        skip_intro=True,
        ui_scale=80,
        version_label=True,  # not saved yet: on by default
        volumes=(0.7, 0.4, 0.2),
    ),
    "v1.1.0": dict(
        age=2,
        size=5,
        money=54321,
        done={1},
        buildings={
            (11, 1, 5, "right", False, 0.5),
            (1, 3, 3, "left", True, 0.0),
            (5, 5, 1, "left", True, 0.0),
            (4, 4, 2, "right", False, 0.125),
        },
        language="tr",
        skip_intro=True,
        ui_scale=110,
        version_label=True,  # not saved yet: on by default
        volumes=(0.6, 0.3, 0.9),
    ),
    "v1.2.0": dict(
        age=2,
        size=6,
        money=777777,
        done={0},
        buildings={
            (7, 1, 1, "left", False, 0.9),
            (2, 2, 2, "right", False, 0.0),
            (4, 3, 4, "left", True, 0.0),
            (1, 6, 6, "right", False, 0.375),
        },
        language="en",
        skip_intro=True,
        ui_scale=125,
        version_label=False,
        volumes=(0.5, 0.8, 0.1),
    ),
}


def boot() -> Game:
    game = Game()
    game.show_splash = Mock()  # the splash plays in real time
    game._prepare_run()
    return game


def install_database(version: str) -> Database:
    """The release's database, where the game looks for its save."""
    database = Database("database")
    database.directory.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / f"sqlite_{version}.db", database.path)
    return database


def assert_session(game: Game, expected: dict) -> None:
    assert game.session.tilemap is not None
    assert (
        game.session.buildings.age_number,
        game.session.tilemap.row_count,
        game.session.player.money,
    ) == (
        expected["age"],
        expected["size"],
        expected["money"],
    )
    assert {
        (
            b.level,
            b.tile.row_number,
            b.tile.column_number,
            b.door_side,
            b.is_booster,
            b.income_fraction,
        )
        for b in game.session.buildings
    } == expected["buildings"]
    assert game.session.tasks.done == expected["done"]
    assert game.session.tasks.boost_unlocked
    assert game.has_save_data()
    assert_settings(game, expected)


def assert_settings(game: Game, expected: dict) -> None:
    assert localization.language == expected["language"]
    assert game.skip_intro is expected["skip_intro"]
    assert game.ui_scale == expected["ui_scale"]
    assert game.version_label.enabled is expected["version_label"]
    audio = game.audio
    assert (
        audio.master_volume(),
        audio.music_volume(),
        audio.sfx_volume(),
    ) == pytest.approx(expected["volumes"])


def rows(database: Database) -> dict[str, list]:
    """Every table's rows, in a fixed order (saving rewrites the buildings)."""
    return {
        table: sorted(database.execute_safely(f"SELECT * FROM {table}", True))
        for table in TABLES
    }


@pytest.mark.parametrize("version", list(EXPECTED))
def test_a_released_database_loads_as_that_release_saved_it(version):
    database = install_database(version)
    saved = rows(database)

    game = boot()

    assert_session(game, EXPECTED[version])
    game.save_game()
    after = rows(database)
    for table in ("game", "buildings", "tasks"):
        assert after[table] == saved[table]
    # Older releases had no version label column: it is added, switched on.
    old = saved["settings"][0]
    assert after["settings"] == [old + (1,) * (5 - len(old))]
    assert_session(boot(), EXPECTED[version])


def browser_fixture() -> dict[str, dict]:
    return json.loads((FIXTURES / "browser_v1.2.0.json").read_text(encoding="utf-8"))


def test_a_released_browser_save_loads_and_saves_back_unchanged(browser):
    stores = browser_fixture()
    for name, data in stores.items():
        SaveStore(name).save(data)
    text = dict(browser.localStorage.items)
    assert len(text) == 2
    # The browser has no "skip intro" setting: the splash never plays there.
    expected = EXPECTED["v1.2.0"] | {"skip_intro": False}

    game = boot()

    assert_session(game, expected)
    game.save_game()
    assert browser.localStorage.items == text  # byte for byte
    game.settings_screens.set_ui_scale(90)
    game.settings_screens.change_language("tr")
    game.settings_screens.set_version_label(True)
    assert SaveStore("highrise-settings").load() == stores["highrise-settings"] | {
        "ui_scale": 90,
        "language": "tr",
        "version_label": True,
    }


def save_audio_with_the_button(game: Game) -> None:
    game.open_panel("audio_settings")
    button = game.panel_manager["audio_settings"]["save_button"]
    game.mouse.position = button.rect.center
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        game.handle_event(pygame.event.Event(kind, button=1, pos=button.rect.center))
    assert game.panel_manager.current_panel == "settings"


@pytest.mark.parametrize("version", list(EXPECTED))
def test_what_was_changed_is_there_after_a_restart(version):
    install_database(version)
    game = boot()
    game.session.player.money += 1
    game.save_game()
    game.settings_screens.change_language("en")
    game.settings_screens.set_skip_intro(True)
    game.settings_screens.set_ui_scale(100)
    game.settings_screens.set_version_label(False)
    game.audio.set_master_volume(0.3)
    game.audio.set_music_volume(0.2)
    game.audio.set_sfx_volume(0.1)
    save_audio_with_the_button(game)

    changed = EXPECTED[version] | {
        "money": EXPECTED[version]["money"] + 1,
        "language": "en",
        "ui_scale": 100,
        "version_label": False,
        "volumes": (0.3, 0.2, 0.1),
    }
    assert_session(boot(), changed)


def test_new_game_keeps_the_settings_of_an_old_save():
    install_database("v1.2.0")
    game = boot()

    game.new_game()
    fresh = boot()

    assert (fresh.session.buildings.age_number, fresh.session.player.money) == (
        0,
        fresh.starting_money,
    )
    assert fresh.session.tilemap is not None and fresh.session.tilemap.row_count == 2
    assert not fresh.session.buildings
    assert not fresh.session.tasks.done and not fresh.session.tasks.boost_unlocked
    assert not fresh.has_save_data()
    assert_settings(fresh, EXPECTED["v1.2.0"])


# Tables as the first versions made them (make_fixture.py's OLDEST_TABLES).
OLDEST_TABLES = (
    "CREATE TABLE buildings(level INTEGER, row INTEGER, column INTEGER)",
    "CREATE TABLE settings(language TEXT, skip_intro INTEGER)",
)


@pytest.mark.parametrize("start", ["new", "oldest", "v1.0.0", "v1.1.0"])
def test_the_database_schema_is_the_one_from_before_the_save_stores(start):
    expected = json.loads((FIXTURES / "schema_base.json").read_text(encoding="utf-8"))
    if start.startswith("v"):
        database = install_database(start)
    else:
        database = Database("database")
        for ddl in OLDEST_TABLES if start == "oldest" else ():
            database.execute_safely(ddl)

    boot()

    schema = database.execute_safely(
        "SELECT sql FROM sqlite_master ORDER BY type, name", True
    )
    assert [sql for (sql,) in schema] == expected[start]
