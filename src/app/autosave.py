"""When the browser saves on its own. It gives the game no QUIT when a tab closes, so the
board is saved shortly after every change (`request`), not only when the player leaves it."""

from collections.abc import Callable

from app.saves import SaveData

# How long after a board change the save waits, so a burst of changes is one write.
AUTOSAVE_DELAY_MS = 2000
# How often the open board is checked for changes nobody asked a save for (the payouts).
AUTOSAVE_INTERVAL_MS = 10_000


class Autosave:
    def __init__(self) -> None:
        self._due: int | None = None
        self._check_at: int | None = None
        # The board as last saved or loaded; None before the first load.
        self.last_saved: SaveData | None = None

    def request(self, now: int) -> None:
        """A save in AUTOSAVE_DELAY_MS (a change inside that wait joins it)."""
        if self._due is None:
            self._due = now + AUTOSAVE_DELAY_MS

    def cancel(self) -> None:
        self._due = None

    def saved(self, board: SaveData) -> None:
        """`board` was just written: nothing is waiting any more."""
        self.cancel()
        self.last_saved = board

    def is_due(self, now: int, busy: bool, has_changes: Callable[[], bool]) -> bool:
        """Whether to save now; call every frame. Every AUTOSAVE_INTERVAL_MS,
        `has_changes` also finds what changed without a request. A merge in progress
        (`busy`) is waited out instead of cut short."""
        if self._check_at is None:
            self._check_at = now + AUTOSAVE_INTERVAL_MS
        elif now >= self._check_at:
            self._check_at = now + AUTOSAVE_INTERVAL_MS
            if has_changes():
                self._due = now
        return self._due is not None and now >= self._due and not busy
