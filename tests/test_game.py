"""Game itself (app/game.py) -- constructing a real Game() needs the full
YAML panel/asset/tilemap stack for no benefit here (same reasoning
test_game_events.py already established for its handlers). These build a bare Game instance via object.__new__(Game), which
skips __init__ entirely, then attach only what the method under test
touches -- a real GameSession where the game logic itself is
under test, small fakes for pure UI/plumbing (panel_manager, audio, ...).
"""

from collections.abc import KeysView
from pathlib import Path
from types import SimpleNamespace

import pygame
import pytest
import yaml

from app.action_sounds import ActionSounds
from app.game_events import GameEvents
from app.game import CURSOR_HOTSPOT, CURSOR_STATE, Game
from app.settings_screens import SettingsScreens, format_volume
from app.saves import BuildingRecord, GameSettings, SaveData, Volumes
from app.sqlite_saves import SqliteSaves
from gameplay.buildings.boosters import BoosterConfig
from gameplay.buildings import sprites
from gameplay.buildings.building import AGES, Building, Buildings
from gameplay.day_night import START_TIME, STEP, DayNight
from gameplay.session import GameSession
from gameplay.tasks import TasksConfig
from gameplay.tile_selector import TileSelector
from gameplay.tilemap import Tilemap
from pygamine import Database, PanelManager, TextObject, Transform, VersionLabel
from pygamine.util.localization import localization
from ui.dust_effect import DustBursts, DustConfig
from ui.floating_text import FloatingTextConfig, FloatingTexts
from ui.info_panel import InfoPanel
from ui.money_format import format_money
from ui.odometer import Odometer
from ui.ui_scale import DEFAULT_UI_SCALE

MAX_SIZE = 7
MAX_BUILDING_LEVEL = 10


class Spy:
    def __init__(self):
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)


class FakeText:
    def __init__(self):
        self.text = None
        self.state = None

    def set_text(self, text, state=None) -> None:
        self.text = text
        self.state = state


class FakeMoneyText(FakeText):
    def __init__(self):
        super().__init__()
        self.rect = pygame.Rect(1480, 30, 102, 40)  # right edge 1582
        self.font = pygame.font.Font(None, 32)


