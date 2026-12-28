"""Saving and loading on desktop: `Game.load_data` / `save_game` / `delete_data` over
`SqliteSaves` on a real pygamine.Database in pytest's tmp_path, so round-trips run real SQL
rather than a mocked connection. FakeGame is a Game with only what saving uses; its session
is a real GameSession that also logs the buildings it adds."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest


from app.autosave import Autosave
from app.game import Game
from app.saves import BuildingRecord, GameSettings, SaveData, Volumes
from app.sqlite_saves import SqliteSaves
from app.storage_notices import StorageNotices
from gameplay.buildings import sprites
from gameplay.buildings.door_side import DOOR_SIDES, default_door_side
from ui.ui_scale import DEFAULT_UI_SCALE
from gameplay.buildings.boosters import BoosterConfig
from gameplay.buildings.building import AGES, Building, Buildings
from gameplay.session import GameSession
from gameplay.tasks import TasksConfig
from pygamine import Database


class FakeAudio:
    def __init__(self, music=0.5, sfx=0.5):
        self._master = 1.0
        self._music = music
        self._sfx = sfx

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


class RecordingSession(GameSession):
    """The real session, logging every building it adds into `calls`."""

    def __init__(self, calls: list, max_size: int) -> None:
        super().__init__(
            Buildings(boosters=BoosterConfig.load(AGES)),
            TasksConfig.load(AGES, 11, 49),
            max_size=max_size,
            max_building_level=11,
        )
        self.calls = calls

    def add_building(
        self, level, row, column, door_side=None, *, booster=False, income_fraction=0.0
    ):
        self.calls.append(("add_building", level, row, column))
        return super().add_building(
            level,
            row,
            column,
            door_side,
            booster=booster,
            income_fraction=income_fraction,
        )


class FakeGame(Game):
    def __init__(
        self,
        tmp_path,
        assets,
        *,
        starting_money=500,
        default_music=0.5,
        default_sfx=0.5,
        max_size=7,
    ):
        # Not Game.__init__: no window, assets or panels.
        self.saves = SqliteSaves(
            Database("test_persistence", directory=str(tmp_path)),
            starting_money,
            Volumes(default_music, default_sfx),
        )
        self._autosave = Autosave()
        self._storage_notices = StorageNotices(Mock(), Mock())
        self.starting_money = starting_money
        self.default_music_volume = default_music
        self.default_sfx_volume = default_sfx
        self.audio = FakeAudio(default_music, default_sfx)
        self.calls: list = []
        self.session = RecordingSession(self.calls, max_size)
        self.tile_selector = SimpleNamespace(tilemap=None)

    def save_audio(self) -> None:
        audio = self.audio
        self.saves.save_audio_settings(
            audio.master_volume(), audio.music_volume(), audio.sfx_volume()
        )


def use_board(game, size=3):
    """Loads a new game's board, made `size` tiles wide."""
    game.saves.load()
    game.saves.database.execute_safely(
        "UPDATE game SET size=?, money=0", params=(size,)
    )
    game.load_data()


def insert_building_row(game, level, row, column):
    game.saves.database.execute_safely(
        "INSERT INTO buildings(level, row, column) VALUES (?, ?, ?)",
        params=(level, row, column),
    )


# ── init / seed ──────────────────────────────────────────────────────────────


def test_loading_the_settings_creates_empty_tables(tmp_path, assets):
    game = FakeGame(tmp_path, assets)

    game.saves.load_settings()

    assert game.saves.database.execute_safely("SELECT * FROM game", True) == []
    assert game.saves.database.execute_safely("SELECT * FROM buildings", True) == []


def test_the_first_load_seeds_a_new_games_row(tmp_path, assets):
    game = FakeGame(tmp_path, assets, starting_money=777)

    data = game.saves.load()

    assert data == SaveData(0, 2, 777, (), frozenset(), False, Volumes(0.5, 0.5))
    assert data.volumes == Volumes(0.5, 0.5)
    assert game.saves.database.execute_safely("SELECT * FROM game", True) == [
        (0, 2, 777, 0.5, 0.5)
    ]


