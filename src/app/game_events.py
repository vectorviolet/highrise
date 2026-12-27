import logging
from typing import TYPE_CHECKING, Any

import pygame

from pygamine import web
from pygamine.app import logs
from ui.ui_scale import DEFAULT_UI_SCALE

logger = logging.getLogger(__name__)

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

# Audio-settings volume buttons: (button name, channel, volume change).
MASTER_STEPPERS = (
    ("master_volume_plus_button", "master", 0.1),
    ("master_volume_minus_button", "master", -0.1),
)
MUSIC_STEPPERS = (
    ("music_volume_plus_button", "music", 0.1),
    ("music_volume_minus_button", "music", -0.1),
)
SFX_STEPPERS = (
    ("sfx_volume_plus_button", "sfx", 0.1),
    ("sfx_volume_minus_button", "sfx", -0.1),
)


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

    def handle_settings_events(self, event: pygame.event.Event) -> None:
        panel = self.panel_manager["settings"]
        navigations = (
            ("display_settings_button", "display_settings"),
            ("audio_settings_button", "audio_settings"),
            ("game_settings_button", "game_settings"),
            ("settings_back_button", "menu"),
        )
        for button_name, dest in navigations:
            if self._activate(panel[button_name], event):
                if dest == "audio_settings":
                    self._snapshot_audio_settings()
                self.open_panel(dest)
        if self._activate(panel["logs_button"], event):
            logs.open_logs_folder()

    def handle_display_settings_events(self, event: pygame.event.Event) -> None:
        panel = self.panel_manager["display_settings"]
        # Steppers use raw is_clicked: no click sound, no keyboard activation.
        steppers = (
            ("window_mode_minus_button", self._step_window_mode, -1),
            ("window_mode_plus_button", self._step_window_mode, 1),
            ("window_size_minus_button", self._step_resolution, -1),
            ("window_size_plus_button", self._step_resolution, 1),
            ("ui_scale_minus_button", self.step_ui_scale, -1),
            ("ui_scale_plus_button", self.step_ui_scale, 1),
            ("version_label_minus_button", self._toggle_version_label, -1),
            ("version_label_plus_button", self._toggle_version_label, 1),
        )
        for button_name, step, delta in steppers:
            if self._clicked(panel[button_name], event):
                step(delta)
                return
        if self._activate(panel["ui_scale_reset_button"], event):
            self.set_ui_scale(DEFAULT_UI_SCALE)
            self.set_version_label(True)
        elif self._activate(panel["display_back_button"], event):
            self.open_panel("settings")

    def _step_window_mode(self, delta: int) -> None:
        self.cycle_window_mode(delta)
        self.set_window_mode_label()
        self.set_window_size_label()

    def _step_resolution(self, delta: int) -> None:
        self.cycle_resolution(delta)
        self.set_window_size_label()

    def _toggle_version_label(self, _delta: int) -> None:
        self.set_version_label(not self.version_label.enabled)

    def _toggle_skip_intro(self, _delta: int) -> None:
        self.set_skip_intro(not self.skip_intro)

    def handle_audio_settings_events(self, event: pygame.event.Event) -> None:
        panel = self.panel_manager["audio_settings"]
        # Steppers use raw is_clicked: no click sound, no keyboard activation.
        # The music controls are hidden (and ignored) when there's no music.
        has_music = self.background_music_sound_path is not None
        steppers = (
            MASTER_STEPPERS + (MUSIC_STEPPERS if has_music else ()) + SFX_STEPPERS
        )
        for button_name, channel, delta in steppers:
            if self._clicked(panel[button_name], event):
                self._step_volume(channel, delta)
                return
        if self._activate(panel["cancel_button"], event):
            self._revert_audio_settings()
            self.open_panel("settings")
        elif self._activate(panel["save_button"], event):
            self.save_audio_settings()
            logger.info(
                "Setting saved: volume master %.1f, music %.1f, effects %.1f",
                self.audio.master_volume(),
                self.audio.music_volume(),
                self.audio.sfx_volume(),
            )
            self.open_panel("settings")

    def _step_volume(self, channel: str, delta: float) -> None:
        """Changes the "master", "music" or "sfx" volume by `delta` and updates its label."""
        volume = getattr(self.audio, f"{channel}_volume")() + delta
        getattr(self.audio, f"set_{channel}_volume")(volume)
        getattr(self, f"set_{channel}_label")(volume)

    def _snapshot_audio_settings(self) -> None:
        """Remembers the volumes so Cancel or Escape can restore them."""
        self.old_master_volume = self.audio.master_volume()
        self.old_music_volume = self.audio.music_volume()
        self.old_sfx_volume = self.audio.sfx_volume()

    def _revert_audio_settings(self) -> None:
        """Restores the volumes from the last snapshot, with their labels."""
        self.audio.set_master_volume(self.old_master_volume)
        self.set_master_label(self.old_master_volume)
        self.audio.set_music_volume(self.old_music_volume)
        self.set_music_label(self.old_music_volume)
        self.audio.set_sfx_volume(self.old_sfx_volume)
        self.set_sfx_label(self.old_sfx_volume)

    def handle_game_settings_events(self, event: pygame.event.Event) -> None:
        panel = self.panel_manager["game_settings"]
        # Both buttons of a row do the same for a two-value choice. Steppers
        # use raw is_clicked: no click sound, no keyboard activation.
        steppers = (
            ("language_minus_button", self.cycle_language, -1),
            ("language_plus_button", self.cycle_language, 1),
            ("skip_intro_minus_button", self._toggle_skip_intro, -1),
            ("skip_intro_plus_button", self._toggle_skip_intro, 1),
        )
        for button_name, step, delta in steppers:
            if self._clicked(panel[button_name], event):
                step(delta)
                return
        if self._activate(panel["game_settings_back_button"], event):
            self.open_panel("settings")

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
