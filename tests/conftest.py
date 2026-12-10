"""Shared pytest setup and fixtures for highrise's app-level test suite.

Run from the repo root (`uv run pytest`, matching how __main__.py assumes
cwd == repo root for its own "config/..."-relative paths).
"""

import os
import platform
import sys
from types import SimpleNamespace
from unittest.mock import Mock

# Dummy SDL drivers so pygame can run headless (e.g. in CI) without opening a
# real window or probing for a sound device. Must be set before pygame is
# imported anywhere.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from gameplay import day_night
import pygamine.app.display
from pygamine import AssetManager, Database, SaveStore
from pygamine.util.localization import localization
from util.paths import LANG_FOLDER

pygame.init()
# Tile/Building load images via convert_alpha(), which raises without a
# display surface. Application.__init__ normally provides one via
# set_resolution(); these tests construct game objects directly, with no
# Application/Game involved, so they need their own.
pygame.display.set_mode((1, 1))


@pytest.fixture(autouse=True)
def desktop_screen_size(monkeypatch):
    """The module-level `set_mode((1, 1))` above makes pygame report a 1x1 screen, and
    pygamine (#113) does not use a window size that doesn't fit the screen by WINDOW_MARGIN.
    Tests that pick a window size need a real desktop's size, so Display reads this one."""
    monkeypatch.setattr(pygamine.app.display, "query_screen_size", lambda: (2560, 1600))


@pytest.fixture(autouse=True)
def no_day_night_prototype(monkeypatch):
    """The day and night prototype's environment variables may be set in the developer's shell:
    no test may inherit them (a test that needs them sets them itself)."""
    monkeypatch.delenv(day_night.ENV_LOOK, raising=False)
    monkeypatch.delenv(day_night.ENV_SECONDS, raising=False)


@pytest.fixture(scope="session")
def assets() -> AssetManager:
    manager = AssetManager()
    manager.load_manifest("config/assets.yaml")
    missing = manager.validate()
    assert not missing, f"Missing assets: {missing}"
    return manager


@pytest.fixture(autouse=True)
def saves_in_tmp(tmp_path, monkeypatch):
    """Every test's Database (the game's save, databases/database.db) and
    SaveStore default to a temporary folder, never the repo's real ones."""
    monkeypatch.setattr(
        Database.__init__, "__defaults__", (str(tmp_path / "databases"),)
    )
    monkeypatch.setattr(SaveStore.__init__, "__defaults__", (str(tmp_path / "saves"),))


@pytest.fixture(autouse=True)
def english_strings():
    """The game's language files, loaded, with English current: the language is
    process-wide state, so no test may inherit another's."""
    localization.load(LANG_FOLDER)
    localization.set_language("en")
    yield
    localization.set_language("en")


# -- the browser (web build tests): a fake page with a localStorage --


class FakeStorage:
    def __init__(self):
        self.items: dict[str, str] = {}

    def getItem(self, key):  # noqa: N802
        return self.items.get(key)

    def setItem(self, key, value):  # noqa: N802
        self.items[key] = value

    def removeItem(self, key):  # noqa: N802
        self.items.pop(key, None)


class FakeDocument:
    """The page's `document`: fullscreen, visibility and focus."""

    def __init__(self):
        self.fullscreenElement = None
        self.documentElement = self
        self.hidden = False
        self.focused = True

    def hasFocus(self):  # noqa: N802
        return self.focused

    def requestFullscreen(self):  # noqa: N802
        self.fullscreenElement = object()

    def exitFullscreen(self):  # noqa: N802
        self.fullscreenElement = None


class FakeWindow:
    """pygbag's `platform.window`: a localStorage, a document, and the page scripts pygamine's
    `pygamine.web` installs with `eval`. A fullscreen request is queued, as a real browser
    answers later: `settle()` applies it, `reject()` refuses it."""

    def __init__(self):
        self.localStorage = FakeStorage()  # noqa: N815
        self.document = FakeDocument()
        self.open = Mock()
        self.fullscreen_requests = []
        self._queued = []

    def eval(self, script):
        if "pygamineFullscreen" in script and not hasattr(self, "pygamineFullscreen"):
            self.pygamineFullscreen = SimpleNamespace(failed=False, changed=False)
            self.pygamineSetFullscreen = self._set_fullscreen
        if "pygamineFocus" in script and not hasattr(self, "pygamineFocus"):
            self.pygamineFocus = SimpleNamespace(lost=False)

    def _set_fullscreen(self, on):
        self.pygamineFullscreen.failed = False
        self.pygamineFullscreen.changed = False
        self.fullscreen_requests.append(on)
        if on != (self.document.fullscreenElement is not None):
            self._queued.append(on)

    def settle(self):
        """The browser answers: every accepted request takes effect."""
        for on in self._queued:
            if on:
                self.document.requestFullscreen()
            else:
                self.document.exitFullscreen()
            self.pygamineFullscreen.changed = True
        self._queued.clear()

    def reject(self):
        """The browser refuses the pending request."""
        self._queued.clear()
        self.pygamineFullscreen.failed = True


@pytest.fixture
def browser(monkeypatch):
    """The page (`platform.window`), with the process pretending to run in it."""
    window = FakeWindow()
    monkeypatch.setattr(platform, "window", window, raising=False)
    monkeypatch.setattr(sys, "platform", "emscripten")
    return window
