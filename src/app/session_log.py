"""The game's session log (pygamine's `logs`): one call, made by both entry points before the
window opens. Files go to `logs/` from source and to the user-data folder in the packaged
build; the web build writes no file."""

from pygamine.app import logs
from pygamine.assets.version import game_version
from util.paths import GAME_NAME


def start_session_log() -> None:
    logs.setup(GAME_NAME, game_version())