class FakePanelManager(dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.current_panel = "menu"

    def keys(self) -> KeysView[str]:
        return dict.keys(self)

    def update(self):
        pass

    def draw(self, surface):
        pass

    def handle_event(self, event, pos):
        pass

    def open_panel(self, tab):
        self.current_panel = tab


class FakeAudio:
    def __init__(self):
        self.played = []
        self._master = 1.0
        self._music = 0.5
        self._sfx = 0.5

    def master_volume(self) -> float:
        return self._master

    def set_master_volume(self, v):
        self._master = v

    def play_sfx(self, path):
        self.played.append(path)

    def music_volume(self) -> float:
        return self._music

    def sfx_volume(self) -> float:
        return self._sfx

    def set_music_volume(self, v):
        self._music = v

    def set_sfx_volume(self, v):
        self._sfx = v


class FakeLabel(FakeText):
    """A key-driven label (text_key + text_params), as the info panel texts are."""

    def set_params(self, **params) -> None:
        self.params = params


def make_panels() -> FakePanelManager:
    panel = FakePanelManager(
        {
            "game": {
                "build_button_text": FakeText(),
                "boost_button_text": FakeText(),
                "money_text": FakeMoneyText(),
                "money_panel": SimpleNamespace(rect=pygame.Rect(1420, 20, 280, 60)),
            },
            "audio_settings": {
                "master_volume_entry_text": FakeText(),
                "music_volume_entry_text": FakeText(),
                "sfx_volume_entry_text": FakeText(),
            },
            "display_settings": {
                "window_size_entry_text": FakeText(),
                "window_mode_entry_text": FakeText(),
                "ui_scale_entry_text": FakeText(),
                "version_label_entry_text": FakeText(),
            },
            "game_settings": {
                "language_entry_text": FakeText(),
                "skip_intro_entry_text": FakeText(),
            },
        }
    )
    return panel


def _attach_fakes(game, assets) -> None:
    """The sounds and UI plumbing a bare Game needs, as fakes."""
    game.audio = FakeAudio()
    game.click_sound_path = "assets/sfx/click.ogg"
    game.go_back_sound_path = "assets/sfx/back.ogg"
    game.merge_sound_path = assets.sound_path("merge")
    game.panel_manager = make_panels()
    game.cloud_animation = SimpleNamespace(
        create_clouds=Spy(), update=Spy(), draw=Spy()
    )
    game.info_panel = SimpleNamespace(
        is_active=False, building=None, close=Spy(), relocalize=Spy()
    )


def make_game(assets, *, size=3, max_size=MAX_SIZE, starting_money=500) -> Game:
    game = object.__new__(Game)
    game.assets = assets
    game.day_night = None
    game.odometer = Odometer(250)
    game.shown_money = starting_money
    settings = yaml.safe_load(Path("config/settings.yaml").read_text())
    game.floating_texts = FloatingTexts(
        FloatingTextConfig.from_dict(settings["floating_text"]),
        str(assets.font_path("titillium_black")),
    )
    buildings = Buildings(
        on_merge=game._on_buildings_merged,
        on_payout=game._on_building_payout,
        boosters=BoosterConfig.load(AGES),
    )
    game.session = GameSession(
        buildings,
        TasksConfig.load(AGES, MAX_BUILDING_LEVEL, max_size**2),
        max_size=max_size,
        max_building_level=MAX_BUILDING_LEVEL,
    )
    game.session.player.money = starting_money
    game.session.tasks.unlock_boost()
    game.session.tilemap = Tilemap(size, max_size)
    game.starting_money = starting_money
    # Nothing touches the disk until it loads or saves.
    game.saves = SqliteSaves(Database("database"), starting_money, Volumes(0.5, 0.5))
    game.tile_selector = SimpleNamespace(is_active=False, tilemap=game.session.tilemap)
    _attach_fakes(game, assets)
    game.action_sounds = ActionSounds.from_config(settings["action_sounds"], assets)
    game.sell_effect = DustBursts(DustConfig.from_dict(settings["sell_effect"]))
    game.default_music_volume = game.default_sfx_volume = 0.5
    game.background_music_sound_path = assets.sound_path("bg")
    game.events = GameEvents(game)
    game.settings_screens = SettingsScreens(
        game, game.events.clicked, game.events.activate
    )
    game.update_button_texts = Spy()
    game.skip_intro = False
    game.ui_scale = DEFAULT_UI_SCALE
    game.version_label = VersionLabel()
    game.money_font_path = str(assets.font_path("titillium_black"))
    # pygamine 0.29.0 owns the display stack in Application.display; Game
    # forwards display_surface, window_mode and resolution to it.
    game.display = SimpleNamespace(
        display_surface=pygame.display.get_surface(),
        window_mode="windowed",
        resolution=(1280, 720),
    )
    return game


def _spend_texts(game: Game) -> list[str]:
    """The red "-X$" texts floating from the cash display, in order."""
    texts = [t for t in game.floating_texts.texts if t.amount < 0]
    # They start at the bottom of the digits (the baseline), at the amount's right edge.
    label = game.panel_manager["game"]["money_text"]
    assert all(
        t.position == (1582, label.rect.top + label.font.get_ascent()) for t in texts
    )
    return [t.text for t in texts]


# ── expand ───────────────────────────────────────────────────────────────────


def test_expand_grows_the_map_and_relocates_building_tiles(assets):
    game = make_game(assets, size=3, starting_money=100_000)
    tile = game.session.tilemap[1][1]
    building = Building(1, 0, tile, door_side="left", on_payout=None)
    game.session.buildings.append(building)
    cost = game.session.tilemap.get_expand_cost()

    game.expand()

    assert _spend_texts(game) == [f"-{format_money(cost)}"]
    assert (game.session.tilemap.row_count, game.session.tilemap.column_count) == (4, 4)
    # Same logical (row, col) on the new, bigger grid -- a fresh Tile object.
    assert building.tile is game.session.tilemap[1][1]
    assert len(game.update_button_texts.calls) == 1
    assert game.audio.played == [game.click_sound_path]


def test_expand_does_nothing_at_max_size(assets):
    game = make_game(assets, size=MAX_SIZE, starting_money=100_000)

    game.expand()

    assert (game.session.tilemap.row_count, game.session.tilemap.column_count) == (
        MAX_SIZE,
        MAX_SIZE,
    )
    assert game.session.player.money == 100_000
    assert _spend_texts(game) == []
    assert game.audio.played == []


def test_expand_does_nothing_when_unaffordable(assets):
    game = make_game(assets, size=3, starting_money=0)

    game.expand()

    assert (game.session.tilemap.row_count, game.session.tilemap.column_count) == (3, 3)
    assert game.session.player.money == 0
    assert _spend_texts(game) == []


# ── create_building ──────────────────────────────────────────────────────────


def _use_real_button_texts(game) -> None:
    panel = game.panel_manager["game"]
    panel["expand_button_text"] = FakeText()
    panel["next_age_button_text"] = FakeText()
    game.update_button_texts = Game.update_button_texts.__get__(game)


def test_a_build_that_fills_the_grid_marks_tiles_full(assets):
    game = make_game(assets, size=1)  # a single tile
    _use_real_button_texts(game)

    game.create_building()

    assert game.panel_manager["game"]["build_button_text"].text == "TILES FULL"


def test_create_building_places_on_an_empty_tile_and_spends_money(assets, monkeypatch):
    game = make_game(assets, size=2, starting_money=100_000)
    monkeypatch.setattr("gameplay.session.choice", lambda seq: sorted(seq)[0])

    game.create_building()

    assert len(game.session.buildings) == 1
    assert game.session.buildings[0].tile.row_number, game.session.buildings[
        0
    ].tile.column_number == (
        1,
        1,
    )
    assert (
        game.session.player.money == 100_000 - game.session.buildings.get_build_cost()
    )
    assert game.audio.played == [game.action_sounds.build(0)]
    assert _spend_texts(game) == [
        f"-{format_money(game.session.buildings.get_build_cost())}"
    ]


def test_create_building_does_nothing_when_unaffordable(assets):
    game = make_game(assets, size=2, starting_money=0)

    game.create_building()

    assert len(game.session.buildings) == 0
    assert _spend_texts(game) == []


def test_create_building_on_a_full_board_spends_nothing(assets):
    game = make_game(assets, size=1, starting_money=100_000)
    game.session.add_building(1, 1, 1)

    game.create_building()

    assert len(game.session.buildings) == 1
    assert game.session.player.money == 100_000
    assert game.audio.played == []
    assert _spend_texts(game) == []


# ── age progression ──────────────────────────────────────────────────────────


def _finish_the_tasks(game: Game) -> None:
    """Marks every task of the current age done (for tests that need NEXT AGE to work)."""
    tasks = game.session.tasks
    tasks.restore(set(range(len(tasks.tasks))), tasks.boost_unlocked)


def _meet_the_first_age_tasks(game: Game) -> None:
    """Level 3 buildings, four of them: a level 3 building and 4 x 5 = 20 $/sec."""
    for column in range(1, 5):
        game.session.add_building(3, 1, column)


def test_next_age_advances_and_spends_money(assets):
    game = make_game(assets, size=4, starting_money=100_000)
    _meet_the_first_age_tasks(game)

    game.next_age()

    assert game.session.buildings.age_number == 1
    assert game.session.tasks.age_number == game.session.buildings.age_number == 1
    assert game.update_button_texts.calls
    assert game.audio.played == [game.action_sounds.next_age]
    assert _spend_texts(game) == [f"-{format_money(500)}"]
    assert game.session.player.money == 100_000 - 500


def test_next_age_costs_age_plus_one_times_500(assets):
    game = make_game(assets, size=4, starting_money=100_000)
    game.session.buildings.age_number = 2

    assert game.session.tasks.next_age_cost() == 1500


def test_next_age_does_nothing_when_unaffordable(assets):
    game = make_game(assets, size=4, starting_money=499)
    _meet_the_first_age_tasks(game)

    game.next_age()

    assert game.session.buildings.age_number == 0
    assert game.session.player.money == 499
    assert _spend_texts(game) == []


def test_next_age_does_nothing_while_a_task_is_missing(assets):
    game = make_game(assets, size=4, starting_money=100_000)
    game.session.add_building(3, 1, 1)  # the level task is met, the income task is not

    game.next_age()

    assert game.session.buildings.age_number == 0
    assert game.session.player.money == 100_000
    assert game.audio.played == []
    assert _spend_texts(game) == []


def test_next_age_with_tasks_missing_and_no_money_does_nothing(assets):
    game = make_game(assets, size=4, starting_money=0)

    game.next_age()

    assert game.session.buildings.age_number == 0


def test_the_tasks_of_the_new_age_start_open(assets):
    game = make_game(assets, size=4, starting_money=100_000)
    _meet_the_first_age_tasks(game)

    game.next_age()

    assert game.session.tasks.done == frozenset()
    assert not game.session.tasks.all_done()


def test_updating_the_tasks_unlocks_boost_and_refreshes_the_button_text(assets):
    game = make_game(assets, size=4, starting_money=0)
    game.session.tasks.reset()
    _meet_the_first_age_tasks(game)
    game.update_button_texts.calls.clear()

    game._update_tasks()

    assert game.session.tasks.boost_unlocked
    assert len(game.update_button_texts.calls) == 1


def _task_drawing_game(assets, mouse_at) -> Game:
    game = make_game(assets, size=3)
    game.window = pygame.Surface((1280, 720))
    game.money_font_path = str(assets.font_path("titillium_black"))
    game.mouse = SimpleNamespace(position=mouse_at)
    game.panel_manager["game"]["next_age_button"] = SimpleNamespace(
        rect=pygame.Rect(600, 640, 200, 60)
    )
    return game


def test_the_task_rows_show_each_tasks_text_and_progress(assets):
    game = make_game(assets, size=3)
    game.session.add_building(3, 1, 1)
    game.session.tasks.update()

    rows = game._task_rows()

    assert [(r.text, r.current, r.target, r.done) for r in rows] == [
        ("Own a level 3 building", 3, 3, True),
        ("Earn 20$ per second", 5, 20, False),
    ]


def _window_changed(game: Game) -> bool:
    blank = pygame.Surface(game.window.get_size())
    return pygame.image.tobytes(game.window, "RGB") != pygame.image.tobytes(
        blank, "RGB"
    )


def test_the_checklist_shows_only_over_the_next_age_button(assets):
    away = _task_drawing_game(assets, (10, 10))
    over = _task_drawing_game(assets, (650, 660))

    away._draw_task_list()
    over._draw_task_list()

    assert not _window_changed(away)
    assert _window_changed(over)


def test_no_checklist_is_drawn_in_the_last_age(assets):
    game = _task_drawing_game(assets, (0, 0))
    game.session.buildings.age_number = len(AGES) - 1

    game._draw_task_list()

    assert not _window_changed(game)


def test_next_age_does_nothing_at_max_age(assets):
    game = make_game(assets, size=3, starting_money=100_000_000)
    game.session.buildings.age_number = game.session.buildings.max_age_number

    game.next_age()

    assert game.session.buildings.age_number == game.session.buildings.max_age_number
    assert game.session.player.money == 100_000_000
    assert game.audio.played == []


def _start_merge(game):
    """Two level-1 buildings side by side, moved left so they start merging."""
    game.session.add_building(1, 1, 1)
    game.session.add_building(1, 1, 2)
    game.move_buildings("left")
    survivor, sacrificial = sorted(
        game.session.buildings, key=lambda b: b.should_destroy
    )
    assert sacrificial.merge_target is survivor
    return survivor, sacrificial


def _run_until_settled(game, max_frames=100):
    for _ in range(max_frames):
        game.session.buildings.control_moving()
        if not game.session.buildings.is_busy():
            return
        for building in game.session.buildings:
            if building.rigidbody.velocity != (0, 0):
                building.rect.topleft = tuple(map(int, building.target_position))
    raise AssertionError("buildings never settled")


def test_next_age_works_again_once_the_merge_has_finished(assets):
    game = make_game(assets, size=3, starting_money=100_000)
    _start_merge(game)
    _run_until_settled(game)
    _finish_the_tasks(game)

    game.next_age()

    assert game.session.buildings.age_number == 1
    assert [(b.level, b.age_number) for b in game.session.buildings] == [(2, 1)]


def _load_one_building(game: Game, record: BuildingRecord) -> None:
    """Loads a save of one building through `Game`."""
    session = game.session
    game._apply_save(
        SaveData(
            0,
            session.tilemap.row_count,
            session.player.money,
            (record,),
            frozenset(),
            True,
            Volumes(0.5, 0.5),
        )
    )


@pytest.mark.parametrize("path", ["purchase", "load", "age", "merge"])
def test_every_production_insertion_path_pays_the_player(assets, path, monkeypatch):
    game = make_game(assets, size=3, starting_money=100_000)
    if path == "purchase":
        monkeypatch.setattr("gameplay.session.choice", lambda tiles: (1, 1))
        game.create_building()
    elif path == "load":
        _load_one_building(game, BuildingRecord(2, 1, 1, "right", False, 0.0))
    elif path == "age":
        game.session.add_building(1, 1, 1)
        _finish_the_tasks(game)
        game.next_age()
    else:
        _start_merge(game)
        _run_until_settled(game)

    assert len(game.session.buildings) == 1
    building = game.session.buildings[0]
    money = game.session.player.money
    building._payout()
    assert game.session.player.money == money + building.cooldown * building.speed


def test_a_building_cannot_be_constructed_without_choosing_a_payout(assets):
    with pytest.raises(TypeError):
        Building(1, 0, Tilemap(3, 3)[0][0], door_side="left")


# ── move_buildings ───────────────────────────────────────────────────────────


def test_move_buildings_forwards_to_buildings_move(assets):
    game = make_game(assets, size=3)
    game.session.buildings.move = Spy()

    game.move_buildings("right")

    assert game.session.buildings.move.calls == [
        ("right", game.session.tilemap, MAX_BUILDING_LEVEL)
    ]


def test_move_buildings_is_a_no_op_while_the_tile_selector_is_active(assets):
    game = make_game(assets, size=3)
    game.tile_selector.is_active = True
    game.session.buildings.move = Spy()

    game.move_buildings("right")

    assert game.session.buildings.move.calls == []


# ── payouts / panels ─────────────────────────────────────────────────────────


def test_on_building_payout_credits_the_player(assets):
    game = make_game(assets, size=3)

    game.session.add_building(1, 1, 1)
    building = game.session.buildings[0]

    game._on_building_payout(building, 15)

    assert game.session.player.money == 500 + 15
    assert [t.text for t in game.floating_texts.texts] == ["+15$"]


def test_every_payout_of_a_building_gets_its_own_text(assets):
    game = make_game(assets, size=3)
    game.session.add_building(1, 1, 1)
    building = game.session.buildings[0]

    game._on_building_payout(building, 10)
    game._on_building_payout(building, 5)

    assert [t.text for t in game.floating_texts.texts] == ["+10$", "+5$"]
    assert game.session.player.money == 500 + 15


def test_open_panel_exits_for_the_exit_tab(assets):
    game = make_game(assets, size=3)
    game.exit = Spy()

    game.open_panel("exit")

    assert len(game.exit.calls) == 1
    assert len(game.cloud_animation.create_clouds.calls) == 0


def test_open_panel_switches_tabs_and_spawns_clouds(assets):
    game = make_game(assets, size=3)

    game.open_panel("game")

    assert game.panel_manager.current_panel == "game"
    assert len(game.cloud_animation.create_clouds.calls) == 1


def test_open_panel_credits_replays_the_scroll_from_the_top(assets):
    game = make_game(assets, size=3)
    scroller = Spy()
    game.panel_manager["credits"] = {
        "credits_scroller": SimpleNamespace(reset=scroller)
    }

    game.open_panel("credits")
    game.open_panel("credits")

    assert len(scroller.calls) == 2
    assert game.panel_manager.current_panel == "credits"


def test_has_save_data_true_with_buildings_or_advanced_age(assets):
    game = make_game(assets, size=3)
    assert game.has_save_data() is False

    game.session.buildings.append(
        Building(1, 0, game.session.tilemap[0][0], door_side="left", on_payout=None)
    )
    assert game.has_save_data() is True

    game2 = make_game(assets, size=3)
    game2.session.buildings.age_number = 1
    assert game2.has_save_data() is True


def test_play_opens_the_play_panel_when_a_save_exists(assets):
    game = make_game(assets, size=3)
    game.session.buildings.append(
        Building(1, 0, game.session.tilemap[0][0], door_side="left", on_payout=None)
    )

    game.play()

    assert game.panel_manager.current_panel == "play"


def test_play_starts_a_new_game_with_no_save(assets):
    game = make_game(assets, size=3)
    game.delete_data = Spy()
    game.load_data = Spy()
    game.add_objects = Spy()
    game.settings_screens.set_music_label = Spy()
    game.settings_screens.set_sfx_label = Spy()

    game.play()

    assert len(game.load_data.calls) == 1
    assert game.panel_manager.current_panel == "game"


# ── volume / window labels ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("volume", "text"),
    [
        (0.0, "0%"),
        (0.5, "50%"),
        (0.567, "57%"),
        (1.0, "100%"),
        (-0.5, "0%"),
        (1.5, "100%"),
    ],
)
def test_format_volume_is_a_clamped_rounded_percentage(volume, text):
    assert format_volume(volume) == text


