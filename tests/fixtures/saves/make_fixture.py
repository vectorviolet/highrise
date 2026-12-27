"""Drives an old version's own save code headlessly to make the fixtures of this folder.
Usage, with a tree of that version as the current directory (see README.md):
    python make_fixture.py <version> <out dir>   (v1.0.0, v1.1.0, v1.2.0, web or schema)
"""

import json
import os
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
sys.path[:0] = [str(Path("src").resolve()), str(Path("src/pygamine").resolve())]

import platform

import pygame
import pygamine

version, out = sys.argv[1], Path(sys.argv[2]).resolve()

# Tables as the first versions made them: no door side, booster, fraction or UI scale.
OLDEST_TABLES = (
    "CREATE TABLE buildings(level INTEGER, row INTEGER, column INTEGER)",
    "CREATE TABLE settings(language TEXT, skip_intro INTEGER)",
)


def write_schema() -> None:
    """The `sqlite_master` SQL of a database this version made new, and of the older ones
    in this folder after it migrated them."""
    from pygamine import Database

    from app.game import Game

    schemas = {}
    for start in ("new", "oldest", "v1.0.0", "v1.1.0"):
        shutil.rmtree("databases", ignore_errors=True)
        database = Database("database")
        if start == "oldest":
            for ddl in OLDEST_TABLES:
                database.execute_safely(ddl)
        elif start != "new":
            Path("databases").mkdir()
            shutil.copy(Path(__file__).parent / f"sqlite_{start}.db", database.path)
        game = Game()
        game.init_database()
        game.load_data()
        rows = database.execute_safely(
            "SELECT sql FROM sqlite_master ORDER BY type, name", True
        )
        schemas[start] = [sql for (sql,) in rows]
    (out / "schema_base.json").write_text(
        json.dumps(schemas, indent=2) + "\n", encoding="utf-8"
    )


# (level, row, column, door side, booster, held-back income)
STATES = {
    "v1.0.0": dict(
        age=1,
        size=4,
        money=12345,
        done={0, 2},
        unlocked=True,
        buildings=[
            (3, 1, 1, "left", False, 0.25),
            (1, 2, 3, "right", False, 0.0),
            (2, 3, 2, "left", True, 0.0),
            (5, 4, 4, "right", False, 0.75),
        ],
        language="tr",
        skip=True,
        scale=80,
        label=None,
        volumes=(0.7, 0.4, 0.2),
    ),
    "v1.1.0": dict(
        age=2,
        size=5,
        money=54321,
        done={1},
        unlocked=True,
        buildings=[
            (11, 1, 5, "right", False, 0.5),
            (1, 3, 3, "left", True, 0.0),
            (5, 5, 1, "left", True, 0.0),
            (4, 4, 2, "right", False, 0.125),
        ],
        language="tr",
        skip=True,
        scale=110,
        label=None,
        volumes=(0.6, 0.3, 0.9),
    ),
    "v1.2.0": dict(
        age=2,
        size=6,
        money=777777,
        done={0},
        unlocked=True,
        buildings=[
            (7, 1, 1, "left", False, 0.9),
            (2, 2, 2, "right", False, 0.0),
            (4, 3, 4, "left", True, 0.0),
            (1, 6, 6, "right", False, 0.375),
        ],
        language="en",
        skip=True,
        scale=125,
        label=False,
        volumes=(0.5, 0.8, 0.1),
    ),
}
# Before the web run fakes the platform: pygame then takes itself to be in a browser.
pygame.init()
if version == "schema":
    write_schema()
    sys.exit()
state = STATES["v1.2.0" if version == "web" else version]

if version == "web":
    items = {}
    platform.window = SimpleNamespace(
        localStorage=SimpleNamespace(
            getItem=items.get,
            setItem=items.__setitem__,
            removeItem=lambda key: items.pop(key, None),
        ),
        document=SimpleNamespace(
            fullscreenElement=None, hidden=False, hasFocus=lambda: True
        ),
        eval=lambda script: None,
    )
    platform.window.pygamineFullscreen = SimpleNamespace(failed=False, changed=False)
    platform.window.pygamineFocus = SimpleNamespace(lost=False)
    sys.platform = "emscripten"

from app.game import Game
from gameplay.tilemap import Tilemap

assert Path(pygamine.__file__).resolve().is_relative_to(Path.cwd()), pygamine.__file__

game = Game()
game.init_database()
game._apply_settings(game.load_settings())
game.load_data()
game.tile_selector.tilemap = game.tilemap
game.add_objects()

game.player.money = state["money"]
game.buildings.set_age(state["age"])
game.tilemap = Tilemap(state["size"], game.max_size)
for level, row, column, side, booster, fraction in state["buildings"]:
    game.add_building(
        level, row, column, side, booster=booster, income_fraction=fraction
    )
game.tasks.restore(state["done"], state["unlocked"])
game.save_game()
game.save_language(state["language"])
game.save_skip_intro(state["skip"])
game.save_ui_scale(state["scale"])
if state["label"] is not None:
    game.save_version_label(state["label"])
master, music, sfx = state["volumes"]
game.audio.set_master_volume(master)
game.audio.set_music_volume(music)
game.audio.set_sfx_volume(sfx)
game.save_audio_settings()

out.mkdir(parents=True, exist_ok=True)
if version == "web":
    stores = {Path(key).stem: json.loads(text) for key, text in items.items()}
    (out / "browser_v1.2.0.json").write_text(
        json.dumps(stores, indent=2) + "\n", encoding="utf-8"
    )
    print(items)
else:
    shutil.copy("databases/database.db", out / f"sqlite_{version}.db")
    from pygamine import Database

    db = Database("database")
    for table in ("game", "buildings", "tasks", "settings"):
        print(table, db.execute_safely(f"SELECT * FROM {table}", True))
