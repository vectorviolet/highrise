"""The browser's storage warnings, in the engine's shared notice slot."""

import pygame

from pygamine.app.notice import BottomSlot, Notice
from pygamine.util.localization import tr

# The English text a storage notice falls back to (the language files have the real ones).
STORAGE_NOTICE_TEXT = {
    "storage.unavailable": "Browser storage is unavailable. Progress will be lost when you reload or close this tab.",
    "storage.invalid_save": "Saved progress could not be loaded and has been kept. Choose New Game to replace it.",
}

# A storage warning that still applies is shown again after a save attempt, at most this often
# (per warning): the owner's choice over a one-time toast and a notice held until fixed.
STORAGE_NOTICE_REPEAT_MS = 60_000


class StorageNotices:
    def __init__(self, notice: Notice, slot: BottomSlot) -> None:
        self._notice = notice
        self._slot = slot
        self._current = ""  # the storage warning on screen now ("" for none)
        self._queue: tuple[str, ...] = ()  # waiting for the one on screen to end
        # When each warning that applies was last shown (ms ticks).
        self._shown_at: dict[str, int] = {}

    def refresh(self, *, unavailable: bool, invalid_save: bool) -> None:
        """Works out which storage warnings apply: progress that will not survive a reload
        (`unavailable`) and an unreadable save that is kept. The notice slot shows one
        message at a time and the two never fit its two lines together, so they show one
        after the other, the worse news first. Called after every save attempt (and on load
        and New Game): a warning that still applies is shown again then, but at most once
        every STORAGE_NOTICE_REPEAT_MS, so a save that keeps failing does not restart it
        every time. One that stops applying is forgotten, and when none applies any more,
        the one on screen is hidden."""
        keys = []
        if unavailable:
            keys.append("storage.unavailable")
        if invalid_save:
            keys.append("storage.invalid_save")
        now = pygame.time.get_ticks()
        self._shown_at = {k: t for k, t in self._shown_at.items() if k in keys}
        self._queue = tuple(
            k
            for k in keys
            if k not in self._shown_at
            or now - self._shown_at[k] >= STORAGE_NOTICE_REPEAT_MS
        )
        if not keys and self._current:
            self._hide()

    def _hide(self) -> None:
        """Takes our message off the slot, unless something else replaced it already."""
        if self._slot.owner is self._notice and self._slot.text == tr(self._current):
            self._slot.show("", self._notice, 0, 0)  # no hold, no fade: gone at once
        self._current = ""

    def show_if_due(self) -> None:
        """Called every frame: shows the next waiting storage warning (bottom center, the
        shared slot) once the one before it has ended. Not at the change itself, because the
        engine's private-window notice is shown at the first frame and the newest message
        wins: this one must come after it."""
        if self._current and (
            self._slot.owner is not self._notice or self._slot.opacity() == 0
        ):
            self._current = ""  # it ran out, or something newer replaced it
        if self._queue and not self._current:
            key = self._queue[0]
            self._queue = self._queue[1:]
            self._shown_at[key] = pygame.time.get_ticks()
            self._current = key
            self._notice.show(key, STORAGE_NOTICE_TEXT[key])
