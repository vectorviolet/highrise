"""The browser bits that are the game's own (pygbag, `sys.platform == "emscripten"`).

The generic helpers (`is_web`, fullscreen, opening a tab) are pygamine's `pygamine.web`.
Only what is specific to Highrise is here, so tests replace pygbag's `platform.window` with
a fake. On desktop it is never called.
"""

from typing import Any


def _window() -> Any:
    """pygbag's `platform.window`: the browser's JavaScript `window`."""
    import platform

    # pygbag's platform module adds `window`; the standard library's has none.
    return platform.window  # type: ignore[attr-defined]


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
