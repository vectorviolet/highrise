"""The browser side of the web build (pygbag, `sys.platform == "emscripten"`).

Everything that touches the browser lives here, so the game asks `is_web()` and
calls these functions, and tests replace them (or pygbag's `platform.window`)
with fakes. On desktop none of them is ever called.
"""

import sys
from typing import Any


def is_web() -> bool:
    """True in the browser build. Read at call time (not import time) so a test
    can pretend to be the browser by patching `sys.platform`."""
    return sys.platform == "emscripten"


def _window() -> Any:
    """pygbag's `platform.window`: the browser's JavaScript `window`."""
    import platform

    # pygbag's platform module adds `window`; the standard library's has none.
    return platform.window  # type: ignore[attr-defined]


def open_in_new_tab(url: str) -> None:
    """Opens `url` in a new browser tab. Needs a click or key press (a button
    press is one), or the browser's pop-up blocker refuses."""
    _window().open(url, "_blank")


def is_fullscreen() -> bool:
    """True while the page is in the browser's fullscreen mode."""
    return _window().document.fullscreenElement is not None


def toggle_fullscreen() -> None:
    """Enters the browser's fullscreen mode, or leaves it. The browser only
    allows this from a click or key press (a button press is one)."""
    window = _window()
    if window.document.fullscreenElement is not None:
        window.document.exitFullscreen()
    else:
        window.document.documentElement.requestFullscreen()


def storage_available() -> bool:
    """True when the browser lets the page keep data in localStorage. In a blocked (private or
    sandboxed) frame pygamine's SaveStore quietly falls back to memory, so nothing it saves
    survives a reload; this is the one probe that tells."""
    try:
        storage = _window().localStorage
        storage.setItem("highrise-probe", "1")
        storage.removeItem("highrise-probe")
    except Exception:  # JS errors surface as arbitrary exception types
        return False
    return True


# The page script (web/template.tmpl) sets this on `window` as the string "1" (private) or "0",
# unset until the browser has answered (it always answers within a few seconds). A plain string
# survives pygbag's JS proxy; tests/test_web.py checks the template uses this name.
PRIVATE_WINDOW_FLAG = "highriseIncognito"


def is_private_window() -> bool | None:
    """True when the page guessed it runs in a private (incognito) window, False when it guessed
    it doesn't, None while the browser hasn't answered yet. The browser has no "is private" flag,
    so the page guesses from the storage quota; a wrong guess only changes whether a notice shows."""
    try:
        value = getattr(_window(), PRIVATE_WINDOW_FLAG, None)
    except Exception:  # JS errors surface as arbitrary exception types
        return None
    return {"1": True, "0": False}.get(value) if isinstance(value, str) else None


def show_notice(message: str) -> None:
    """Shows `message` in the page's notice box (web/template.tmpl); an empty one hides it."""
    _window().document.getElementById("storage-notice").textContent = message