def test_set_master_label_rounds_to_a_percentage(assets):
    game = make_game(assets, size=3)

    game.settings_screens.set_master_label(0.333)

    assert (
        game.panel_manager["audio_settings"]["master_volume_entry_text"].text == "33%"
    )


def test_set_music_and_sfx_labels_round_to_a_percentage(assets):
    game = make_game(assets, size=3)

    game.settings_screens.set_music_label(0.567)
    game.settings_screens.set_sfx_label(1.0)

    assert game.panel_manager["audio_settings"]["music_volume_entry_text"].text == "57%"
    assert game.panel_manager["audio_settings"]["sfx_volume_entry_text"].text == "100%"


def test_set_music_label_clamps_out_of_range_values(assets):
    game = make_game(assets, size=3)

    game.settings_screens.set_music_label(-0.5)
    assert game.panel_manager["audio_settings"]["music_volume_entry_text"].text == "0%"

    game.settings_screens.set_music_label(1.5)
    assert (
        game.panel_manager["audio_settings"]["music_volume_entry_text"].text == "100%"
    )


def test_set_window_size_and_mode_labels(assets):
    game = make_game(assets, size=3)
    game.display.resolution = (1280, 720)
    game.display.window_mode = "windowed"

    game.settings_screens.set_window_size_label()
    game.settings_screens.set_window_mode_label()

    assert (
        game.panel_manager["display_settings"]["window_size_entry_text"].text
        == "1280x720"
    )
    assert (
        game.panel_manager["display_settings"]["window_mode_entry_text"].text
        == "WINDOWED"
    )


# ── event / update / draw dispatch ───────────────────────────────────────────


def test_handle_event_dispatches_to_the_current_panels_handler(assets):
    game = make_game(assets, size=3)
    game.panel_manager.current_panel = "game"
    game.mouse = SimpleNamespace(position=(0, 0))
    game.menu_controllers = {}
    handler = Spy()
    game.handlers = {"game": handler}
    event = pygame.event.Event(pygame.MOUSEMOTION, pos=(0, 0))

    game.handle_event(event)

    assert handler.calls == [(event,)]


def test_day_night_keys_reach_the_prototype_once_through_the_game_panel(assets):
    game = make_game(assets, size=3)
    game.panel_manager = PanelManager({})  # the real one: it dispatches to its objects
    game.panel_manager.open_panel("game")
    game.mouse = SimpleNamespace(position=(0, 0))
    game.menu_controllers = {}
    game.handlers = {}
    game.day_night = DayNight("a", 100.0, [])
    game.panel_manager.add_object("game", "day_night", game.day_night)

    game.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(0, 0)))
    game.handle_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_F8))

    assert game.day_night.time == pytest.approx(START_TIME + STEP)