def test_later_loads_keep_the_existing_row(tmp_path, assets):
    FakeGame(tmp_path, assets, starting_money=100).saves.load()
    game = FakeGame(tmp_path, assets, starting_money=999)

    game.saves.load()

    assert game.saves.database.execute_safely("SELECT money FROM game", True) == [
        (100,)
    ]


# ── age tasks ─────────────────────────────────────────────────────────────────


def test_the_task_state_round_trips_through_a_save(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.load_data()
    game.session.tasks.restore({1}, False)
    game.save_game()

    other = FakeGame(tmp_path, assets)
    other.load_data()

    assert other.session.tasks.done == {1}
    assert not other.session.tasks.boost_unlocked


def test_an_unlocked_boost_is_saved(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.load_data()
    game.session.tasks.restore({0, 1}, True)
    game.save_game()

    other = FakeGame(tmp_path, assets)
    other.load_data()

    assert other.session.tasks.boost_unlocked
    assert other.session.tasks.done == {0, 1}


def _old_game_table(game, age_number) -> None:
    """The database as the version before age tasks left it: no tasks table."""
    game.saves.database.execute_safely(
        "CREATE TABLE game(age_number INTEGER, size INTEGER, money INTEGER, "
        "music_volume INTEGER, sfx_volume INTEGER)"
    )
    game.saves.database.execute_safely(
        "INSERT INTO game VALUES (?, 3, 100, 1, 1)", params=(age_number,)
    )


def test_a_save_from_before_age_tasks_starts_fresh_with_boost_locked_in_age_one(
    tmp_path, assets
):
    game = FakeGame(tmp_path, assets)
    _old_game_table(game, 0)

    game.load_data()

    assert game.session.tasks.done == frozenset()
    assert not game.session.tasks.boost_unlocked


def test_a_save_from_before_age_tasks_past_the_first_age_has_boost_unlocked(
    tmp_path, assets
):
    game = FakeGame(tmp_path, assets)
    _old_game_table(game, 2)

    game.load_data()

    assert game.session.tasks.boost_unlocked
    assert game.session.tasks.done == frozenset()


def test_damaged_saved_task_numbers_are_dropped(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.saves.load_settings()
    game.saves.database.execute_safely("UPDATE tasks SET done='0,x,,9,-1'")

    game.load_data()

    assert game.session.tasks.done == {0}


def test_delete_data_resets_the_tasks(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.load_data()
    game.session.tasks.restore({0, 1}, True)
    game.save_game()

    game.delete_data()
    game.load_data()

    assert game.session.tasks.done == frozenset()
    assert not game.session.tasks.boost_unlocked


# ── load_data (top-level orchestrator) ──────────────────────────────────────


def test_load_data_bootstraps_a_brand_new_database_end_to_end(tmp_path, assets):
    game = FakeGame(tmp_path, assets, starting_money=250)

    game.load_data()

    assert game.session.player.money == 250
    assert game.session.tilemap is not None
    assert (game.session.tilemap.row_count, game.session.tilemap.column_count) == (2, 2)
    assert game.session.buildings == []


def test_load_data_restores_a_previously_saved_game(tmp_path, assets):
    seed = FakeGame(tmp_path, assets, starting_money=250)
    seed.load_data()
    seed.session.player.money = 999
    seed.session.buildings.age_number = 2
    seed.session.buildings.append(
        Building(3, 2, seed.session.tilemap[0][0], door_side="left", on_payout=None)
    )
    seed.save_game()

    game = FakeGame(tmp_path, assets, starting_money=250)
    game.load_data()

    assert game.session.player.money == 999
    assert game.session.buildings.age_number == 2
    assert len(game.session.buildings) == 1
    assert game.session.buildings[0].level == 3


def test_a_save_stores_the_age_number_and_loads_the_matching_new_age_name(
    tmp_path, assets
):
    # The age keys were renamed (rock, sand, stone -> brick, modern, glass) in issue #124: a save
    # holds only the age number, so every old save keeps its age.
    for number, name in enumerate(["wood", "brick", "modern", "glass"]):
        folder = tmp_path / name
        seed = FakeGame(folder, assets)
        seed.load_data()
        seed.session.buildings.age_number = number
        seed.session.buildings.append(
            Building(
                2, number, seed.session.tilemap[0][0], door_side="left", on_payout=None
            )
        )
        seed.save_game()

        game = FakeGame(folder, assets)
        game.load_data()

        assert game.session.buildings.age_number == number
        assert [b.age for b in game.session.buildings] == [name]
        assert game.session.buildings[0].sprite is sprites.game_sprite(name, 2)


# ── applying a save ─────────────────────────────────────────────────────────


def test_a_loaded_save_is_applied_to_the_game(tmp_path, assets):
    game = FakeGame(tmp_path, assets, max_size=7)
    record = BuildingRecord(3, 2, 4, "left", False, 0.25)

    game._apply_save(
        SaveData(3, 4, 250, (record,), frozenset(), True, Volumes(0.6, 0.2))
    )

    assert game.session.player.money == 250
    assert game.audio.music_volume() == 0.6
    assert game.audio.sfx_volume() == 0.2
    assert game.session.tilemap is not None
    assert (game.session.tilemap.row_count, game.session.tilemap.column_count) == (4, 4)
    assert game.tile_selector.tilemap is game.session.tilemap
    assert game.session.buildings.age_number == 3
    assert game.session.tasks.boost_unlocked
    assert game._capture_save().buildings == (record,)


# ── load_buildings ───────────────────────────────────────────────────────────


def test_load_buildings_restores_valid_rows_within_the_grid(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    use_board(game)
    insert_building_row(game, 2, 1, 1)
    insert_building_row(game, 1, 3, 3)

    game.load_data()

    assert len(game.session.buildings) == 2
    assert ("add_building", 2, 1, 1) in game.calls
    assert ("add_building", 1, 3, 3) in game.calls


def test_load_buildings_deletes_out_of_bounds_rows_instead_of_restoring_them(
    tmp_path, assets
):
    game = FakeGame(tmp_path, assets)
    use_board(game)  # rows and columns are 1..3
    insert_building_row(game, 1, 99, 99)  # out of bounds

    game.load_data()

    assert game.session.buildings == []
    assert game.calls == []
    remaining = game.saves.database.execute_safely("SELECT * FROM buildings", True)
    assert remaining == []  # the bad row was deleted, not silently kept


def test_load_buildings_clears_any_existing_in_memory_buildings_first(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    use_board(game)
    game.session.buildings.append(
        Building(1, 0, game.session.tilemap[0][0], door_side="left", on_payout=None)
    )  # stale in-memory state

    game.load_data()

    assert game.session.buildings == []  # no rows in the db -> cleared, not left stale


# ── save / delete ────────────────────────────────────────────────────────────


def test_save_audio_settings_persists_current_volumes(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.saves.load()
    game.audio.set_music_volume(0.42)
    game.audio.set_sfx_volume(0.13)

    game.save_audio()

    row = game.saves.database.execute_safely(
        "SELECT music_volume, sfx_volume FROM game", True
    )
    assert row == [(0.42, 0.13)]


def test_save_game_persists_state_and_buildings(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    use_board(game)
    game.session.player.money = 900
    game.session.buildings.age_number = 2
    game.session.buildings.append(
        Building(3, 2, game.session.tilemap[1][1], door_side="left", on_payout=None)
    )

    game.save_game()

    game_row = game.saves.database.execute_safely(
        "SELECT age_number, size, money FROM game", True
    )
    assert game_row == [(2, 3, 900)]
    building_rows = game.saves.database.execute_safely(
        "SELECT level, row, column FROM buildings", True
    )
    assert building_rows == [(3, 2, 2)]


def test_save_mid_merge_saves_the_finished_merge(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    use_board(game)
    game.session.add_building(1, 1, 1)
    game.session.add_building(1, 1, 2)
    game.session.buildings.move("left", game.session.tilemap, 10)
    assert game.session.buildings.is_busy()

    game.save_game()

    building_rows = game.saves.database.execute_safely(
        "SELECT level, row, column FROM buildings", True
    )
    assert building_rows == [(2, 1, 1)]
    assert [b.level for b in game.session.buildings] == [2]


def test_save_game_replaces_rather_than_accumulates_building_rows(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    use_board(game)
    game.session.buildings.append(
        Building(1, 0, game.session.tilemap[0][0], door_side="left", on_payout=None)
    )
    game.save_game()

    game.session.buildings.clear()
    game.session.buildings.append(
        Building(2, 0, game.session.tilemap[2][2], door_side="left", on_payout=None)
    )
    game.save_game()

    building_rows = game.saves.database.execute_safely(
        "SELECT level, row, column FROM buildings", True
    )
    assert building_rows == [(2, 3, 3)]


def test_delete_data_resets_the_game_row_and_clears_buildings(tmp_path, assets):
    game = FakeGame(tmp_path, assets, starting_money=500)
    use_board(game)
    game.session.buildings.append(
        Building(1, 0, game.session.tilemap[0][0], door_side="left", on_payout=None)
    )
    game.save_game()

    game.delete_data()

    game_row = game.saves.database.execute_safely(
        "SELECT age_number, size, money FROM game", True
    )
    assert game_row == [(0, 2, 500)]
    building_rows = game.saves.database.execute_safely("SELECT * FROM buildings", True)
    assert building_rows == []


# ── settings (language, skip intro) ──────────────────────────────────────────


def test_settings_default_to_english_with_the_intro_shown(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.saves.load_settings()

    assert game.saves.load_settings() == GameSettings(
        "en", False, DEFAULT_UI_SCALE, 1.0
    )


def test_settings_round_trip_through_the_database(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.saves.load_settings()

    game.saves.save_language("tr")
    game.saves.save_skip_intro(True)
    game.saves.save_ui_scale(80)

    reopened = FakeGame(tmp_path, assets)
    reopened.saves.load_settings()
    assert reopened.saves.load_settings() == GameSettings("tr", True, 80, 1.0)


def test_init_database_keeps_saved_settings(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.saves.load_settings()
    game.saves.save_language("tr")

    game.saves.load_settings()

    assert game.saves.load_settings().language == "tr"


def test_a_save_from_before_the_settings_existed_loads_with_defaults(tmp_path, assets):
    old = FakeGame(tmp_path, assets, starting_money=321)
    old.saves.database.execute_safely(
        "CREATE TABLE game(age_number INTEGER, size INTEGER, money INTEGER, "
        "music_volume INTEGER, sfx_volume INTEGER)"
    )
    old.saves.database.execute_safely(
        "INSERT INTO game VALUES(?, ?, ?, ?, ?)", params=(1, 3, 321, 0.5, 0.5)
    )

    old.load_data()

    assert old.session.player.money == 321
    assert old.saves.load_settings() == GameSettings("en", False, DEFAULT_UI_SCALE, 1.0)


def test_new_game_data_reset_keeps_the_settings(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.load_data()
    game.saves.save_language("tr")
    game.saves.save_skip_intro(True)
    game.saves.save_ui_scale(110)

    game.delete_data()

    assert game.saves.load_settings() == GameSettings("tr", True, 110, 1.0)


def test_a_settings_table_from_before_the_ui_scale_gets_the_column_and_keeps_its_row(
    tmp_path, assets
):
    old = FakeGame(tmp_path, assets)
    old.saves.database.execute_safely(
        "CREATE TABLE settings(language TEXT, skip_intro INTEGER)"
    )
    old.saves.database.execute_safely("INSERT INTO settings VALUES('tr', 1)")

    old.saves.load_settings()

    assert old.saves.load_settings() == GameSettings("tr", True, DEFAULT_UI_SCALE, 1.0)
    old.saves.save_ui_scale(125)
    assert old.saves.load_settings().ui_scale == 125


def test_init_database_keeps_a_saved_ui_scale(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.saves.load_settings()
    game.saves.save_ui_scale(90)

    game.saves.load_settings()

    assert game.saves.load_settings().ui_scale == 90


def test_an_unknown_saved_ui_scale_loads_as_the_default(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.saves.load_settings()
    game.saves.save_ui_scale(33)

    assert game.saves.load_settings().ui_scale == DEFAULT_UI_SCALE


# ── master volume ────────────────────────────────────────────────────────────


def test_the_master_volume_defaults_to_full(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.saves.load_settings()

    assert game.saves.load_settings().master_volume == 1.0


def test_saving_the_audio_settings_keeps_the_master_volume_across_a_restart(
    tmp_path, assets
):
    game = FakeGame(tmp_path, assets)
    game.load_data()
    game.audio.set_master_volume(0.3)

    game.save_audio()

    reopened = FakeGame(tmp_path, assets)
    reopened.saves.load_settings()
    assert reopened.saves.load_settings().master_volume == 0.3


def test_new_game_data_reset_keeps_the_master_volume(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.load_data()
    game.audio.set_master_volume(0.3)
    game.save_audio()

    game.delete_data()

    assert game.saves.load_settings().master_volume == 0.3


def test_a_settings_table_from_before_the_master_volume_gets_the_column(
    tmp_path, assets
):
    old = FakeGame(tmp_path, assets)
    old.saves.database.execute_safely(
        "CREATE TABLE settings(language TEXT, skip_intro INTEGER, "
        "ui_scale INTEGER NOT NULL DEFAULT 100)"
    )
    old.saves.database.execute_safely("INSERT INTO settings VALUES('tr', 1, 110)")

    old.saves.load_settings()

    assert old.saves.load_settings() == GameSettings("tr", True, 110, 1.0)


def test_door_sides_are_saved_and_loaded(tmp_path, assets):
    seed = FakeGame(tmp_path, assets)
    seed.load_data()
    tiles = seed.session.tilemap
    seed.session.buildings.append(
        Building(2, 0, tiles[0][0], door_side="right", on_payout=None)
    )
    seed.session.buildings.append(
        Building(1, 0, tiles[1][1], door_side="left", on_payout=None)
    )
    seed.save_game()

    game = FakeGame(tmp_path, assets)
    game.load_data()

    assert {(b.level, b.door_side) for b in game.session.buildings} == {
        (2, "right"),
        (1, "left"),
    }


def test_a_save_from_before_door_sides_is_migrated_with_a_fixed_default(
    tmp_path, assets
):
    game = FakeGame(tmp_path, assets)
    # The buildings table as older versions created it: no door_side column.
    game.saves.database.execute_safely(
        "CREATE TABLE buildings(level INTEGER, row INTEGER, column INTEGER)"
    )
    game.saves.database.execute_safely(
        "INSERT INTO buildings(level, row, column) VALUES (2, 1, 1), (1, 1, 2)"
    )

    game.load_data()

    columns = game.saves.database.execute_safely("PRAGMA table_info(buildings)", True)
    assert [c[1] for c in columns] == [
        "level",
        "row",
        "column",
        "door_side",
        "booster",
        "income_fraction",
    ]
    sides = {
        (b.tile.row_number, b.tile.column_number): b.door_side
        for b in game.session.buildings
    }
    assert sides == {(1, 1): default_door_side(1, 1), (1, 2): default_door_side(1, 2)}
    assert set(sides.values()) == set(DOOR_SIDES)

    # A second start gives the same sides.
    again = FakeGame(tmp_path, assets)
    again.load_data()
    assert {
        (b.tile.row_number, b.tile.column_number): b.door_side
        for b in again.session.buildings
    } == sides


def test_an_unknown_saved_door_side_falls_back_to_the_default(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    use_board(game)
    game.saves.database.execute_safely(
        "INSERT INTO buildings(level, row, column, door_side) VALUES (1, 2, 2, 'sideways')"
    )

    game.load_data()

    assert game.session.buildings[0].door_side == default_door_side(2, 2)


def test_a_saved_level_outside_the_recipes_is_held_to_the_valid_range(
    tmp_path, assets, caplog
):
    game = FakeGame(tmp_path, assets)
    use_board(game)
    insert_building_row(game, 0, 1, 1)
    insert_building_row(game, 12, 1, 2)
    insert_building_row(game, 5, 1, 3)

    with caplog.at_level("WARNING"):
        game.load_data()

    levels = {
        (b.tile.row_number, b.tile.column_number): b.level
        for b in game.session.buildings
    }
    assert levels == {(1, 1): 1, (1, 2): 11, (1, 3): 5}
    assert len(caplog.records) == 2  # the two bad rows, not the valid one


# ── boosters (issue #51) ─────────────────────────────────────────────────────


def test_boosters_are_saved_and_loaded(tmp_path, assets):
    seed = FakeGame(tmp_path, assets)
    seed.load_data()
    tiles = seed.session.tilemap
    seed.session.buildings.append(
        seed.session.buildings.create(3, tiles[0][0], booster=True)
    )
    seed.session.buildings.append(seed.session.buildings.create(2, tiles[1][1]))
    seed.save_game()

    game = FakeGame(tmp_path, assets)
    game.load_data()

    assert {(b.level, b.is_booster) for b in game.session.buildings} == {
        (3, True),
        (2, False),
    }
    booster = next(b for b in game.session.buildings if b.is_booster)
    assert booster.booster_multiplier == game.session.buildings.boosters.multiplier(3)
    assert booster.on_payout is None


def test_a_save_from_before_boosters_loads_with_no_boosters(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    # The buildings table as the version before boosters created it.
    game.saves.database.execute_safely(
        "CREATE TABLE buildings(level INTEGER, row INTEGER, column INTEGER, door_side TEXT)"
    )
    game.saves.database.execute_safely(
        "INSERT INTO buildings VALUES (2, 1, 1, 'left'), (1, 1, 2, 'right')"
    )

    game.load_data()

    columns = game.saves.database.execute_safely("PRAGMA table_info(buildings)", True)
    assert "booster" in [c[1] for c in columns]
    assert len(game.session.buildings) == 2
    assert not any(b.is_booster for b in game.session.buildings)


def test_a_saved_booster_level_is_held_to_the_booster_maximum(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.saves.load_settings()
    maximum = game.session.buildings.boosters.max_level
    game.saves.database.execute_safely(
        "INSERT INTO buildings(level, row, column, door_side, booster) VALUES (?, 1, 1, 'left', 1)",
        params=(maximum + 4,),
    )

    game.load_data()

    assert game.session.buildings[0].is_booster
    assert game.session.buildings[0].level == maximum


def test_delete_data_removes_the_boosters_too(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.load_data()
    game.session.buildings.append(
        game.session.buildings.create(1, game.session.tilemap[0][0], booster=True)
    )
    game.save_game()

    game.delete_data()
    game.load_data()

    assert len(game.session.buildings) == 0


def test_the_held_back_income_fraction_is_saved_and_loaded(tmp_path, assets):
    seed = FakeGame(tmp_path, assets)
    seed.load_data()
    building = seed.session.buildings.create(
        2, seed.session.tilemap[0][0], income_fraction=0.4
    )
    seed.session.buildings.append(building)
    seed.save_game()

    game = FakeGame(tmp_path, assets)
    game.load_data()

    assert game.session.buildings[0].income_fraction == pytest.approx(0.4)


def test_a_save_from_before_income_fractions_loads_with_none(tmp_path, assets):
    game = FakeGame(tmp_path, assets)
    game.saves.database.execute_safely(
        "CREATE TABLE buildings(level INTEGER, row INTEGER, column INTEGER, "
        "door_side TEXT, booster INTEGER NOT NULL DEFAULT 0)"
    )
    game.saves.database.execute_safely(
        "INSERT INTO buildings VALUES (2, 1, 1, 'left', 0)"
    )

    game.load_data()

    columns = game.saves.database.execute_safely("PRAGMA table_info(buildings)", True)
    assert [c[1] for c in columns][-1] == "income_fraction"
    assert game.session.buildings[0].income_fraction == 0


@pytest.mark.parametrize("bad", [-0.5, 1.0, 2.0, 1e9, float("inf")])
def test_a_damaged_income_fraction_is_dropped(tmp_path, assets, bad):
    game = FakeGame(tmp_path, assets)
    game.saves.load_settings()
    game.saves.database.execute_safely(
        "INSERT INTO buildings VALUES (1, 1, 1, 'left', 0, ?)", params=(bad,)
    )

    game.load_data()

    assert game.session.buildings[0].income_fraction == 0
