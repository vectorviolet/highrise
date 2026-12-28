from typing import Protocol

import pygame

from app.action_sounds import ActionSounds
from gameplay.buildings.building import Building
from gameplay.session import GameSession
from gameplay.tile_selector import TileSelector
from pygamine import GameAudio, Mouse, PanelManager, web
from ui.dust_effect import DustBursts
from ui.info_panel import InfoPanel

# Game-panel keys that move every building one step (KEYUP).
MOVE_KEYS = {
    pygame.K_RIGHT: "right",
    pygame.K_d: "right",
    pygame.K_LEFT: "left",
    pygame.K_a: "left",
    pygame.K_UP: "up",
    pygame.K_w: "up",
    pygame.K_DOWN: "down",
    pygame.K_s: "down",
}


class GameEventsHost(Protocol):
    """What the menu, play, credits, thanks and board handlers use of `Game`."""

    panel_manager: PanelManager
    audio: GameAudio
    session: GameSession
    settings: dict
    tile_selector: TileSelector
    info_panel: InfoPanel
    action_sounds: ActionSounds
    sell_effect: DustBursts

    @property
    def mouse(self) -> Mouse: ...
    @property
    def click_sound_path(self) -> object:
        """The default sound of an activated button."""

    def play(self) -> None: ...
    def new_game(self) -> None: ...
    def open_panel(self, tab: str) -> None: ...
    def expand(self) -> None: ...
    def create_building(self) -> None: ...
    def create_booster(self) -> None: ...
    def next_age(self) -> None: ...
    def move_buildings(self, rotation: str) -> None: ...
    def show_gain(self, building: Building, amount: int) -> None: ...
    def update_button_texts(self) -> None: ...
    def request_autosave(self) -> None: ...