def test_add_building_assigns_payout_before_the_first_update(assets):
    game = make_game(assets, size=3)
    game.session.add_building(1, 1, 1)
    building = game.session.buildings[0]

    # Bound-method identity isn't stable across separate attribute accesses
    # in Python -- == (same underlying function + instance) is the right check.
    assert building.on_payout == game._on_building_payout
    money = game.session.player.money
    building._payout()
    assert game.session.player.money == money + building.cooldown * building.speed
    assert [(t.text, t.position) for t in game.floating_texts.texts] == [
        (f"+{format_money(building.cooldown * building.speed)}", building.rect.midtop)
    ]


def test_a_real_merge_that_frees_tiles_restores_the_build_price_hover_text(assets):
    game = make_game(assets, size=2)
    _use_real_button_texts(game)
    text = game.panel_manager["game"]["build_button_text"]
    for row, column in ((1, 1), (1, 2), (2, 1), (2, 2)):
        game.session.add_building(1, row, column)
    game.update_button_texts()
    assert text.text == "TILES FULL"

    _start_merge_of_full_board(game)
    _run_until_settled(game)

    assert len(game.session.buildings) < 4
    assert text.text == format_money(game.session.buildings.get_build_cost())
    assert text.state == "hover"


def _start_merge_of_full_board(game) -> None:
    game.move_buildings("left")
    assert any(b.merge_target is not None for b in game.session.buildings)


def test_game_plays_the_merge_sound_through_the_collection_callback(assets):
    game = make_game(assets)
    game.session.add_building(1, 1, 1)
    game.session.add_building(1, 1, 2)
    survivor, sacrificial = game.session.buildings
    sacrificial.merge_into(survivor)

    game.session.buildings.control_moving()

    assert game.audio.played == [assets.sound_path("merge")]
    assert game.session.buildings[0].on_payout == game._on_building_payout


def test_loaded_buildings_have_payout_callbacks_without_an_update(assets):
    game = make_game(assets)
    _load_one_building(game, BuildingRecord(2, 1, 1, "right", False, 0.0))

    assert len(game.session.buildings) == 1
    building = game.session.buildings[0]
    assert building.level == 2
    money = game.session.player.money
    building._payout()
    assert game.session.player.money == money + building.cooldown * building.speed


def test_draw_calls_panels_and_clouds(assets):
    game = make_game(assets, size=3)
    game.panel_manager.draw = Spy()
    game.window = pygame.Surface((100, 100))

    game.draw()

    assert len(game.panel_manager.draw.calls) == 1
    assert len(game.cloud_animation.draw.calls) == 1


# ── exit flow ────────────────────────────────────────────────────────────────


def test_on_exit_request_from_menu_exits(assets):
    game = make_game(assets, size=3)
    game.panel_manager.current_panel = "menu"
    game.exit = Spy()

    game.on_exit_request()

    assert len(game.exit.calls) == 1
    assert game.audio.played == [game.go_back_sound_path]


@pytest.mark.parametrize(
    "panel,expected",
    [
        ("play", "menu"),
        ("settings", "menu"),
        ("display_settings", "settings"),
        ("game_settings", "settings"),
        ("credits", "menu"),
    ],
)
def test_on_exit_request_navigates_back(assets, panel, expected):
    game = make_game(assets, size=3)
    game.panel_manager.current_panel = panel

    game.on_exit_request()

    assert game.panel_manager.current_panel == expected


def test_on_exit_request_from_audio_settings_restores_snapshotted_volumes(assets):
    game = make_game(assets, size=3)
    game.panel_manager.current_panel = "audio_settings"
    game.audio._master, game.audio._music, game.audio._sfx = 0.1, 0.9, 0.9
    (
        game.settings_screens.old_master_volume,
        game.settings_screens.old_music_volume,
        game.settings_screens.old_sfx_volume,
    ) = 0.6, 0.2, 0.3

    game.on_exit_request()

    assert (game.audio._master, game.audio._music, game.audio._sfx) == (0.6, 0.2, 0.3)
    assert game.panel_manager.current_panel == "settings"


def test_on_exit_request_from_game_closes_info_panel_instead_of_saving(assets):
    game = make_game(assets, size=3)
    game.panel_manager.current_panel = "game"
    game.info_panel.is_active = True
    game.save_game = Spy()

    game.on_exit_request()

    assert len(game.info_panel.close.calls) == 1
    assert len(game.save_game.calls) == 0
    assert (
        game.panel_manager.current_panel == "game"
    )  # unchanged -- just closed the panel


def test_on_exit_request_from_game_saves_and_returns_to_menu(assets):
    game = make_game(assets, size=3)
    game.panel_manager.current_panel = "game"
    game.info_panel.is_active = False
    game.save_game = Spy()

    game.on_exit_request()

    assert len(game.save_game.calls) == 1
    assert game.panel_manager.current_panel == "menu"


# ── characterization: exit flow and session reset ────────────────────────────


def test_on_exit_request_from_an_unknown_panel_only_plays_the_back_sound(assets):
    game = make_game(assets, size=3)
    game.panel_manager.current_panel = "splash"
    game.exit = Spy()
    game.save_game = Spy()

    game.on_exit_request()

    assert game.audio.played == [game.go_back_sound_path]
    assert game.panel_manager.current_panel == "splash"
    assert game.exit.calls == []
    assert game.save_game.calls == []
    assert game.cloud_animation.create_clouds.calls == []


@pytest.mark.parametrize(
    "panel",
    ["play", "settings", "display_settings", "game_settings", "credits"],
)
def test_on_exit_request_back_navigation_spawns_clouds_once(assets, panel):
    game = make_game(assets, size=3)
    game.panel_manager.current_panel = panel

    game.on_exit_request()

    assert len(game.cloud_animation.create_clouds.calls) == 1
    assert game.audio.played == [game.go_back_sound_path]


def test_on_exit_request_from_audio_settings_resets_the_labels(assets):
    game = make_game(assets, size=3)
    game.panel_manager.current_panel = "audio_settings"
    (
        game.settings_screens.old_master_volume,
        game.settings_screens.old_music_volume,
        game.settings_screens.old_sfx_volume,
    ) = 0.6, 0.2, 0.3

    game.on_exit_request()

    labels = game.panel_manager["audio_settings"]
    assert labels["master_volume_entry_text"].text == "60%"
    assert labels["music_volume_entry_text"].text == "20%"
    assert labels["sfx_volume_entry_text"].text == "30%"


def test_new_game_resets_the_session_ui(assets):
    game = make_game(assets, size=3)
    game.delete_data = Spy()
    game.load_data = Spy()
    game.add_objects = Spy()
    game.tile_selector.is_active = True
    game.audio._master, game.audio._music, game.audio._sfx = 0.9, 0.2, 0.7
    game.session.buildings.set_age(1)

    game.new_game()

    assert len(game.delete_data.calls) == 1
    assert len(game.add_objects.calls) == 1
    assert game.session.buildings.age_number == 1
    assert len(game.update_button_texts.calls) >= 1
    assert len(game.info_panel.close.calls) == 1
    assert game.tile_selector.is_active is False
    labels = game.panel_manager["audio_settings"]
    assert labels["master_volume_entry_text"].text == "90%"
    assert labels["music_volume_entry_text"].text == "20%"
    assert labels["sfx_volume_entry_text"].text == "70%"
    assert game.panel_manager.current_panel == "game"


def test_run_resets_the_session_ui_and_opens_the_menu(assets, monkeypatch):
    import pygamine

    monkeypatch.setattr(pygamine.Application, "run", lambda self: None)
    game = make_game(assets, size=3)
    game.show_splash = Spy()
    cursor_calls = []
    game.mouse = SimpleNamespace(
        set_cursors=lambda *args, **kwargs: cursor_calls.append((args, kwargs)),
        position=(0, 0),
    )
    game.load_data = Spy()
    game.add_objects = Spy()
    game.saves = SimpleNamespace(
        load_settings=lambda: GameSettings("en", False, DEFAULT_UI_SCALE, 1.0)
    )
    game.background_music_sound_path = None
    game.display.resolution = (1280, 720)
    game.display.window_mode = "windowed"
    game.audio._music, game.audio._sfx = 0.2, 0.7

    game.run()

    assert len(cursor_calls) == 1
    (states,), kwargs = cursor_calls[0]
    assert list(states) == [CURSOR_STATE]
    assert states[CURSOR_STATE][1] == CURSOR_HOTSPOT
    assert kwargs["initial"] == CURSOR_STATE
    assert "software" in kwargs and kwargs["software"] is None

    assert len(game.update_button_texts.calls) >= 1
    assert len(game.info_panel.close.calls) == 1
    assert game.panel_manager.current_panel == "menu"
    _assert_session_labels(game)


