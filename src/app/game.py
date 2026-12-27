from typing import TYPE_CHECKING
from collections.abc import Callable
import logging
import os
from pathlib import Path
from random import choice

import pygame
import yaml

from app.action_sounds import ActionSounds
from app.game_events import GameEventsMixin
from app.game_persistence import (
    DEFAULT_MASTER_VOLUME,
    GameSettings,
)
from app.web_persistence import WebPersistenceMixin
from domain.player import Player
from gameplay.buildings import sprites
from gameplay.buildings.boosters import BoosterConfig
from gameplay.buildings.building import AGES, Building, Buildings
from gameplay.day_night import DayNight, LitWindows
from gameplay.sky_bodies import MOON, SUN, CloudFade, SkyBodies, SkyFill
from gameplay.stars import Stars
from gameplay.clouds.cloud_container import OneShotCloudAnimation, LoopingCloudAnimation
from gameplay.tasks import AgeTasks, TasksConfig
from gameplay.tile_selector import TileSelector
from gameplay.tilemap import Tilemap
from pygamine import ALPHA_BLIT
from pygamine.app import logs
from pygamine import web
from pygamine import Application
from pygamine import clamp01
from pygamine import AssetManager
from pygamine import packaged_data_dir
from pygamine import PanelLoader
from pygamine import PanelManager
from pygamine import SplashScreen, standard_splash_media
from pygamine import Transform
from pygamine import GameAudio
from pygamine import (
    make_animated_factory,
    make_factory,
    make_scrolling_panel_factory,
    make_text_factory,
)
from pygamine import MenuController
from pygamine import VersionLabelStyle
from pygamine.util.localization import DEFAULT_LANGUAGE, localization, tr
from ui.button_text import YELLOW_TEXT_COLOR, make_button_text_factory
from ui.cash_display import apply_cash_display
from ui.dust_effect import DustBursts, DustConfig, DustLayer
from ui.floating_text import FloatingTextConfig, FloatingTexts
from ui.info_panel import InfoPanel
from ui.money_format import format_money
from ui.odometer import Odometer
from ui.task_list import TaskRow, render_task_list
from ui.ui_scale import DEFAULT_UI_SCALE, UI_SCALES, step_ui_scale
from util.paths import GAME_NAME, LANG_FOLDER, resource_path

if TYPE_CHECKING:
    from pygamine import Database

logger = logging.getLogger(__name__)

# The browser presents this many frames a second (requestAnimationFrame follows the display).
WEB_FPS = 60
# The longest stretch of elapsed time the browser's motion steps catch up in one frame.
WEB_MAX_CATCH_UP_MS = 50

# The window and taskbar icon: the plate-less tower, crisp at the small sizes the OS shows.
WINDOW_ICON = resource_path("assets", "images", "icon", "icon_64.png")
# The version label sits on the yellow menus: 0-255, faded but readable (#1E1D3B over yellow).
VERSION_LABEL_OPACITY = 190

# The cursor's only state, and its hotspot: the pixel of cursor.png (32x32) at the
# pointer's rounded tip, the first fully opaque pixel inside the outline's corner.
CURSOR_STATE = "pointer"
CURSOR_HOTSPOT = (3, 3)

# Manifest key of the background music. Optional: without it the game plays
# no music and hides the music volume control (it would control nothing --
# the splash plays before the saved volumes are applied).
MUSIC_KEY = "bg"
MUSIC_VOLUME_OBJECTS = (
    "music_volume_text",
    "music_volume_minus_button",
    "music_volume_plus_button",
    "music_volume_entry",
    "music_volume_entry_text",
    "music_volume_minus_icon",
    "music_volume_plus_icon",
    "audio_settings_panel",
)
# What sits below the music row on the AUDIO page: with no music it moves up
# into the music row's place, under the shorter panel.
BELOW_MUSIC_OBJECTS = (
    "sfx_volume_text",
    "sfx_volume_minus_button",
    "sfx_volume_plus_button",
    "sfx_volume_entry",
    "sfx_volume_entry_text",
    "sfx_volume_minus_icon",
    "sfx_volume_plus_icon",
    "cancel_button",
    "cancel_button_text",
    "save_button",
    "save_button_text",
)

# The game-panel objects that make up the info panel: children of its root.
INFO_PANEL_OBJECTS = (
    "info_panel",
    "level_text",
    "speed_text",
    "cooldown_text",
    "sell_price_text",
    "close_button",
    "sell_button",
    "sell_button_text",
    "info_panel_building_image",
    "boost_text",
)

# Escape (or the window's close request) on these panels goes back to the
# panel given; "menu", "audio_settings" and "game" are handled separately.
BACK_TARGETS = {
    "play": "menu",
    "settings": "menu",
    "display_settings": "settings",
    "game_settings": "settings",
    "credits": "menu",
    "thanks": "menu",
}

# Localization keys (config/lang/*.yaml) of the window-mode labels.
WINDOW_MODE_KEYS = {
    "fullscreen": "display_settings.modes.fullscreen",
    "borderless": "display_settings.modes.borderless",
    "windowed": "display_settings.modes.windowed",
}


def has_sound(assets: AssetManager, key: str) -> bool:
    """Whether the asset manifest declares the sound `key`."""
    try:
        assets.sound_path(key)
    except KeyError:
        return False
    return True


def format_percent(value: int) -> str:
    """A percentage as text in the current language's format ("50%", Turkish
    "%50"): the sign's place comes from the `common.percent` key."""
    return tr("common.percent", value=value)


def format_volume(volume: float) -> str:
    """A volume in [0, 1] as the settings label text, e.g. 0.5 -> "50%".
    Values outside [0, 1] are clamped first."""
    return format_percent(round(clamp01(volume) * 100))