class GameEvents:
    def __init__(self, game: GameEventsHost) -> None:
        self.game = game

    def clicked(self, button, event) -> bool:
        """True when the mouse clicked the button; an inactive (hidden) one never is."""
        return button.active and button.is_clicked(event, self.game.mouse.position)

    def _is_activated(self, button, event) -> bool:
        """True when the button was activated (click or focused-Space/Enter); silent.
        An inactive (hidden) button never is."""
        if not button.active:
            return False
        return self.clicked(button, event) or (
            event.type == pygame.KEYUP
            and event.key in (pygame.K_SPACE, pygame.K_RETURN)
            and getattr(button, "focused", False)
        )

    def activate(self, button, event) -> bool:
        """True when the button was activated (click or focused-Space/Enter).
        Plays the button's `on_click_sound` (or the default click) on success."""
        activated = self._is_activated(button, event)
        if activated:
            sound = (
                getattr(button, "on_click_sound", None) or self.game.click_sound_path
            )
            if sound is not None:
                self.game.audio.play_sfx(str(sound))
        return activated

    def handle_menu_events(self, event: pygame.event.Event) -> None:
        panel = self.game.panel_manager["menu"]
        if self.activate(panel["play_button"], event):
            self.game.play()
            return
        navigations = (
            ("settings_button", "settings"),
            ("credits_button", "credits"),
            ("exit_button", "exit"),
        )
        for button_name, dest in navigations:
            if self.activate(panel[button_name], event):
                self.game.open_panel(dest)

    def handle_play_events(self, event: pygame.event.Event) -> None:
        panel = self.game.panel_manager["play"]
        if self.activate(panel["new_game_button"], event):
            self.game.new_game()
        elif self.activate(panel["continue_button"], event):
            self.game.open_panel("game")
        elif self.activate(panel["play_back_button"], event):
            self.game.open_panel("menu")

    def handle_credits_events(self, event: pygame.event.Event) -> None:
        panel = self.game.panel_manager["credits"]
        if self.activate(panel["credits_back_button"], event):
            self.game.open_panel("menu")

    def handle_thanks_events(self, event: pygame.event.Event) -> None:
        panel = self.game.panel_manager["thanks"]
        if self.activate(panel["thanks_back"], event):
            self.game.open_panel("menu")
        elif self.activate(panel["thanks_link"], event):
            web.open_in_new_tab(self.game.settings["links"]["itch_page"])

    def handle_game_events(self, event: pygame.event.Event) -> None:
        panel = self.game.panel_manager["game"]

        if self.game.tile_selector.is_active:
            self.game.tile_selector.update_selection()

        # The one guard for board-changing actions (sell, build, NEXT AGE,
        # moves): they wait while buildings slide or a merge is pending.
        board_ready = not self.game.session.buildings.is_busy()

        # While the info panel is open it owns the input.
        if panel["info_panel"].active:
            self._handle_info_panel_event(panel, event, board_ready)
            return

        if self.activate(panel["selection_mode_button"], event):
            self._toggle_selection_mode(panel["selection_mode_button"])

        if self.game.tile_selector.is_active and event.type == pygame.MOUSEBUTTONUP:
            self._pick_tile()

        self._handle_toolbar(panel, event, board_ready)

        if event.type == pygame.KEYUP and board_ready:
            self._handle_move_keys(event.key)

    def _handle_info_panel_event(
        self, panel, event: pygame.event.Event, board_ready: bool
    ) -> None:
        # Selling plays its own sound (in _sell), not the click.
        if board_ready and self._is_activated(panel["sell_button"], event):
            building = self.game.info_panel.building
            assert building is not None, "an open info panel shows a building"
            self._sell(building)
        elif self.activate(panel["close_button"], event):
            self.game.info_panel.close()
        elif (
            self.game.tile_selector.is_active
            and event.type == pygame.MOUSEBUTTONUP
            and not panel["info_panel"].rect.collidepoint(self.game.mouse.position)
        ):
            # A click on another building switches the panel to it (content, image, highlight
            # and the SELL target). A click on the panel itself never reaches the board behind
            # it, and a click on an empty tile changes nothing: the panel stays as it is.
            self._pick_tile()

    def _sell(self, building: Building) -> None:
        if self.game.session.sell(building):
            self.game.show_gain(building, building.sell_price)
            self.game.sell_effect.spawn(building.rect, pygame.time.get_ticks())
            self.game.audio.play_sfx(self.game.action_sounds.sell)
            self.game.request_autosave()
        self.game.info_panel.close()
        self.game.update_button_texts()

    def _toggle_selection_mode(self, button) -> None:
        self.game.tile_selector.is_active = not self.game.tile_selector.is_active
        button.set_base_state("on" if self.game.tile_selector.is_active else "off")

    def _pick_tile(self) -> None:
        """Opens the info panel for the building under the mouse, if any."""
        building = self.game.tile_selector.get_selected_building()
        if building:
            self.game.info_panel.refresh(building)
            self.game.info_panel.open()
            self.game.audio.play_sfx(str(self.game.click_sound_path))

    def _handle_toolbar(
        self, panel, event: pygame.event.Event, board_ready: bool
    ) -> None:
        # expand/build/boost/next_age call methods that play their own sfx, so
        # these use raw is_clicked (not _activate) to avoid double-playing.
        if panel["expand_button"].is_clicked(event, self.game.mouse.position):
            self.game.expand()
        elif not board_ready:
            return
        elif panel["build_button"].is_clicked(event, self.game.mouse.position):
            self.game.create_building()
        elif panel["boost_button"].is_clicked(event, self.game.mouse.position):
            self.game.create_booster()
        elif panel["next_age_button"].is_clicked(event, self.game.mouse.position):
            self.game.next_age()

    def _handle_move_keys(self, key: int) -> None:
        """Space builds; the arrow keys and WASD move the buildings."""
        if key == pygame.K_SPACE:
            self.game.create_building()
        elif key in MOVE_KEYS:
            self.game.move_buildings(MOVE_KEYS[key])