def _assert_session_labels(game) -> None:
    """The settings labels of the test_run_... session."""
    labels = game.panel_manager["audio_settings"]
    assert labels["music_volume_entry_text"].text == "20%"
    assert labels["sfx_volume_entry_text"].text == "70%"
    display = game.panel_manager["display_settings"]
    assert display["window_size_entry_text"].text == "1280x720"
    assert display["window_mode_entry_text"].text == "WINDOWED"
    game_settings = game.panel_manager["game_settings"]
    assert game_settings["language_entry_text"].text == "ENGLISH"
    assert game_settings["skip_intro_entry_text"].text == "OFF"


def _run_with_saved_settings(assets, monkeypatch, settings):
    import pygamine

    monkeypatch.setattr(pygamine.Application, "run", lambda self: None)
    game = make_game(assets, size=3)
    splash = object()
    game.splash = splash
    game.calls = []
    game.show_splash = lambda: game.calls.append(("show_splash", game.splash))
    game.mouse = SimpleNamespace(
        set_cursors=lambda *args, **kwargs: None, position=(0, 0)
    )
    game.load_data = Spy()
    game.add_objects = Spy()
    game.saves = SimpleNamespace(load_settings=lambda: settings)
    game.background_music_sound_path = None
    game.run()
    return game, splash


def test_run_applies_the_saved_master_volume_before_the_splash(assets, monkeypatch):
    game, _ = _run_with_saved_settings(
        assets, monkeypatch, GameSettings("en", False, DEFAULT_UI_SCALE, 0.4)
    )

    assert game.audio.master_volume() == 0.4
    assert (
        game.panel_manager["audio_settings"]["master_volume_entry_text"].text == "40%"
    )


def test_run_watches_the_language_while_running_and_stops_after(assets, monkeypatch):
    import pygamine

    game = make_game(assets, size=3)
    during = []

    def fake_run(self):
        localization.set_language("tr")
        during.append(len(game.update_button_texts.calls))

    monkeypatch.setattr(pygamine.Application, "run", fake_run)
    game.splash = None
    game.mouse = SimpleNamespace(
        set_cursors=lambda *args, **kwargs: None, position=(0, 0)
    )
    game.load_data = Spy()
    game.add_objects = Spy()
    game.saves = SimpleNamespace(
        load_settings=lambda: GameSettings("en", False, DEFAULT_UI_SCALE, 1.0)
    )
    game.background_music_sound_path = None

    game.run()
    calls_after_run = len(game.update_button_texts.calls)
    localization.set_language("en")

    assert during[0] > 0  # re-texted while running
    assert len(game.update_button_texts.calls) == calls_after_run  # not afterwards


def test_a_second_game_does_not_trigger_the_first_ones_language_callback(
    assets, monkeypatch
):
    first, _ = _run_with_saved_settings(
        assets, monkeypatch, GameSettings("en", False, DEFAULT_UI_SCALE, 1.0)
    )
    calls_before = len(first.update_button_texts.calls)

    _run_with_saved_settings(
        assets, monkeypatch, GameSettings("tr", False, DEFAULT_UI_SCALE, 1.0)
    )

    assert len(first.update_button_texts.calls) == calls_before


def test_run_unwatches_the_language_even_when_the_loop_crashes(assets, monkeypatch):
    import pygamine

    def crash(self):
        raise RuntimeError("boom")

    monkeypatch.setattr(pygamine.Application, "run", crash)
    game = make_game(assets, size=3)
    game.splash = None
    game.mouse = SimpleNamespace(
        set_cursors=lambda *args, **kwargs: None, position=(0, 0)
    )
    game.load_data = Spy()
    game.add_objects = Spy()
    game.saves = SimpleNamespace(
        load_settings=lambda: GameSettings("en", False, DEFAULT_UI_SCALE, 1.0)
    )
    game.background_music_sound_path = None

    with pytest.raises(RuntimeError):
        game.run()
    calls = len(game.update_button_texts.calls)
    localization.set_language("tr")

    assert len(game.update_button_texts.calls) == calls


def test_run_shows_the_intro_by_default(assets, monkeypatch):
    game, splash = _run_with_saved_settings(
        assets, monkeypatch, GameSettings("en", False, DEFAULT_UI_SCALE, 1.0)
    )

    assert game.calls == [("show_splash", splash)]


def test_run_skips_the_intro_when_the_saved_setting_says_so(assets, monkeypatch):
    game, _ = _run_with_saved_settings(
        assets, monkeypatch, GameSettings("en", True, DEFAULT_UI_SCALE, 1.0)
    )

    assert game.splash is None
    assert game.skip_intro is True


def test_run_opens_in_the_saved_language(assets, monkeypatch):
    game, _ = _run_with_saved_settings(
        assets, monkeypatch, GameSettings("tr", False, DEFAULT_UI_SCALE, 1.0)
    )

    assert localization.language == "tr"
    assert game.panel_manager["game_settings"]["language_entry_text"].text == "TÜRKÇE"
    assert (
        game.panel_manager["display_settings"]["window_mode_entry_text"].text
        == "PENCERELİ"
    )


def test_run_falls_back_to_english_for_an_unknown_saved_language(assets, monkeypatch):
    _run_with_saved_settings(
        assets, monkeypatch, GameSettings("xx", False, DEFAULT_UI_SCALE, 1.0)
    )

    assert localization.language == "en"


# -- language and skip intro (the Game settings page) --


def record_saves(game) -> None:
    """Replaces the store with a log of its writes in `game.saved`."""
    game.saved = []
    game.saves = SimpleNamespace(
        save_language=lambda code: game.saved.append(("language", code)),
        save_skip_intro=lambda flag: game.saved.append(("skip_intro", flag)),
    )


def test_change_language_saves_it_and_re_texts_the_labels_at_once(assets):
    game = make_game(assets, size=3)
    record_saves(game)
    label = TextObject(
        Transform((0, 0), (100, 100)),
        (0, 0),
        font=pygame.font.Font(None, 15),
        text_key="menu.play",
    )
    assert label.text == "PLAY"
    localization.on_language_changed(game._on_language_changed)
    try:
        game.settings_screens.change_language("tr")
    finally:
        localization.remove_language_changed(game._on_language_changed)
        label.on_removed()

    assert game.saved == [("language", "tr")]
    assert label.text == "OYNA"
    assert game.panel_manager["game_settings"]["language_entry_text"].text == "TÜRKÇE"
    assert game.update_button_texts.calls  # the hover texts follow too


def test_change_language_rejects_an_unknown_language_before_saving(assets):
    game = make_game(assets, size=3)
    record_saves(game)

    with pytest.raises(KeyError):
        game.settings_screens.change_language("xx")

    assert game.saved == []
    assert localization.language == "en"


@pytest.mark.parametrize("delta", [1, -1])
def test_cycle_language_wraps_around_the_available_languages(assets, delta):
    game = make_game(assets, size=3)
    record_saves(game)

    game.settings_screens.cycle_language(delta)
    assert localization.language == "tr"

    game.settings_screens.cycle_language(delta)
    assert localization.language == "en"
    assert game.saved == [("language", "tr"), ("language", "en")]


def test_set_skip_intro_saves_it_and_updates_the_label(assets):
    game = make_game(assets, size=3)
    record_saves(game)
    label = game.panel_manager["game_settings"]["skip_intro_entry_text"]

    game.settings_screens.set_skip_intro(True)
    assert (game.skip_intro, label.text, game.saved) == (
        True,
        "ON",
        [("skip_intro", True)],
    )

    localization.set_language("tr")
    game.settings_screens.set_skip_intro(False)
    assert (game.skip_intro, label.text) == (False, "KAPALI")


