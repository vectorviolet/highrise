"""The four Settings pages (the hub, Display, Audio and Game): their clicks, the
values they change and the labels the game writes on them from code.

`Game` owns one `SettingsScreens` (`game.settings_screens`) and keeps what the
rest of the game also uses: the values themselves (`ui_scale`, `skip_intro`,
the volumes on `audio`, the window mode and size, the version label), saving
them, building the panels and laying out their rows. This class owns only the
pages' own state, the volumes Cancel goes back to.
"""

import logging
from collections.abc import Callable
from typing import Protocol

import pygame

from app.game_persistence import DEFAULT_MASTER_VOLUME
from pygamine import GameAudio, PanelManager, VersionLabel, clamp01, web
from pygamine.app import logs
from pygamine.util.localization import localization, tr
from ui.ui_scale import DEFAULT_UI_SCALE, UI_SCALES, step_ui_scale

logger = logging.getLogger(__name__)

# Localization keys (config/lang/*.yaml) of the window-mode labels.
WINDOW_MODE_KEYS = {
    "fullscreen": "display_settings.modes.fullscreen",
    "borderless": "display_settings.modes.borderless",
    "windowed": "display_settings.modes.windowed",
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


def format_percent(value: int) -> str:
    """A percentage as text in the current language's format ("50%", Turkish
    "%50"): the sign's place comes from the `common.percent` key."""
    return tr("common.percent", value=value)


def format_volume(volume: float) -> str:
    """A volume in [0, 1] as the settings label text, e.g. 0.5 -> "50%".
    Values outside [0, 1] are clamped first."""
    return format_percent(round(clamp01(volume) * 100))


class SettingsHost(Protocol):
    """What the Settings pages use of `Game`."""

    panel_manager: PanelManager
    audio: GameAudio
    ui_scale: int
    skip_intro: bool
    default_music_volume: float
    default_sfx_volume: float

    @property
    def background_music_sound_path(self) -> object | None:
        """None when the game has no music: the page hides its volume row."""

    @property
    def version_label(self) -> VersionLabel: ...
    @property
    def window_mode(self) -> str: ...
    @property
    def resolution(self) -> tuple[int, int]: ...

    def cycle_window_mode(self, step: int) -> object: ...
    def cycle_resolution(self, step: int) -> object: ...
    def open_panel(self, tab: str) -> None: ...
    def rebuild_panels(self) -> None: ...
    def save_language(self, language: str) -> None: ...
    def save_skip_intro(self, skip_intro: bool) -> None: ...
    def save_ui_scale(self, ui_scale: int) -> None: ...
    def save_version_label(self, version_label: bool) -> None: ...
    def save_audio_settings(self) -> None: ...


class SettingsScreens:
    def __init__(
        self,
        game: SettingsHost,
        clicked: Callable[[object, pygame.event.Event], bool],
        activate: Callable[[object, pygame.event.Event], bool],
    ) -> None:
        """`clicked` is true when the mouse clicked a button, silently; `activate`
        also takes Space/Enter on a focused button and plays its click sound."""
        self.game = game
        self._clicked = clicked
        self._activate = activate
        self.old_master_volume = DEFAULT_MASTER_VOLUME
        self.old_music_volume = game.default_music_volume
        self.old_sfx_volume = game.default_sfx_volume

    # ── events ──

    def handle_settings_events(self, event: pygame.event.Event) -> None:
        panel = self.game.panel_manager["settings"]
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
                self.game.open_panel(dest)
        if self._activate(panel["logs_button"], event):
            logs.open_logs_folder()

    def handle_display_settings_events(self, event: pygame.event.Event) -> None:
        panel = self.game.panel_manager["display_settings"]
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
            self.game.open_panel("settings")

    def handle_audio_settings_events(self, event: pygame.event.Event) -> None:
        panel = self.game.panel_manager["audio_settings"]
        # Steppers use raw is_clicked: no click sound, no keyboard activation.
        # The music controls are hidden (and ignored) when there's no music.
        has_music = self.game.background_music_sound_path is not None
        steppers = (
            MASTER_STEPPERS + (MUSIC_STEPPERS if has_music else ()) + SFX_STEPPERS
        )
        for button_name, channel, delta in steppers:
            if self._clicked(panel[button_name], event):
                self._step_volume(channel, delta)
                return
        if self._activate(panel["cancel_button"], event):
            self.revert_audio_settings()
            self.game.open_panel("settings")
        elif self._activate(panel["save_button"], event):
            self.game.save_audio_settings()
            logger.info(
                "Setting saved: volume master %.1f, music %.1f, effects %.1f",
                self.game.audio.master_volume(),
                self.game.audio.music_volume(),
                self.game.audio.sfx_volume(),
            )
            self.game.open_panel("settings")

    def handle_game_settings_events(self, event: pygame.event.Event) -> None:
        panel = self.game.panel_manager["game_settings"]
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
            self.game.open_panel("settings")

    # ── changing the settings ──

    def _step_window_mode(self, delta: int) -> None:
        self.game.cycle_window_mode(delta)
        self.set_window_mode_label()
        self.set_window_size_label()

    def _step_resolution(self, delta: int) -> None:
        self.game.cycle_resolution(delta)
        self.set_window_size_label()

    def set_ui_scale(self, ui_scale: int) -> None:
        """Saves a UI scale and applies it at once: the panels are rebuilt at the
        new scale and the panel that is open stays open."""
        if ui_scale not in UI_SCALES:
            raise ValueError(
                f"Unknown UI scale {ui_scale}; expected one of {UI_SCALES}"
            )
        if ui_scale == self.game.ui_scale:
            return
        self.game.save_ui_scale(ui_scale)
        logger.info("Setting saved: UI scale %s%%", ui_scale)
        self.game.ui_scale = ui_scale
        self.game.version_label.ui_scale = ui_scale / 100
        self.game.rebuild_panels()

    def step_ui_scale(self, delta: int) -> None:
        self.set_ui_scale(step_ui_scale(self.game.ui_scale, delta))

    def set_version_label(self, enabled: bool) -> None:
        """Saves and applies the version label's switch at once."""
        self.game.save_version_label(enabled)
        logger.info("Setting saved: version label %s", enabled)
        self.game.version_label.enabled = enabled
        self._set_version_label_text()

    def _toggle_version_label(self, _delta: int) -> None:
        self.set_version_label(not self.game.version_label.enabled)

    def revert_audio_settings(self) -> None:
        """Restores the volumes from the last snapshot, with their labels."""
        audio = self.game.audio
        audio.set_master_volume(self.old_master_volume)
        self.set_master_label(self.old_master_volume)
        audio.set_music_volume(self.old_music_volume)
        self.set_music_label(self.old_music_volume)
        audio.set_sfx_volume(self.old_sfx_volume)
        self.set_sfx_label(self.old_sfx_volume)

    def _snapshot_audio_settings(self) -> None:
        """Remembers the volumes so Cancel or Escape can restore them."""
        self.old_master_volume = self.game.audio.master_volume()
        self.old_music_volume = self.game.audio.music_volume()
        self.old_sfx_volume = self.game.audio.sfx_volume()

    def _step_volume(self, channel: str, delta: float) -> None:
        """Changes the "master", "music" or "sfx" volume by `delta` and updates its label."""
        volume = getattr(self.game.audio, f"{channel}_volume")() + delta
        getattr(self.game.audio, f"set_{channel}_volume")(volume)
        getattr(self, f"set_{channel}_label")(volume)

    def change_language(self, code: str) -> None:
        """Saves and applies a language at once, with no restart."""
        if code not in localization.languages():
            raise KeyError(f"Unknown language '{code}'")
        self.game.save_language(code)
        logger.info("Setting saved: language %s", code)
        localization.set_language(code)

    def cycle_language(self, delta: int) -> None:
        codes = sorted(localization.languages())
        index = codes.index(localization.language)
        self.change_language(codes[(index + delta) % len(codes)])

    def set_skip_intro(self, skip_intro: bool) -> None:
        self.game.save_skip_intro(skip_intro)
        logger.info("Setting saved: skip intro %s", skip_intro)
        self.game.skip_intro = skip_intro
        self._set_skip_intro_label()

    def _toggle_skip_intro(self, _delta: int) -> None:
        self.set_skip_intro(not self.game.skip_intro)

    # ── labels set from code (panels.yaml cannot) ──

    def refresh_labels(self) -> None:
        """Writes every label on the Settings pages from the current values."""
        self.set_window_size_label()
        self.relocalize()

    def relocalize(self) -> None:
        """Rewrites the labels whose text depends on the language."""
        self.set_master_label(self.game.audio.master_volume())
        self.set_music_label(self.game.audio.music_volume())
        self.set_sfx_label(self.game.audio.sfx_volume())
        self._set_ui_scale_label()
        self._set_version_label_text()
        self.set_window_mode_label()
        self._set_language_label()
        self._set_skip_intro_label()

    def _set_entry_text(self, panel: str, name: str, text: str) -> None:
        self.game.panel_manager[panel][name].set_text(text)

    def set_master_label(self, volume: float) -> None:
        self._set_entry_text(
            "audio_settings", "master_volume_entry_text", format_volume(volume)
        )

    def set_music_label(self, volume: float) -> None:
        self._set_entry_text(
            "audio_settings", "music_volume_entry_text", format_volume(volume)
        )

    def set_sfx_label(self, volume: float) -> None:
        self._set_entry_text(
            "audio_settings", "sfx_volume_entry_text", format_volume(volume)
        )

    def set_window_size_label(self) -> None:
        w, h = self.game.resolution
        self._set_entry_text("display_settings", "window_size_entry_text", f"{w}x{h}")

    def set_window_mode_label(self) -> None:
        if web.is_web():
            self._set_entry_text(
                "display_settings",
                "window_mode_text",
                tr("display_settings.modes.fullscreen"),
            )
            fullscreen = self.game.window_mode == "fullscreen"
            key = "common.enabled" if fullscreen else "common.disabled"
        else:
            key = WINDOW_MODE_KEYS[self.game.window_mode]
        self._set_entry_text("display_settings", "window_mode_entry_text", tr(key))

    def _set_ui_scale_label(self) -> None:
        self._set_entry_text(
            "display_settings",
            "ui_scale_entry_text",
            format_percent(self.game.ui_scale),
        )

    def _set_version_label_text(self) -> None:
        key = "common.enabled" if self.game.version_label.enabled else "common.disabled"
        self._set_entry_text("display_settings", "version_label_entry_text", tr(key))

    def _set_language_label(self) -> None:
        self._set_entry_text(
            "game_settings",
            "language_entry_text",
            localization.languages()[localization.language],
        )

    def _set_skip_intro_label(self) -> None:
        key = "common.enabled" if self.game.skip_intro else "common.disabled"
        self._set_entry_text("game_settings", "skip_intro_entry_text", tr(key))