class Game(GameEventsMixin, WebPersistenceMixin, Application):
    # What _highlight_boosted_tiles last lit up (the booster and where it stood, and the board).
    _highlight_key: tuple | None = None
    _highlight_tilemap: Tilemap | None = None
    # The booster BOOST just placed and the time (ms) its tiles stay lit until.
    _placed_booster: Building | None = None
    _placed_until: int = 0
    # Saved in the database (the Game settings page); the real values are loaded in run().
    skip_intro = False
    ui_scale = DEFAULT_UI_SCALE
    # The task checklist surface and what it was drawn from (rows, UI scale, language).
    _task_list_key: tuple | None = None
    _task_list_surface: pygame.Surface | None = None
    _web_elapsed_ms = 0.0
    _shown_fullscreen: bool | None = (
        None  # what the DISPLAY page's window mode text shows
    )

    @staticmethod
    def _make_database() -> "Database":
        """The save database: in the packaged build's user-data folder, or Database's own
        default (cwd-relative `databases/`) when run from source."""
        from pygamine import Database

        directory = packaged_data_dir(GAME_NAME, "databases")
        if directory is None:
            return Database("database")
        return Database("database", directory=directory)

    def __init__(self) -> None:
        self.settings = yaml.safe_load(Path("config/settings.yaml").read_text())
        localization.load(LANG_FOLDER)
        window = self.settings["window"]
        gameplay = self.settings["gameplay"]
        audio = self.settings["audio"]
        ui = self.settings["ui"]

        self.odometer = Odometer(ui["cash_roll_ms"])
        self.shown_money = 0
        self.floating_text_config = FloatingTextConfig.from_dict(
            self.settings["floating_text"]
        )

        # Every panel position in config/panels.yaml is an absolute pixel
        # coordinate authored against this size -- set before super().__init__()
        # since on_canvas_resized() (see below) can fire during construction
        # (set_fullscreen() there triggers the first _rebuild_window_surface()).
        self._authored_size = tuple(window["size"])
        # on_canvas_resized() rebuilds the panels only once they exist.
        self._panels_built = False

        # The engine sets the icon after the Windows DPI call and before the first set_mode()
        # (X11 and macOS apply an icon only if it is set before the window exists).
        super().__init__(
            tuple(window["size"]),
            window["title"],
            WEB_FPS if web.is_web() else window["fps"],
            window_icon=WINDOW_ICON,
        )

        self._load_assets()
        self._init_gameplay(gameplay)
        self.window_transform = Transform((0, 0), self.size)
        self.panel_manager = PanelManager(ui["background_colors"])
        self._init_money_texts()
        self._init_audio(audio)
        self._load_action_feedback()

        self.info_panel = InfoPanel(self.panel_manager)
        self.tile_selector = TileSelector(self.tilemap, self.mouse, self.buildings)
        self.cloud_animation = OneShotCloudAnimation(self.size)
        self._init_desktop()

        self.handlers = self._handler_table()
        self.menu_controllers: dict = {}

    def _load_assets(self) -> None:
        """The asset manifest; a declared file that is missing stops the launch."""
        self.assets = AssetManager()
        self.assets.load_manifest("config/assets.yaml")
        missing = self.assets.validate()
        if missing:
            raise RuntimeError("Missing assets:\n" + "\n".join(missing))

    def _init_gameplay(self, gameplay: dict) -> None:
        """The player, the board and the rules, from the `gameplay` settings."""
        self.tilemap: Tilemap | None = None
        self.day_night: DayNight | None = None
        self.buildings = Buildings(
            on_merge=self._on_buildings_merged,
            on_payout=self._on_building_payout,
            on_carried_income=self.show_gain_and_earn,
            boosters=BoosterConfig.from_dict(
                self.settings["boosters"], AGES, sprites.level_count(booster=True)
            ),
        )
        self.cloud_count = gameplay["cloud_count"]
        self.max_size = gameplay["max_map_size"]
        self.max_building_level = sprites.checked_max_level(
            gameplay["max_building_level"]
        )
        # The age tasks (config/tasks.yaml): they gate NEXT AGE and unlock BOOST.
        self.tasks = AgeTasks(
            TasksConfig.load(AGES, self.max_building_level, self.max_size**2),
            self.buildings,
            AGES,
        )
        self.starting_money = gameplay["starting_money"]
        self.player = Player()

    def _init_money_texts(self) -> None:
        """The money font and the floating money texts."""
        # The font of the coin's dollar sign and of the floating money text.
        self.money_font_path = str(self.assets.font_path("titillium_black"))
        self.floating_texts = FloatingTexts(
            self.floating_text_config, self.money_font_path
        )
        # The listener _bind_money_display() registered last; replaced on every
        # rebuild so new games don't pile up listeners on the same player.
        self.money_listener: Callable[[int], None] | None = None

    def _init_audio(self, audio: dict) -> None:
        """The audio system, the default volumes of the `audio` settings and the
        sounds' paths."""
        self.audio = GameAudio()
        self.default_music_volume = audio["default_music_volume"]
        self.default_sfx_volume = audio["default_sfx_volume"]
        self.old_master_volume = DEFAULT_MASTER_VOLUME
        self.old_music_volume = self.default_music_volume
        self.old_sfx_volume = self.default_sfx_volume

        self.background_music_sound_path = (
            self.assets.sound_path(MUSIC_KEY)
            if has_sound(self.assets, MUSIC_KEY)
            else None
        )
        self.click_sound_path = self.assets.sound_path("click")
        self.go_back_sound_path = self.assets.sound_path("back")
        self.merge_sound_path = self.assets.sound_path("merge")

    def _handler_table(self) -> dict[str, Callable[[pygame.Event], None]]:
        """The event handler of each panel."""
        return {
            "menu": self.handle_menu_events,
            "play": self.handle_play_events,
            "settings": self.handle_settings_events,
            "display_settings": self.handle_display_settings_events,
            "audio_settings": self.handle_audio_settings_events,
            "game_settings": self.handle_game_settings_events,
            "credits": self.handle_credits_events,
            "game": self.handle_game_events,
            "thanks": self.handle_thanks_events,
        }

    def _init_desktop(self) -> None:
        if not web.is_web():
            # SQLite and the threaded splash are never loaded by the browser.
            self.database = self._make_database()
            self.splash = SplashScreen(
                standard_splash_media(self.audio), skip_completely=True
            )

    def on_canvas_resized(self, new_size: tuple[int, int]) -> None:
        # Every panel in config/panels.yaml is positioned with absolute pixel
        # coordinates authored against self._authored_size (1920x1080) -- the
        # old (pre dynamic-canvas) engine always rendered internally at that
        # fixed size and let _present() bitmap-stretch it onto whatever the
        # real window was, which is what gave the UI "free" scaling on
        # resize. The new engine instead makes self.window track the real
        # display exactly by default, so without this override the UI would
        # stay pinned at its authored pixel positions and visibly shrink
        # into a corner as the real window gets smaller.
        #
        # Recreate the old behavior with render_scale: keep self.window
        # pinned at >= self._authored_size on both axes (never smaller, so
        # nothing authored near the edges gets clipped) regardless of the
        # real window/display size, and let _present()'s existing
        # non-uniform pygame.transform.scale() do the same bitmap stretch
        # the old engine did. max(), not min(), so a non-16:9 pick (e.g. a
        # 16:10 resolution) only ever gains extra canvas on one axis rather
        # than losing it on the other.
        display_w, display_h = self.display_surface.get_size()
        target_scale = max(
            self._authored_size[0] / display_w, self._authored_size[1] / display_h
        )
        if abs(target_scale - self.render_scale) > 1e-9:
            self.set_render_scale(
                target_scale
            )  # re-enters this method with the corrected size
        elif self._panels_built and tuple(new_size) != tuple(
            self.window_transform.size
        ):
            # The panels were laid out against the old canvas (a 16:10 window has
            # more height than 16:9): lay them out again against this one.
            self.rebuild_panels()

    def register_cursor(self, *, software: bool | None = None) -> None:
        """Registers the one cursor state and activates it: pygamine's hardware cursor
        (`software=None` keeps its default: hardware on desktop, drawn by `Mouse.draw()`
        in the browser). The default fractional scaling keeps the on-screen size relative to the
        window, like the old sprite."""
        self.mouse.set_cursors(
            {CURSOR_STATE: (self.assets.image_path("cursor"), CURSOR_HOTSPOT)},
            software=software,
            initial=CURSOR_STATE,
        )

    def _prepare_run(self) -> None:
        # Application.run() would call this itself, but this project needs
        # menu/panel/audio setup interleaved between the splash and the
        # main loop, so it keeps its own run() override for that -- just
        # delegating the splash part instead of duplicating it.
        # The settings come first: the language applies before any panel is
        # built, and "skip intro" decides whether the splash runs at all.
        self.init_database()
        self._apply_settings(self.load_settings())
        if self.skip_intro or web.is_web():
            self.splash = None
        self.show_splash()
        self.register_cursor()

        self.load_data()
        logger.info("Save loaded: %s", self._describe_board())
        self.tile_selector.tilemap = self.tilemap
        self.add_objects()

        self._reset_session_ui()
        self.open_panel("menu")
        if self.background_music_sound_path is not None:
            self.audio.play_music(str(self.background_music_sound_path))

    def run(self) -> None:
        self._prepare_run()
        self.watch_language()
        try:
            super().run()
        finally:
            self.unwatch_language()

    async def run_async(self) -> None:
        """Prepare the same session as desktop, then yield after every frame."""
        self._prepare_run()
        self.watch_language()
        try:
            await super().run_async()
        finally:
            self.unwatch_language()

    def _show_music_controls(self, shown: bool) -> None:
        panel = self.panel_manager["audio_settings"]
        for name in MUSIC_VOLUME_OBJECTS:
            panel[name].active = shown
        panel["audio_settings_panel_no_music"].active = not shown
        if not shown:
            step = panel["sfx_volume_text"].rect.y - panel["music_volume_text"].rect.y
            for name in BELOW_MUSIC_OBJECTS:
                panel[name].rect.y -= step

    def _show_logs_button(self, shown: bool) -> None:
        """The Settings page's LOGS button, only where the logs folder can be opened (a log
        is being written, not on the web or Android). Without it the page keeps the shorter
        panel and GO BACK moves up into its place."""
        panel = self.panel_manager["settings"]
        for name in ("settings_panel", "logs_button", "logs_button_text"):
            panel[name].active = shown
        panel["settings_panel_no_logs"].active = not shown
        if not shown:
            step = panel["logs_button"].rect.y - panel["game_settings_button"].rect.y
            for name in ("settings_back_button", "settings_back_button_text"):
                panel[name].rect.y -= step

    def add_objects(self) -> None:
        """Builds everything: the game world, then the panels."""
        self.add_world_objects()
        self.build_panels()

    def rebuild_panels(self) -> None:
        """Rebuilds the panels at the current UI scale and canvas size and re-texts
        what the YAML cannot. The world (buildings, payouts, the tile selection)
        is not touched; an open info panel closes, since its widgets are new and
        empty."""
        self.build_panels()
        self.info_panel.close()
        self._refresh_ui_texts()

    def add_world_objects(self) -> None:
        """Puts the clouds, tiles, buildings and the sell effect in the game panel. The UI scale
        never reaches them."""
        # Prototype of issue #88, off unless HIGHRISE_DAYNIGHT is set (see gameplay/day_night.py).
        # The sky, stars and sun go behind the clouds; the tint is drawn after the buildings and
        # before the HUD, so only the board is tinted; the moon comes after the tint.
        # Kept across New Game (the same time and look); only added to the panel again.
        if self.day_night is None:
            self.day_night = DayNight.from_env(
                os.environ, self.buildings, self._ground_polygons
            )
        if self.day_night is not None:
            # The sky color first, then the stars (the night tint covers both), then the sun,
            # then the clouds' fade (it only sets their opacity) and the clouds.
            base = tuple(self.settings["ui"]["background_colors"]["game"])
            panel = self.panel_manager
            panel.add_object("game", "sky", SkyFill(self.day_night, base))
            panel.add_object("game", "stars", Stars(self.day_night))
            panel.add_object("game", "sun", SkyBodies(self.day_night, SUN))
        clouds = LoopingCloudAnimation(self.cloud_count, self.size)
        if self.day_night is not None:
            self.panel_manager.add_object(
                "game", "cloud_fade", CloudFade(self.day_night, clouds)
            )
        self.panel_manager.add_object("game", "clouds", clouds)
        self.panel_manager.add_object("game", "tiles", self.tilemap)
        self.panel_manager.add_object("game", "buildings", self.buildings)
        if self.day_night is not None:
            # The tint and light map over the board, then look B's lit windows over them (bright);
            # the sell dust and the rest of the world's effects come after, over the windows.
            self.panel_manager.add_object("game", "day_night", self.day_night)
            self.panel_manager.add_object(
                "game", "lit_windows", LitWindows(self.day_night)
            )
        # With the world, so the toolbar, the cash display and panels stay on top.
        self.panel_manager.add_object(
            "game", "sell_effect", DustLayer(self.sell_effect)
        )
        if self.day_night is not None:
            # After the tint, so the night does not dim it; before the HUD.
            self.panel_manager.add_object(
                "game", "moon", SkyBodies(self.day_night, MOON)
            )

    def _ground_polygons(self) -> list[list[tuple[float, float]]]:
        """The board's tile outlines in window pixels (the day and night prototype keeps the
        ground light to them)."""
        assert self.tilemap is not None
        return [tile.corners_of_unselected_polygon for tile in self.tilemap.tiles()]

    def build_panels(self) -> None:
        """Loads config/panels.yaml into the panel manager and wires up what the
        YAML cannot: the info panel's parent, the menu controllers, the money text."""
        # The widgets about to be replaced must not stay children of the long-lived
        # info panel root.
        if "game" in self.panel_manager and "info_panel" in self.panel_manager["game"]:
            for name in INFO_PANEL_OBJECTS:
                self.panel_manager["game"][name].set_parent(None)

        # Panels are laid out against the canvas as it is now, not the one the
        # Game started with.
        self.window_transform.size = self.size
        self._make_loader().load("config/panels.yaml")
        self._show_music_controls(self.background_music_sound_path is not None)
        self._show_logs_button(logs.can_open_logs_folder())
        self._apply_web_rows()

        self._attach_info_panel()
        panel = self.panel_manager["game"]
        panel["selection_mode_button"].set_base_state(
            "on" if self.tile_selector.is_active else "off"
        )
        self._draw_close_cross()
        self._build_menu_controllers()
        self._bind_money_display()
        self._panels_built = True

    def _make_loader(self) -> PanelLoader:
        """The loader of config/panels.yaml, at the current UI scale."""
        loader = PanelLoader(self.panel_manager, self.window_transform, self.assets)
        # The UI scale reaches every panel object (size, font size, offsets) through
        # the loader; the game world above is not loaded through it, so it stays put.
        loader.scale = self.ui_scale / 100
        # Positions in panels.yaml are authored against this canvas; on a taller or
        # wider one they scale about the authored center and are re-centered.
        loader.authored_size = self._authored_size
        loader.register("object", make_factory(self.assets), default=True)
        loader.register("text", make_text_factory(self.assets))
        loader.register("button_text", make_button_text_factory(self.assets))
        loader.register("animated", make_animated_factory(self.assets))
        loader.register("scrolling_panel", make_scrolling_panel_factory(self.assets))
        return loader

    def _attach_info_panel(self) -> None:
        """Makes the info panel's widgets children of its long-lived root."""
        panel = self.panel_manager["game"]
        for name in INFO_PANEL_OBJECTS:
            panel[name].set_parent(self.info_panel.root)

    def _draw_close_cross(self) -> None:
        """Paints the cross on the info panel's close button, in both its faces."""
        close_button = self.panel_manager["game"]["close_button"]
        # The cross scales with the button and sits in the middle of it.
        for images, key in (
            (close_button.images, "cross_white"),
            (close_button._hover_images, "cross_grey"),
        ):
            image = self.assets.get_image(key)
            icon = pygame.transform.scale(
                image,
                (
                    round(image.get_width() * self.ui_scale / 100),
                    round(image.get_height() * self.ui_scale / 100),
                ),
            )
            button_image = images[None]
            button_image.blit(
                icon,
                (
                    (button_image.get_width() - icon.get_width()) // 2,
                    (button_image.get_height() - icon.get_height()) // 2,
                ),
            )

    def _build_menu_controllers(self) -> None:
        """The keyboard navigation of the menu, play, settings and thanks panels."""
        switch_up = self.assets.sound_path("switch_up")
        switch_down = self.assets.sound_path("switch_down")
        menu_buttons = [
            self.panel_manager["menu"][n]
            for n in (
                "play_button",
                "settings_button",
                "credits_button",
                "exit_button",
            )
        ]
        play_buttons = self._play_buttons()
        settings_buttons = self._settings_buttons()
        self.menu_controllers = {
            "menu": MenuController(menu_buttons, self.audio, switch_up, switch_down),
            "play": MenuController(play_buttons, self.audio, switch_up, switch_down),
            "settings": MenuController(
                settings_buttons, self.audio, switch_up, switch_down
            ),
        }

        self.menu_controllers["thanks"] = MenuController(
            [self.panel_manager["thanks"][n] for n in ("thanks_link", "thanks_back")],
            self.audio,
            switch_up,
            switch_down,
        )

    def _bind_money_display(self) -> None:
        """Paints the cash display and ties the odometer and the floating texts to the
        freshly built widgets."""
        panel = self.panel_manager["game"]
        apply_cash_display(
            panel["money_panel"],
            panel["money_icon"],
            panel["money_text"],
            self.assets,
            self.money_font_path,
        )
        self.floating_texts.scale = self.ui_scale / 100
        money_text = panel["money_text"]
        if self.money_listener is not None:
            self.player.remove_money_listener(self.money_listener)
        # money_text is only the layout (its anchored rectangle, font and color): the
        # odometer owns the text and draws it, rolling.
        money_text.active = False
        money_text.set_text("0")
        gap = round(6 * self.ui_scale / 100)
        self.odometer.bind(
            money_text.rect,
            money_text.font,
            money_text.color,
            panel["money_panel"].rect,
            panel["money_icon"].rect.right + gap,
        )
        self.shown_money = self.player.money
        self.money_listener = self._on_money_changed
        self.player.add_money_listener(self.money_listener)
        self.odometer.snap(format_money(self.player.money))

    def _on_money_changed(self, money: int) -> None:
        direction = 1 if money > self.shown_money else -1
        self.odometer.set_target(
            format_money(money), direction, pygame.time.get_ticks()
        )
        self.shown_money = money

    @property
    def _tilemap(self) -> Tilemap:
        assert self.tilemap is not None, "tilemap not loaded yet"
        return self.tilemap

    def _describe_board(self) -> str:
        """The board in one line, for the session log."""
        tilemap = self._tilemap
        highest = max((b.level for b in self.buildings), default=0)
        return (
            f"age {self.buildings.age_number + 1}, "
            f"{tilemap.row_count}x{tilemap.column_count} tiles, "
            f"{len(self.buildings)} buildings, highest level {highest}, "
            f"money {self.player.money}"
        )

    def _board_is_full(self) -> bool:
        tilemap = self._tilemap
        return len(self.buildings) == tilemap.row_count * tilemap.column_count

    def update_button_texts(self) -> None:
        panel = self.panel_manager["game"]
        for name, text in (
            ("expand_button_text", self._expand_hover_text()),
            ("build_button_text", self._build_hover_text()),
            ("boost_button_text", self._boost_hover_text()),
            ("next_age_button_text", self._next_age_hover_text()),
        ):
            panel[name].set_text(text, state="hover")

    def _expand_hover_text(self) -> str:
        tilemap = self._tilemap
        if tilemap.is_max_size():
            return tr("game.max_size")
        return format_money(tilemap.get_expand_cost())

    def _build_hover_text(self) -> str:
        if self._board_is_full():
            return tr("game.tiles_full")
        return format_money(self.buildings.get_build_cost())

    def _boost_hover_text(self) -> str:
        if not self.tasks.boost_unlocked:
            return tr("game.locked")
        if self._board_is_full():
            return tr("game.tiles_full")
        return format_money(self.buildings.get_booster_cost())

    def _next_age_hover_text(self) -> str:
        if self.buildings.age_number == self.buildings.max_age_number:
            return tr("game.max_age")
        if not self.tasks.all_done():
            # Open tasks lock NEXT AGE however much cash there is.
            return tr("game.locked")
        return format_money(self.tasks.next_age_cost())

    def handle_event(self, event: pygame.Event) -> None:
        super().handle_event(event)
        self.panel_manager.handle_event(event, self.mouse.position)

        if controller := self.menu_controllers.get(self.panel_manager.current_panel):
            controller.handle_event(event, self.mouse.position)
        if handler := self.handlers.get(self.panel_manager.current_panel):
            handler(event)

    def _load_action_feedback(self) -> None:
        """The sounds of build, NEXT AGE and sell, and the dust of a sale."""
        self.action_sounds = ActionSounds.from_config(
            self.settings["action_sounds"], self.assets
        )
        self.sell_effect = DustBursts(
            DustConfig.from_dict(self.settings["sell_effect"])
        )

    def update(self) -> None:
        self.panel_manager.update()
        self._update_world()
        if web.is_web():
            self._update_web_motion()
            self.autosave_if_due()
            self.show_storage_notice_if_due()
        self.floating_texts.update(pygame.time.get_ticks())
        self.sell_effect.update(pygame.time.get_ticks())
        self._close_stale_info_panel()
        self._highlight_boosted_tiles()
        self._update_tasks()

    def _update_world(self) -> None:
        """The world's part of one update that is not a panel's: the buildings and the transition
        clouds. (On the game panel the panel's own update steps the buildings once more, and its
        looping clouds, so a desktop update moves the buildings twice.)"""
        self.buildings.update()
        self.cloud_animation.update()

    def _motion_step(self) -> None:
        """What one more desktop update adds to the frame-count motion (buildings sliding,
        clouds drifting), without the time-based rest of `panel_manager.update()`."""
        self._update_world()
        if self.panel_manager.current_panel == "game":
            game_panel = self.panel_manager["game"]
            game_panel["buildings"].update()
            game_panel["clouds"].update()

    def _update_web_motion(self) -> None:
        # The motion steps are per update, tuned for `window.web_motion_fps` updates a second (the
        # browser's own rate, not the desktop cap `window.fps`), but the browser presents WEB_FPS
        # frames a second. The frame above did one whole update; add the motion steps the elapsed
        # time still owes (about web_motion_fps / WEB_FPS - 1 a frame). The rest of the frame (panels, timers, texts) is time-based. Drop long stalls (a background
        # tab) instead of catching up forever.
        tick_ms = 1000 / self.settings["window"]["web_motion_fps"]
        self._web_elapsed_ms += (
            min(self.clock.get_time(), WEB_MAX_CATCH_UP_MS) - tick_ms
        )
        while self._web_elapsed_ms + 1e-9 >= tick_ms:
            self._web_elapsed_ms -= tick_ms
            self._motion_step()
        # Ask the page only while the label is on screen: every query crosses into JavaScript.
        if self.panel_manager.current_panel == "display_settings":
            fullscreen = self.window_mode == "fullscreen"
            if fullscreen != self._shown_fullscreen:
                self._shown_fullscreen = fullscreen
                self.set_window_mode_label()

    def _update_tasks(self) -> None:
        """Measures and latches the tasks; a newly done one updates the buttons' texts (BOOST
        and NEXT AGE show LOCKED until their tasks are done)."""
        if self.tasks.update():
            self.update_button_texts()

    def _close_stale_info_panel(self) -> None:
        # A finished merge replaces both buildings; don't keep showing (or
        # selling) one that's no longer on the board.
        if self.info_panel.is_active and self.info_panel.building not in self.buildings:
            self.info_panel.close()

    def _highlighted_booster(self) -> Building | None:
        """The booster whose covered tiles light up: the one the open info panel shows, else
        (no panel open) the one under the mouse, on the booster's sprite (the front-most sprite under it) or its tile, else
        the one BOOST just placed while its short highlight lasts."""
        shown = self.info_panel.building
        if self.info_panel.is_active:
            return shown if shown is not None and shown.is_booster else None
        if self.panel_manager.current_panel != "game":
            return None
        under_mouse = self._building_under_mouse()
        if under_mouse is not None:
            return under_mouse if under_mouse.is_booster else None
        if pygame.time.get_ticks() < self._placed_until:
            return self._placed_booster  # just placed with BOOST: lit for a moment
        return None

    def _building_under_mouse(self) -> Building | None:
        """The building whose sprite is in front under the mouse, else the booster whose
        tile the mouse is on."""
        position = self.mouse.position
        # The sprite in front wins: walk front to back and stop at the first opaque pixel under
        # the mouse; a booster lights its tiles only if that sprite is a booster.
        for building in reversed(self.buildings):
            if building.is_over(position):
                return building
        for booster in self.buildings.boosters_on_board():
            if booster.tile.is_mouse_over(position):
                return booster
        return None

    def _highlight_boosted_tiles(self) -> None:
        """Lights up the tiles a booster covers while its info panel is open or the mouse is
        over it, in one style (nothing otherwise). The tiles are only walked when the booster,
        its tile or age, or the board changes: nothing shown costs one comparison per frame."""
        booster = self._highlighted_booster()
        shown = booster if booster is not None and booster in self.buildings else None
        key = (
            None
            if shown is None
            else (shown, shown.tile.row_number, shown.tile.column_number, shown.age)
        )
        tilemap = self._tilemap
        if key == self._highlight_key and tilemap is self._highlight_tilemap:
            return
        self._highlight_key, self._highlight_tilemap = key, tilemap
        for tile in tilemap.tiles():
            tile.highlighted = shown is not None and self.buildings.covers(
                shown, tile.row_number, tile.column_number
            )

    def _on_buildings_merged(self) -> None:
        self.audio.play_sfx(self.merge_sound_path)
        # A merge frees tiles: BUILD's hover text can't keep saying TILES FULL.
        self.update_button_texts()
        self.request_autosave()

    def draw(self) -> None:
        self.panel_manager.draw(self.window)
        if self.panel_manager.current_panel == "game":
            self.odometer.draw(self.window, pygame.time.get_ticks())
            # A panel open over the world (the info panel) is never covered by the
            # texts floating over the world.
            self.floating_texts.draw(
                self.window,
                pygame.time.get_ticks(),
                over_world=not self.info_panel.is_active,
            )
            self._draw_task_list()
        if self.panel_manager.current_panel != "game":
            # Every menu page, never the board. Under the transition clouds, and before the
            # notice slot, which Application draws last.
            self.version_label.draw(self.window)
        self.cloud_animation.draw(self.window)
        super().draw()

    def _task_rows(self) -> list[TaskRow]:
        """The checklist's rows, from the values the last tasks update measured."""
        return [
            TaskRow(
                tr(f"tasks.{task.type}", target=task.target),
                int(value),
                task.target,
                self.tasks.is_done(index),
            )
            for index, (task, value) in enumerate(
                zip(self.tasks.tasks, self.tasks.values)
            )
        ]

    def _task_list(self) -> pygame.Surface:
        """The checklist, repainted only when a shown number, the UI scale or the language
        change (the texts are looked up only then)."""
        key = (
            self.tasks.age_number,
            tuple(int(v) for v in self.tasks.values),
            self.tasks.done,
            self.ui_scale,
            localization.language,
        )
        if key != self._task_list_key or self._task_list_surface is None:
            self._task_list_surface = render_task_list(
                self._task_rows(), self.money_font_path, self.ui_scale / 100
            )
            self._task_list_key = key
        return self._task_list_surface

    def _draw_task_list(self) -> None:
        """The checklist over the NEXT AGE button while the mouse is on it. Nothing in the last
        age, which has no tasks."""
        if not self.tasks.tasks:
            return
        button = self.panel_manager["game"]["next_age_button"]
        if not button.rect.collidepoint(self.mouse.position):
            return
        surface = self._task_list()
        gap = round(10 * self.ui_scale / 100)
        rect = surface.get_rect(midbottom=(button.rect.centerx, button.rect.top - gap))
        self.window.blit(surface, rect, special_flags=ALPHA_BLIT)

    def on_exit_request(self) -> None:
        self.audio.play_sfx(self.go_back_sound_path)
        panel = self.panel_manager.current_panel

        if panel == "menu":
            self.open_panel("exit")
        elif panel == "audio_settings":
            self._revert_audio_settings()
            self.open_panel("settings")
        elif panel == "game":
            if self.info_panel.is_active:
                self.info_panel.close()
            else:
                logger.info("Leaving the board, saving: %s", self._describe_board())
                self.save_game()
                self.open_panel("menu")
        elif panel in BACK_TARGETS:
            self.open_panel(BACK_TARGETS[panel])

    # ── Game mechanics ────────────────────────────────────────────────────────

    def expand(self) -> None:
        tilemap = self._tilemap
        if tilemap.is_max_size() or not self._spend(tilemap.get_expand_cost()):
            return

        tilemap.expand()

        for building in self.buildings:
            building.tile = tilemap[building.tile.row_number - 1][
                building.tile.column_number - 1
            ]

        self.update_button_texts()
        self.audio.play_sfx(self.click_sound_path)
        self.request_autosave()

    def add_building(
        self,
        level,
        row_number,
        column_number,
        door_side: str | None = None,
        *,
        booster: bool = False,
        income_fraction: float = 0.0,
    ) -> Building:
        """Add a building (or a booster) and return it; `door_side=None` picks a random side
        (a newly built one)."""
        tilemap = self._tilemap
        new_building = self.buildings.create(
            level,
            tilemap[row_number - 1][column_number - 1],
            door_side=door_side,
            booster=booster,
            income_fraction=income_fraction,
        )
        self.buildings.append(new_building)
        self.buildings.sort_by_depth()

        # Buildings are also added while a save loads, before the game panel exists.
        if (
            "game" in self.panel_manager
            and "build_button_text" in self.panel_manager["game"]
        ):
            self.update_button_texts()
        return new_building

    def create_building(self) -> None:
        self._build_on_random_empty_tile(self.buildings.get_build_cost())

    def create_booster(self) -> None:
        if not self.tasks.boost_unlocked:
            return
        placed = self._build_on_random_empty_tile(
            self.buildings.get_booster_cost(), booster=True
        )
        if placed is not None:
            # Show what it covers for a moment, though the mouse is on the toolbar.
            self._placed_booster = placed
            self._placed_until = (
                pygame.time.get_ticks() + self.buildings.boosters.placed_highlight_ms
            )

    def _build_on_random_empty_tile(
        self, cost: int, *, booster: bool = False
    ) -> Building | None:
        """Puts a level 1 building (or booster) of the current age on a random empty tile and
        pays `cost`, and returns it; nothing happens (None) when the player can't pay or the
        board is full."""
        if not self.player.can_afford(cost):
            return None

        tilemap = self._tilemap
        all_tiles = {
            (r + 1, c + 1)
            for r in range(tilemap.row_count)
            for c in range(tilemap.column_count)
        }
        occupied = {(b.tile.row_number, b.tile.column_number) for b in self.buildings}
        empty_tiles = list(all_tiles - occupied)

        if empty_tiles:
            row_number, column_number = choice(empty_tiles)
            new_building = self.add_building(
                1, row_number, column_number, booster=booster
            )
            self._spend(cost)
            self.audio.play_sfx(self.action_sounds.build(self.buildings.age_number))
            self.request_autosave()
            return new_building
        return None

    def set_age(self, age_number) -> None:
        if age_number <= self.buildings.max_age_number:
            self.buildings.set_age(age_number)
            self.update_button_texts()

    def next_age(self) -> None:
        if self.buildings.age_number >= self.buildings.max_age_number:
            return
        # Check everything first, then pay: a refused NEXT AGE costs nothing.
        self._update_tasks()
        cost = self.tasks.next_age_cost()
        if not self.tasks.all_done() or not self.player.can_afford(cost):
            return
        paid = self._spend(cost)
        assert paid
        self.set_age(self.buildings.age_number + 1)
        logger.info("Next age: %s", self._describe_board())
        self.audio.play_sfx(self.action_sounds.next_age)
        self.request_autosave()

    def move_buildings(self, rotation: str) -> None:
        if self.tile_selector.is_active:
            return
        self.buildings.move(rotation, self._tilemap, self.max_building_level)
        self.request_autosave()

    def show_gain_and_earn(self, building: Building, amount: int) -> None:
        """Pays `amount` as it is (no booster multiplier) with its "+amount" text over
        `building`: the whole dollar a merge makes of two buildings' held-back cents."""
        self.player.earn(amount)
        self.show_gain(building, amount)

    def _on_building_payout(self, building: Building, amount: int) -> None:
        # The boosters covering the building's tile raise what it earns this moment.
        amount = building.boosted_income(
            amount, self.buildings.income_multiplier(building)
        )
        self.player.earn(amount)
        self.show_gain(building, amount)

    def show_gain(self, building: Building, amount: int) -> None:
        """A green "+amount" over `building`: a payout or a sale."""
        if amount > 0:
            self.floating_texts.gain(
                building.rect.midtop,
                amount,
                pygame.time.get_ticks(),
            )

    def _spend(self, amount: int) -> bool:
        """Pays `amount` if the player can afford it, and floats a red "-amount" down
        from the bottom of the digits, right-aligned with it (it may fall past
        the bottom of the screen). Returns whether it was paid."""
        if not self.player.spend(amount):
            return False
        if amount > 0:
            # The text's top starts at the bottom of the digits: the baseline.
            label = self.panel_manager["game"]["money_text"]
            self.floating_texts.spend(
                (label.rect.right, label.rect.top + label.font.get_ascent()),
                amount,
                pygame.time.get_ticks(),
            )
        return True

    def open_panel(self, tab: str) -> None:
        if tab == "exit":
            if not web.is_web():
                self.exit()
                return
            tab = "thanks"
        if tab == "credits":
            self.panel_manager["credits"][
                "credits_scroller"
            ].reset()  # restart the scroll
        self.panel_manager.open_panel(tab)
        self.cloud_animation.create_clouds()
        if tab == "game":
            logger.info("Board opened: %s", self._describe_board())

    def new_game(self) -> None:
        logger.info("New game: the saved board is deleted")
        self.delete_data()
        self.load_data()
        self.tile_selector.is_active = False
        self.add_objects()
        self._reset_session_ui()
        self.open_panel("game")

    def _reset_session_ui(self) -> None:
        """Brings the UI in line with a freshly loaded session: the age, a closed
        info panel, the toolbar hover texts and the settings labels."""
        self.floating_texts.clear()
        self.sell_effect.clear()
        self.set_age(self.buildings.age_number)
        self.info_panel.close()
        self._refresh_ui_texts()

    def _refresh_ui_texts(self) -> None:
        """Re-texts what panels.yaml cannot: the toolbar hover texts and the
        labels the game sets from code. Touches nothing but texts."""
        self.odometer.snap(format_money(self.player.money))
        self.update_button_texts()
        self.set_master_label(self.audio.master_volume())
        self.set_music_label(self.audio.music_volume())
        self.set_sfx_label(self.audio.sfx_volume())
        self.set_window_size_label()
        self.set_window_mode_label()
        self.set_language_label()
        self.set_skip_intro_label()
        self.set_ui_scale_label()
        self.set_version_label_text()

    def has_save_data(self) -> bool:
        if web.is_web():
            return self.web_save.exists()
        return len(self.buildings) > 0 or self.buildings.age_number > 0

    def play(self) -> None:
        if self.has_save_data():
            self.open_panel("play")
        else:
            self.new_game()

    # ── audio-settings UI labels (volume → `format_percent` text on a panel widget) ──

    def set_master_label(self, volume: float) -> None:
        self.panel_manager["audio_settings"]["master_volume_entry_text"].set_text(
            format_volume(volume)
        )

    def set_music_label(self, volume: float) -> None:
        self.panel_manager["audio_settings"]["music_volume_entry_text"].set_text(
            format_volume(volume)
        )

    def set_sfx_label(self, volume: float) -> None:
        self.panel_manager["audio_settings"]["sfx_volume_entry_text"].set_text(
            format_volume(volume)
        )

    def set_window_size_label(self) -> None:
        w, h = self.resolution
        self.panel_manager["display_settings"]["window_size_entry_text"].set_text(
            f"{w}x{h}"
        )

    def set_window_mode_label(self) -> None:
        if web.is_web():
            panel = self.panel_manager["display_settings"]
            panel["window_mode_text"].set_text(tr("display_settings.modes.fullscreen"))
            key = (
                "common.enabled"
                if self.window_mode == "fullscreen"
                else "common.disabled"
            )
            panel["window_mode_entry_text"].set_text(tr(key))
            return
        self.panel_manager["display_settings"]["window_mode_entry_text"].set_text(
            tr(WINDOW_MODE_KEYS[self.window_mode])
        )

    def _settings_buttons(self) -> list:
        """The Settings page's buttons that are shown, top to bottom."""
        panel = self.panel_manager["settings"]
        names = (
            "display_settings_button",
            "audio_settings_button",
            "game_settings_button",
            "logs_button",
            "settings_back_button",
        )
        return [panel[n] for n in names if panel[n].active]

    def _play_buttons(self) -> list:
        """The play menu's buttons that are shown (a hidden Continue is out of the keyboard
        navigation, its starting focus and its hover)."""
        panel = self.panel_manager["play"]
        names = ("continue_button", "new_game_button", "play_back_button")
        return [panel[n] for n in names if panel[n].active]

    def _apply_web_rows(self) -> None:
        if not web.is_web():
            return
        self._apply_web_continue()
        self._hide_web_rows()

    def _apply_web_continue(self) -> None:
        """Hides Continue while the stored save can't be read, and moves the play menu's
        focus to its first shown button."""
        for name in ("continue_button", "continue_button_text"):
            self.panel_manager["play"][name].active = not self.web_save_invalid
        if controller := self.menu_controllers.get("play"):
            for button in controller.buttons:
                button.focused = False
            controller.buttons = self._play_buttons()
            controller.buttons[0].focused = True

    def _hide_web_rows(self) -> None:
        """Hides the settings rows the browser has no use for."""
        for panel_name, prefix in (
            ("display_settings", "window_size"),
            ("game_settings", "skip_intro"),
        ):
            panel = self.panel_manager[panel_name]
            for suffix in (
                "text",
                "minus_button",
                "plus_button",
                "entry",
                "entry_text",
                "minus_icon",
                "plus_icon",
            ):
                panel[f"{prefix}_{suffix}"].active = False

    def set_ui_scale_label(self) -> None:
        self.panel_manager["display_settings"]["ui_scale_entry_text"].set_text(
            format_percent(self.ui_scale)
        )

    def set_ui_scale(self, ui_scale: int) -> None:
        """Saves a UI scale and applies it at once: the panels are rebuilt at the
        new scale and the panel that is open stays open."""
        if ui_scale not in UI_SCALES:
            raise ValueError(
                f"Unknown UI scale {ui_scale}; expected one of {UI_SCALES}"
            )
        if ui_scale == self.ui_scale:
            return
        self.save_ui_scale(ui_scale)
        logger.info("Setting saved: UI scale %s%%", ui_scale)
        self.ui_scale = ui_scale
        self.version_label.ui_scale = ui_scale / 100
        self.rebuild_panels()

    def step_ui_scale(self, delta: int) -> None:
        self.set_ui_scale(step_ui_scale(self.ui_scale, delta))

    # ── game settings: language and skip intro ──

    def _apply_settings(self, settings: GameSettings) -> None:
        """Applies the saved settings at launch; an unknown saved language
        (a language file removed since) falls back to English."""
        language = settings.language
        if language not in localization.languages():
            language = DEFAULT_LANGUAGE
        localization.set_language(language)
        self.skip_intro = settings.skip_intro
        self.ui_scale = settings.ui_scale
        self.audio.set_master_volume(settings.master_volume)
        # The label uses the game's font and follows its UI scale (see set_ui_scale). The engine's
        # light gray is for dark backgrounds; every menu here is yellow, so it uses the dark navy of
        # the text on yellow buttons, a little faded.
        self.version_label.style = VersionLabelStyle(
            font_file=self.money_font_path,
            color=YELLOW_TEXT_COLOR,
            opacity=VERSION_LABEL_OPACITY,
        )
        self.version_label.ui_scale = self.ui_scale / 100
        self.version_label.enabled = settings.version_label

    def change_language(self, code: str) -> None:
        """Saves and applies a language at once, with no restart."""
        if code not in localization.languages():
            raise KeyError(f"Unknown language '{code}'")
        self.save_language(code)
        logger.info("Setting saved: language %s", code)
        localization.set_language(code)

    def cycle_language(self, delta: int) -> None:
        codes = sorted(localization.languages())
        index = codes.index(localization.language)
        self.change_language(codes[(index + delta) % len(codes)])

    def set_skip_intro(self, skip_intro: bool) -> None:
        self.save_skip_intro(skip_intro)
        logger.info("Setting saved: skip intro %s", skip_intro)
        self.skip_intro = skip_intro
        self.set_skip_intro_label()

    def set_version_label(self, enabled: bool) -> None:
        """Saves and applies the version label's switch at once."""
        self.save_version_label(enabled)
        logger.info("Setting saved: version label %s", enabled)
        self.version_label.enabled = enabled
        self.set_version_label_text()

    def set_version_label_text(self) -> None:
        key = "common.enabled" if self.version_label.enabled else "common.disabled"
        self.panel_manager["display_settings"]["version_label_entry_text"].set_text(
            tr(key)
        )

    def set_language_label(self) -> None:
        self.panel_manager["game_settings"]["language_entry_text"].set_text(
            localization.languages()[localization.language]
        )

    def set_skip_intro_label(self) -> None:
        key = "common.enabled" if self.skip_intro else "common.disabled"
        self.panel_manager["game_settings"]["skip_intro_entry_text"].set_text(tr(key))

    def watch_language(self) -> None:
        """Starts re-texting the code-built labels on a language change. Call
        once the panels exist; pair it with `unwatch_language()`, so a game that
        is over never reacts to the process-wide language again."""
        localization.on_language_changed(self._on_language_changed)

    def unwatch_language(self) -> None:
        localization.remove_language_changed(self._on_language_changed)

    def _on_language_changed(self, code: str) -> None:
        """Re-texts what panels.yaml cannot: the toolbar hover texts and the
        labels the game sets from code (percent values included; the other labels follow their key). The cash
        amount and an open info panel's prices change their number format too."""
        self.odometer.snap(format_money(self.player.money))
        self.info_panel.relocalize()
        self.update_button_texts()
        self.set_master_label(self.audio.master_volume())
        self.set_music_label(self.audio.music_volume())
        self.set_sfx_label(self.audio.sfx_volume())
        self.set_ui_scale_label()
        self.set_version_label_text()
        self.set_window_mode_label()
        self.set_language_label()
        self.set_skip_intro_label()