def test_the_window_mode_label_is_translated(assets):
    game = make_game(assets, size=3)
    localization.set_language("tr")
    game.display.window_mode = "borderless"

    game.settings_screens.set_window_mode_label()

    assert (
        game.panel_manager["display_settings"]["window_mode_entry_text"].text
        == "ÇERÇEVESİZ"
    )


# -- board-changing input while buildings are busy (real event path) --


class FakeButton:
    def __init__(self):
        self.clicked = False
        self.active = True

    def is_clicked(self, event, mouse_pos) -> bool:
        clicked, self.clicked = self.clicked, False
        return clicked

    def set_base_state(self, state) -> None:
        self.base_state = state


class FakeImage:
    rect = Transform((0, 0), (65, 89))

    def add_surface(self, name, surface) -> None:
        pass

    def set_state(self, state) -> None:
        pass


class InfoPanelWidget:
    """panel["info_panel"]: active while the InfoPanel's root is."""

    def __init__(self, info_panel):
        self._info_panel = info_panel

    @property
    def active(self) -> bool:
        return self._info_panel.is_active


def make_playable_game(assets) -> Game:
    """make_game plus the real TileSelector, InfoPanel and handle_game_events."""
    game = make_game(assets, size=3, starting_money=100_000)
    game.mouse = SimpleNamespace(position=(-9999, -9999))
    game.tile_selector = TileSelector(
        game.session.tilemap, game.mouse, game.session.buildings
    )
    game.panel_manager.current_panel = "game"
    game.info_panel = InfoPanel(game.panel_manager)
    game.info_panel.close()
    panel = game.panel_manager["game"]
    for name in (
        "level_text",
        "speed_text",
        "cooldown_text",
        "boost_text",
        "sell_price_text",
    ):
        panel[name] = FakeLabel()
    panel["sell_button_text"] = FakeText()
    panel["info_panel_building_image"] = FakeImage()
    panel["info_panel"] = InfoPanelWidget(game.info_panel)
    for name in (
        "sell_button",
        "close_button",
        "selection_mode_button",
        "expand_button",
        "build_button",
        "boost_button",
        "next_age_button",
    ):
        panel[name] = FakeButton()
    return game


def _click(game, button_name):
    game.panel_manager["game"][button_name].clicked = True
    game.events.handle_game_events(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1))


def _key(game, key):
    game.events.handle_game_events(pygame.event.Event(pygame.KEYUP, key=key))


def _arrive(game):
    """Put sliding buildings on their targets; control_moving then settles them."""
    for building in game.session.buildings:
        if building.rigidbody.velocity != (0, 0):
            building.rect.topleft = tuple(map(int, building.target_position))
    game.session.buildings.control_moving()


def _pick(game, tile):
    """Turn on selection mode and click a tile, through the real TileSelector."""
    game.tile_selector.is_active = True
    game.mouse.position = tile.unselected_rect.center
    game.events.handle_game_events(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1))
    game.tile_selector.is_active = False


@pytest.mark.parametrize("frame", ["sliding", "arrived"])
@pytest.mark.parametrize(
    "action",
    ["next_age_button", "build_button", pygame.K_SPACE, pygame.K_RIGHT, pygame.K_d],
)
def test_board_changing_input_is_ignored_while_a_merge_is_pending(
    assets, frame, action
):
    game = make_playable_game(assets)
    survivor, sacrificial = _start_merge(game)
    if frame == "arrived":
        _arrive(game)  # the merge finishes on the next frame
        assert not game.session.buildings.is_moving()
    money = game.session.player.money

    if isinstance(action, str):
        _click(game, action)
    else:
        _key(game, action)

    assert game.session.buildings.age_number == 0
    assert game.session.player.money == money
    assert {id(b) for b in game.session.buildings} == {id(survivor), id(sacrificial)}
    assert survivor.tile is game.session.tilemap[0][0]
    assert sacrificial.tile is game.session.tilemap[0][0]
    _run_until_settled(game)
    assert [(b.level, b.tile) for b in game.session.buildings] == [
        (2, game.session.tilemap[0][0])
    ]


def test_board_changing_input_works_again_once_the_board_settles(assets):
    game = make_playable_game(assets)
    _start_merge(game)
    _run_until_settled(game)
    _finish_the_tasks(game)

    _click(game, "next_age_button")
    _key(game, pygame.K_RIGHT)

    assert game.session.buildings.age_number == 1
    assert [b.tile for b in game.session.buildings] == [game.session.tilemap[0][2]]


def test_sell_through_the_info_panel_is_ignored_mid_merge(assets):
    game = make_playable_game(assets)
    _start_merge(game)
    _pick(game, game.session.tilemap[0][0])
    assert game.info_panel.is_active
    shown = game.info_panel.building
    money = game.session.player.money

    _click(game, "sell_button")

    assert shown in game.session.buildings
    assert len(game.session.buildings) == 2
    assert game.session.player.money == money


def test_info_panel_closes_when_a_merge_replaces_its_building(assets):
    game = make_playable_game(assets)
    _start_merge(game)
    _pick(game, game.session.tilemap[0][0])
    stale = game.info_panel.building
    _arrive(game)

    game.update()  # the merge finishes and replaces both buildings

    assert stale not in game.session.buildings
    assert not game.info_panel.is_active
    money = game.session.player.money
    _click(game, "sell_button")  # the panel is closed: nothing to sell
    assert [b.level for b in game.session.buildings] == [2]
    assert game.session.player.money == money


def test_sell_never_removes_a_building_that_left_the_board(assets):
    game = make_playable_game(assets)
    _start_merge(game)
    _pick(game, game.session.tilemap[0][0])
    stale = game.info_panel.building
    _arrive(game)
    game.session.buildings.control_moving()  # merge done; no update() closed the panel
    money = game.session.player.money

    _click(game, "sell_button")  # was a list.remove ValueError

    assert stale not in game.session.buildings
    assert [b.level for b in game.session.buildings] == [2]
    assert game.session.player.money == money
    assert not game.info_panel.is_active


def test_sell_through_the_info_panel_sells_a_settled_building(assets):
    game = make_playable_game(assets)
    game.session.add_building(2, 2, 2)
    _pick(game, game.session.tilemap[1][1])
    building = game.info_panel.building
    money = game.session.player.money

    _click(game, "sell_button")

    assert len(game.session.buildings) == 0
    assert game.session.player.money == money + building.sell_price
    assert not game.info_panel.is_active
    assert [(t.text, t.position) for t in game.floating_texts.texts] == [
        (f"+{format_money(building.sell_price)}", building.rect.midtop)
    ]
    # The destroy sound and the dust, not the UI click.
    assert game.audio.played[-1:] == [game.action_sounds.sell]
    assert len(game.sell_effect.bursts) == 1


def test_a_sale_right_after_a_payout_gets_its_own_text(assets):
    game = make_playable_game(assets)
    game.session.add_building(2, 2, 2)
    building = game.session.buildings[0]
    _pick(game, game.session.tilemap[1][1])
    game._on_building_payout(building, 10)

    _click(game, "sell_button")

    assert [t.text for t in game.floating_texts.texts] == [
        "+10$",
        f"+{format_money(building.sell_price)}",
    ]


def test_build_plays_the_sound_of_the_current_age(assets):
    game = make_game(assets, size=3, starting_money=100_000)
    game.session.buildings.set_age(2)

    game.create_building()

    assert game.audio.played == [game.action_sounds.build(2)]


# ── boosters (issue #51) ─────────────────────────────────────────────────────


def test_create_booster_places_a_level_1_booster_and_spends_its_price(
    assets, monkeypatch
):
    game = make_game(assets, size=2, starting_money=100_000)
    monkeypatch.setattr("gameplay.session.choice", lambda seq: sorted(seq)[0])

    game.create_booster()

    (booster,) = game.session.buildings
    assert booster.is_booster and booster.level == 1
    assert (booster.tile.row_number, booster.tile.column_number) == (1, 1)
    cost = game.session.buildings.get_booster_cost()
    assert game.session.player.money == 100_000 - cost
    assert game.audio.played == [game.action_sounds.build(0)]
    assert _spend_texts(game) == [f"-{format_money(cost)}"]


