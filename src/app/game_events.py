from typing import TYPE_CHECKING, Any

import pygame

from pygamine import web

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


class GameEventsMixin:
    if TYPE_CHECKING:
        # Attributes / methods supplied by the host class (Game).
        def __getattr__(self, name: str) -> Any: ...

    def _clicked(self, button, event) -> bool:
        """True when the mouse clicked the button; an inactive (hidden) one never is."""
        return button.active and button.is_clicked(event, self.mouse.position)

    def _is_activated(self, button, event) -> bool:
        """True when the button was activated (click or focused-Space/Enter); silent.
        An inactive (hidden) button never is."""
        if not button.active:
            return False
        return self._clicked(button, event) or (
            event.type == pygame.KEYUP
            and event.key in (pygame.K_SPACE, pygame.K_RETURN)
            and getattr(button, "focused", False)
        )

    def _activate(self, button, event) -> bool:
        """True when the button was activated (click or focused-Space/Enter).
        Plays the button's `on_click_sound` (or the default click) on success."""
        activated = self._is_activated(button, event)
        if activated:
            sound = getattr(button, "on_click_sound", None) or self.click_sound_path
            if sound is not None:
                self.audio.play_sfx(str(sound))
        return activated

    def handle_menu_events(self, event: pygame.event.Event) -> None:
        panel = self.panel_manager["menu"]
        if self._activate(panel["play_button"], event):
            self.play()
            return
        navigations = (
            ("settings_button", "settings"),
            ("credits_button", "credits"),
            ("exit_button", "exit"),
        )
        for button_name, dest in navigations:
            if self._activate(panel[button_name], event):
                self.open_panel(dest)

    def handle_play_events(self, event: pygame.event.Event) -> None:
        panel = self.panel_manager["play"]
        if self._activate(panel["new_game_button"], event):
            self.new_game()
        elif self._activate(panel["continue_button"], event):
            self.open_panel("game")
        elif self._activate(panel["play_back_button"], event):
            self.open_panel("menu")

    def handle_credits_events(self, event: pygame.event.Event) -> None:
        panel = self.panel_manager["credits"]
        if self._activate(panel["credits_back_button"], event):
            self.open_panel("menu")

    def handle_thanks_events(self, event: pygame.event.Event) -> None:
        panel = self.panel_manager["thanks"]
        if self._activate(panel["thanks_back"], event):
            self.open_panel("menu")
        elif self._activate(panel["thanks_link"], event):
            web.open_in_new_tab(self.settings["links"]["itch_page"])

    def handle_game_events(self, event: pygame.event.Event) -> None:
        panel = self.panel_manager["game"]

        if self.tile_selector.is_active:
            self.tile_selector.update_selection()

        # The one guard for board-changing actions (sell, build, NEXT AGE,
        # moves): they wait while buildings slide or a merge is pending.
        board_ready = not self.buildings.is_busy()

        # While the info panel is open it owns the input.
        if panel["info_panel"].active:
            self._handle_info_panel_event(panel, event, board_ready)
            return

        if self._activate(panel["selection_mode_button"], event):
            self._toggle_selection_mode(panel["selection_mode_button"])

        if self.tile_selector.is_active and event.type == pygame.MOUSEBUTTONUP:
            self._pick_tile()

        self._handle_toolbar(panel, event, board_ready)

        if event.type == pygame.KEYUP and board_ready:
            self._handle_move_keys(event.key)

    def _handle_info_panel_event(
        self, panel, event: pygame.event.Event, board_ready: bool
    ) -> None:
        # Selling plays its own sound (in _sell), not the click.
        if board_ready and self._is_activated(panel["sell_button"], event):
            self._sell(self.info_panel.building)
        elif self._activate(panel["close_button"], event):
            self.info_panel.close()
        elif (
            self.tile_selector.is_active
            and event.type == pygame.MOUSEBUTTONUP
            and not panel["info_panel"].rect.collidepoint(self.mouse.position)
        ):
            # A click on another building switches the panel to it (content, image, highlight
            # and the SELL target). A click on the panel itself never reaches the board behind
            # it, and a click on an empty tile changes nothing: the panel stays as it is.
            self._pick_tile()

    def _sell(self, building) -> None:
        if building in self.buildings:
            self.buildings.remove(building)
            self.player.earn(building.sell_price)
            self.show_gain(building, building.sell_price)
            self.sell_effect.spawn(building.rect, pygame.time.get_ticks())
            self.audio.play_sfx(self.action_sounds.sell)
            self.request_autosave()
        self.info_panel.close()
        self.update_button_texts()

    def _toggle_selection_mode(self, button) -> None:
        self.tile_selector.is_active = not self.tile_selector.is_active
        button.set_base_state("on" if self.tile_selector.is_active else "off")

    def _pick_tile(self) -> None:
        """Opens the info panel for the building under the mouse, if any."""
        building = self.tile_selector.get_selected_building()
        if building:
            self.info_panel.refresh(building)
            self.info_panel.open()
            self.audio.play_sfx(str(self.click_sound_path))

    def _handle_toolbar(
        self, panel, event: pygame.event.Event, board_ready: bool
    ) -> None:
        # expand/build/boost/next_age call methods that play their own sfx, so
        # these use raw is_clicked (not _activate) to avoid double-playing.
        if panel["expand_button"].is_clicked(event, self.mouse.position):
            self.expand()
        elif not board_ready:
            return
        elif panel["build_button"].is_clicked(event, self.mouse.position):
            self.create_building()
        elif panel["boost_button"].is_clicked(event, self.mouse.position):
            self.create_booster()
        elif panel["next_age_button"].is_clicked(event, self.mouse.position):
            self.next_age()

    def _handle_move_keys(self, key: int) -> None:
        """Space builds; the arrow keys and WASD move the buildings."""
        if key == pygame.K_SPACE:
            self.create_building()
        elif key in MOVE_KEYS:
            self.move_buildings(MOVE_KEYS[key])