def test_create_booster_does_nothing_when_unaffordable(assets):
    game = make_game(assets, size=2, starting_money=0)

    game.create_booster()

    assert len(game.session.buildings) == 0
    assert _spend_texts(game) == []


def test_create_booster_on_a_full_board_spends_nothing(assets):
    game = make_game(assets, size=1, starting_money=100_000)
    game.session.add_building(1, 1, 1)

    game.create_booster()

    assert len(game.session.buildings) == 1
    assert game.session.player.money == 100_000
    assert game.audio.played == []


def test_create_booster_waits_for_the_unlock(assets):
    game = make_game(assets, size=2, starting_money=100_000)
    game.session.tasks.reset()

    game.create_booster()

    assert len(game.session.buildings) == 0
    assert game.session.player.money == 100_000
    assert game.audio.played == []
    assert _spend_texts(game) == []


def test_a_new_booster_in_the_current_age_is_that_age(assets):
    game = make_game(assets, size=3, starting_money=100_000)
    game.session.buildings.set_age(2)

    game.create_booster()

    assert game.session.buildings[0].age == "modern"


def test_a_payout_on_a_boosted_tile_is_multiplied(assets):
    game = make_game(assets, size=3, starting_money=0)
    game.session.add_building(2, 1, 1, "left", booster=True)  # wood: (1, 2) and (2, 1)
    game.session.add_building(1, 1, 2, "left")  # covered
    game.session.add_building(1, 3, 3, "left")  # not covered
    by_column = {b.tile.column_number: b for b in game.session.buildings}
    boosted, plain = by_column[2], by_column[3]

    for _ in range(10):
        boosted._payout()
    after_boosted = game.session.player.money
    game.session.player.money = 0
    for _ in range(10):
        plain._payout()

    base = plain.cooldown * plain.speed
    assert game.session.player.money == 10 * base
    # 10 payouts of the base amount at x1.2: the fractions that don't fit one payout
    # add up across payouts instead of rounding away (a level 1 wood building pays 2$).
    assert after_boosted == int(
        10 * base * game.session.buildings.boosters.multiplier(2)
    )
    assert after_boosted > 10 * base


def test_the_highlight_covers_the_tiles_of_the_booster_the_info_panel_shows(assets):
    game = make_game(assets, size=3)
    game.session.add_building(1, 2, 2, "left", booster=True)
    game.info_panel.is_active = True
    game.info_panel.building = game.session.buildings[0]

    game._highlight_boosted_tiles()

    lit = {
        (t.row_number, t.column_number)
        for t in game.session.tilemap.tiles()
        if t.highlighted
    }
    assert lit == {(1, 2), (3, 2), (2, 1), (2, 3)}


def test_no_highlight_for_a_building_a_closed_panel_or_a_sold_booster(assets):
    game = make_game(assets, size=3)
    game.session.add_building(1, 2, 2, "left", booster=True)
    game.session.add_building(1, 1, 1, "left")
    booster = next(b for b in game.session.buildings if b.is_booster)
    building = next(b for b in game.session.buildings if not b.is_booster)

    def lit() -> int:
        game._highlight_boosted_tiles()
        return sum(t.highlighted for t in game.session.tilemap.tiles())

    game.info_panel.building = booster
    game.info_panel.is_active = True
    assert lit() > 0
    game.info_panel.is_active = False  # closed
    assert lit() == 0
    game.info_panel.is_active = True
    game.info_panel.building = building  # a normal building
    assert lit() == 0
    game.info_panel.building = booster
    game.session.buildings.remove(booster)  # sold
    assert lit() == 0


def test_next_age_shows_locked_while_tasks_are_open_and_the_price_once_done(assets):
    game = make_game(assets, size=4, starting_money=100_000)
    _use_real_button_texts(game)
    game.panel_manager["game"]["boost_button_text"] = FakeText()

    game.update_button_texts()
    locked = game.panel_manager["game"]["next_age_button_text"].text
    _finish_the_tasks(game)
    game.update_button_texts()
    done = game.panel_manager["game"]["next_age_button_text"].text

    assert locked == "LOCKED"
    assert done == format_money(500)


def test_a_newly_done_task_refreshes_the_button_texts(assets):
    game = make_game(assets, size=4, starting_money=0)
    _meet_the_first_age_tasks(game)
    game.update_button_texts.calls.clear()

    game._update_tasks()
    game._update_tasks()  # nothing new the second time

    assert len(game.update_button_texts.calls) == 1


def test_the_checklist_looks_up_its_texts_only_when_something_changed(
    assets, monkeypatch
):
    game = make_playable_game(assets)
    game.money_font_path = str(assets.font_path("titillium_black"))
    lookups = []
    monkeypatch.setattr("app.game.tr", lambda key, **kw: lookups.append(key) or key)
    game.session.tasks.update()
    game._task_list()
    first = len(lookups)

    game._task_list()
    game.session.tasks.update()
    game._task_list()

    assert first > 0
    assert len(lookups) == first


def test_a_locked_boost_button_shows_the_locked_text(assets):
    game = make_game(assets, size=3)
    _use_real_button_texts(game)
    game.panel_manager["game"]["boost_button_text"] = FakeText()
    game.panel_manager["game"]["expand_button_text"] = FakeText()
    game.panel_manager["game"]["next_age_button_text"] = FakeText()

    game.update_button_texts()
    unlocked = game.panel_manager["game"]["boost_button_text"].text
    game.session.tasks.reset()
    game.update_button_texts()

    assert unlocked == format_money(game.session.buildings.get_booster_cost())
    assert game.panel_manager["game"]["boost_button_text"].text == "LOCKED"
    assert game.panel_manager["game"]["build_button_text"].text == format_money(
        game.session.buildings.get_build_cost()
    )


def test_the_highlight_is_recomputed_only_when_the_shown_booster_changes(assets):
    game = make_game(assets, size=3)
    game.session.add_building(1, 2, 2, "left", booster=True)
    game.info_panel.is_active = True
    game.info_panel.building = game.session.buildings[0]
    game._highlight_boosted_tiles()
    tile = game.session.tilemap[0][1]
    assert tile.highlighted

    tile.highlighted = False  # a recompute would light it again
    game._highlight_boosted_tiles()
    assert not tile.highlighted

    game.session.buildings[0].tile = game.session.tilemap[0][
        0
    ]  # the booster moved: recompute
    game._highlight_boosted_tiles()
    assert game.session.tilemap[0][1].highlighted


def _hover_game(assets):
    game = make_game(assets, size=3)
    game.panel_manager.current_panel = "game"
    game.mouse = SimpleNamespace(position=(-1, -1))
    game.session.add_building(1, 2, 2, "left", booster=True)
    game.session.add_building(1, 1, 1, "left")
    booster = next(b for b in game.session.buildings if b.is_booster)
    return game, booster


def _lit(game) -> set[tuple[int, int]]:
    return {
        (t.row_number, t.column_number)
        for t in game.session.tilemap.tiles()
        if t.highlighted
    }


def test_hovering_a_booster_lights_its_tiles_without_a_panel(assets):
    game, booster = _hover_game(assets)

    game._highlight_boosted_tiles()
    assert _lit(game) == set()  # the mouse is elsewhere

    game.mouse.position = booster.rect.center
    game._highlight_boosted_tiles()
    assert _lit(game) == {
        (1, 2),
        (3, 2),
        (2, 1),
        (2, 3),
    }  # the same style as the panel's

    game.mouse.position = (-1, -1)
    game._highlight_boosted_tiles()
    assert _lit(game) == set()


def test_hovering_a_building_or_the_ground_lights_nothing(assets):
    game, _ = _hover_game(assets)
    building = next(b for b in game.session.buildings if not b.is_booster)

    game.mouse.position = building.rect.center
    game._highlight_boosted_tiles()

    assert _lit(game) == set()


def test_hover_highlights_only_on_the_game_panel(assets):
    game, booster = _hover_game(assets)
    game.panel_manager.current_panel = "menu"
    game.mouse.position = booster.rect.center

    game._highlight_boosted_tiles()

    assert _lit(game) == set()


def test_an_open_info_panel_owns_the_highlight_over_the_hover(assets):
    game, booster = _hover_game(assets)
    building = next(b for b in game.session.buildings if not b.is_booster)
    game.info_panel.is_active = True
    game.info_panel.building = (
        building  # a normal building's panel: no highlight at all
    )
    game.mouse.position = booster.rect.center

    game._highlight_boosted_tiles()

    assert _lit(game) == set()


def test_the_hover_does_not_walk_the_tiles_while_nothing_changes(assets):
    game, booster = _hover_game(assets)
    game.mouse.position = booster.rect.center
    game._highlight_boosted_tiles()
    tile = game.session.tilemap[0][1]
    tile.highlighted = False  # a recompute would light it again

    game._highlight_boosted_tiles()

    assert not tile.highlighted


def test_a_booster_placed_with_boost_stays_lit_for_a_moment(assets, monkeypatch):
    game = make_game(assets, size=3, starting_money=100_000)
    game.panel_manager.current_panel = "game"
    game.mouse = SimpleNamespace(
        position=(-1, -1)
    )  # on the toolbar, far from the board
    now = [10_000]
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now[0])
    monkeypatch.setattr("gameplay.session.choice", lambda seq: (2, 2))

    game.create_booster()
    game._highlight_boosted_tiles()
    lit_after_placing = _lit(game)
    now[0] += game.session.buildings.boosters.placed_highlight_ms - 1
    game._highlight_boosted_tiles()
    lit_just_before_the_end = _lit(game)
    now[0] += 1
    game._highlight_boosted_tiles()

    assert lit_after_placing == {(1, 2), (3, 2), (2, 1), (2, 3)}
    assert lit_just_before_the_end == lit_after_placing
    assert _lit(game) == set()


def test_a_placed_highlight_gives_way_to_the_info_panel_and_ignores_buildings(
    assets, monkeypatch
):
    game = make_game(assets, size=3, starting_money=100_000)
    game.panel_manager.current_panel = "game"
    game.mouse = SimpleNamespace(position=(-1, -1))
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: 10_000)
    monkeypatch.setattr("gameplay.session.choice", lambda seq: (2, 2))
    game.create_booster()
    building = game.session.add_building(1, 1, 1, "left")

    game.info_panel.is_active = True
    game.info_panel.building = building  # a normal building's panel owns the screen
    game._highlight_boosted_tiles()

    assert _lit(game) == set()


def test_a_plain_build_does_not_light_anything(assets, monkeypatch):
    game = make_game(assets, size=3, starting_money=100_000)
    game.panel_manager.current_panel = "game"
    game.mouse = SimpleNamespace(position=(-1, -1))
    monkeypatch.setattr("gameplay.session.choice", lambda seq: (2, 2))

    game.create_building()
    game._highlight_boosted_tiles()

    assert _lit(game) == set()


def test_the_dollar_a_merge_makes_of_two_fractions_is_paid_with_its_text(assets):
    game = make_game(assets, size=3, starting_money=0)
    game.session.buildings.on_carried_income = game.show_gain_and_earn
    first = game.session.add_building(1, 1, 1, "left")
    second = game.session.add_building(1, 1, 2, "left")
    first.income_fraction, second.income_fraction = 0.6, 0.6

    game.session.buildings.move("left", game.session.tilemap, MAX_BUILDING_LEVEL)
    game.session.buildings.finish_pending_merges()

    assert game.session.player.money == 1  # no booster multiplier on it
    (merged,) = game.session.buildings
    assert merged.income_fraction == pytest.approx(0.2)
    assert len(game.floating_texts.texts) == 1


def test_a_booster_behind_a_tall_building_does_not_light_when_the_front_sprite_is_hovered(
    assets,
):
    game, booster = _hover_game(assets)  # a booster on (2, 2)
    game.session.add_building(
        11, 3, 3, "left"
    )  # in front of it, taller than the tile's gap
    tower = next(b for b in game.session.buildings if b.level == 11)
    assert game.session.buildings.index(booster) < game.session.buildings.index(
        tower
    )  # drawn first

    def pixels(building):
        solid = sprites.solid_mask(building.age, building.level, building.is_booster)
        w, h = solid.get_size()
        return {
            (building.rect.x + x, building.rect.y + y)
            for x in range(w)
            for y in range(h)
            if solid.get_at((x, y))
        }

    both = pixels(booster) & pixels(tower)
    only_booster = pixels(booster) - pixels(tower)
    assert (
        both and only_booster
    )  # the sprites overlap and the booster shows beside the tower
    game.mouse.position = min(both)
    game._highlight_boosted_tiles()
    assert _lit(game) == set()  # the tower in front owns the pixel

    game.mouse.position = min(only_booster)
    game._highlight_boosted_tiles()
    assert _lit(game) != set()


# ── toolbar hover texts ──────────────────────────────────────────────────────


def _hover_texts(game) -> dict[str, str]:
    """update_button_texts()'s five hover texts, from real FakeText widgets."""
    panel = game.panel_manager["game"]
    names = ("expand", "build", "boost", "next_age")
    for name in names:
        panel[f"{name}_button_text"] = FakeText()
    Game.update_button_texts(game)
    assert all(panel[f"{n}_button_text"].state == "hover" for n in names)
    return {n: panel[f"{n}_button_text"].text for n in names}


def test_hover_texts_are_the_prices_on_an_open_board(assets):
    game = make_game(assets, size=3)
    _finish_the_tasks(game)

    assert _hover_texts(game) == {
        "expand": format_money(game.session.tilemap.get_expand_cost()),
        "build": format_money(game.session.buildings.get_build_cost()),
        "boost": format_money(game.session.buildings.get_booster_cost()),
        "next_age": format_money(game.session.tasks.next_age_cost()),
    }


def test_a_full_board_and_a_locked_boost_show_locked_over_tiles_full(assets):
    game = make_game(assets, size=1)
    game.session.add_building(1, 1, 1)

    unlocked = _hover_texts(game)
    game.session.tasks.reset()
    locked = _hover_texts(game)

    assert (unlocked["build"], unlocked["boost"]) == ("TILES FULL", "TILES FULL")
    assert (locked["build"], locked["boost"]) == ("TILES FULL", "LOCKED")


def test_hover_texts_at_the_largest_board_and_the_last_age(assets):
    game = make_game(assets, size=3, max_size=3)
    game.session.buildings.age_number = game.session.buildings.max_age_number
    game.session.tasks.reset()  # the last age wins over LOCKED

    texts = _hover_texts(game)

    assert (texts["expand"], texts["next_age"]) == ("MAX SIZE", "MAX AGE")


# ── which booster's tiles light up ───────────────────────────────────────────


def test_the_booster_under_the_mouse_wins_over_the_one_just_placed(assets, monkeypatch):
    game, booster = _hover_game(assets)
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: 0)
    placed = game.session.add_building(1, 3, 3, "left", booster=True)
    game._placed_booster, game._placed_until = placed, 1000

    game.mouse.position = booster.rect.center  # on its sprite
    assert game._highlighted_booster() is booster
    game.mouse.position = (-1, -1)
    assert game._highlighted_booster() is placed


def test_a_booster_tile_lights_it_where_no_sprite_is_under_the_mouse(assets):
    game, booster = _hover_game(assets)
    tile = booster.tile
    position = next(
        (x, y)
        for x in range(tile.rect.left, tile.rect.right)
        for y in range(tile.rect.top, tile.rect.bottom)
        if tile.is_mouse_over((x, y))
        and not any(b.is_over((x, y)) for b in game.session.buildings)
    )
    game.mouse.position = position

    assert game._highlighted_booster() is booster


def test_a_front_building_sprite_hides_the_booster_just_placed(assets, monkeypatch):
    game, booster = _hover_game(assets)
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: 0)
    game._placed_booster, game._placed_until = booster, 1000
    building = next(b for b in game.session.buildings if not b.is_booster)
    game.mouse.position = building.rect.center
    assert building.is_over(game.mouse.position)

    assert game._highlighted_booster() is None
