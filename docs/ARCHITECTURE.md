# Architecture

A guided tour of how Highrise is put together, for people reading or changing the code. It is
deliberately high level: the code and its docstrings have the details, and
[`docs/decisions/`](decisions/README.md) records why the bigger choices were made. For how to build
and check changes, see [CONTRIBUTING.md](../CONTRIBUTING.md). (`CLAUDE.md` is the longer,
agent-facing version of this tour.)

## Project layout

```
__main__.py            Entry point: puts src/ and src/pygamine/ on sys.path, starts the session log, runs Game
src/app/               Game (the top-level class), its event handlers, the save stores, action sounds, the session log
src/domain/            Pure data (Player: money)
src/gameplay/          The game session (rules), tilemap, tile selector, age tasks
src/gameplay/buildings/  Building, the Buildings collection, boosters, sprites
src/gameplay/tiles/    Isometric tile and its geometry
src/gameplay/clouds/   The drifting background clouds
src/ui/                Info panel, cash display, odometer, floating texts, dust effect, task list, UI scale
src/util/              Frozen-build resource paths
src/pygamine/          Engine submodule (Application, PanelLoader, Database, GameAudio, ...)
config/                YAML: assets, panels, settings, buildings, tasks, language files
assets/                Images, sounds, fonts (every file listed in assets/SOURCES.yaml)
art/                   Source art (masters, pieces, prompts) the sprites in assets/ are made from; never shipped (art/README.md)
scripts/               Smoke test, README media, cover and banner, building assembly, credits and devlog generators
tests/                 The app's own pytest suite
docs/                  Devlog, decision records, design art, store page text, screenshots
```

The game is built on [pygamine](https://github.com/vectorviolet/pygamine), the author's own engine
layer on top of pygame-ce, pinned as a git submodule in `src/pygamine/`. A change there affects the
other games that use it.

## Entry point and the Game class

`__main__.py` starts the session log, creates `Game()` and calls `run()`. `Game` (`src/app/game.py`) extends
`pygamine.Application`. `Game` builds the panels, owns the session, audio and effects, loads and saves,
and ties them together; the pieces below don't import it, they get callbacks or a protocol of what
they use.

The rules of the game belong to `GameSession` (`src/gameplay/session.py`, `Game.session`): it owns
the player, the board and the age tasks, and buying, expanding, NEXT AGE, moving, selling, payouts
and applying a save. It plays no sound and knows no panel: a rule reports what happened and `Game`
gives the feedback ([ADR 0007](decisions/0007-game-session.md)). The menu, play and board clicks and
keys are handled by `GameEvents` (`game_events.py`, `Game.events`).

The four Settings pages belong to `SettingsScreens` (`settings_screens.py`, `Game.settings_screens`):
their clicks, setters, labels and the volumes Cancel goes back to. `Game` keeps the values and the
store they are saved in; what the screens use of it is the `SettingsHost` protocol in the same file.

The session log is pygamine's `logs` (`app/session_log.py`, called by both entry points before the
window opens). `__main__.py` runs `main` through `logs.run_guarded`, so a crash is logged and shows one
message box.
The root `logging` logger goes to the session's file (`logs/` from source, the user-data folder in the
packaged build; no file in the browser); the game logs the loaded save, New Game, opening and
leaving the board, NEXT AGE and each saved setting at INFO. The Settings page's LOGS button is shown only
when `logs.can_open_logs_folder()` (`Game._show_logs_button`).

## Config-driven UI

Panels, buttons and layout are written in `config/panels.yaml` and built by pygamine's
`PanelLoader`; Python code looks widgets up by name and never hard-codes UI positions or sizes.
`config/assets.yaml` is the asset manifest (fonts, images, sounds by key). The DISPLAY page's UI scale
is applied through the panel loader's scale and rebuilds the panels (`src/ui/ui_scale.py`), so code
that needs a widget's size reads it from the built widget.

Every player-visible string lives in `config/lang/<code>.yaml` (`en.yaml` is the reference and
fallback, `tr.yaml` is Turkish) and is looked up by key (`text_key:` in panels, `tr("key")` in code).
Tests check that every language file has the same keys and that the fonts can draw every character.
Money and percentages go through helpers (`src/ui/money_format.py`) so each language writes them its
own way.

## Tiles, buildings and merging

The board is an isometric grid of `Tile`s (`src/gameplay/tiles/`, collected by `Tilemap`);
selection uses point-in-quadrangle collision. `Buildings` (`src/gameplay/buildings/building.py`) is
the list of `Building`s on the board. It owns moving them (WASD or the arrows) with 2048-style
merging: same-level neighbors merge into one of the next level. Merges are collected during the move
and applied afterwards, and the board-changing actions (move, build, sell, NEXT AGE) wait while
`Buildings.is_busy()`. Buildings talk to the game through callbacks (`on_payout`, `on_merge`), see
[ADR 0001](decisions/0001-building-callbacks.md).

A building's picture is a finished image, `assets/images/buildings/<age>/NN.png` (boosters:
`boosterN.png`), loaded by `sprites.py` and cached per age, level and booster; the counts and the
age names are in `config/buildings.yaml`. There are four ages (`AGES`: wood, brick, modern, glass);
advancing changes every building's look but keeps its level.

Boosters are buildings that earn nothing themselves but raise the income of the buildings on the
tiles they cover. Their numbers are `boosters` in `config/settings.yaml` (checked by `BoosterConfig`)
and their sprites are the `boosterN.png` files of each age.

## Age tasks

`config/tasks.yaml` gives each age but the last two or three tasks (own a building of a level, earn
so much per second, have boosted buildings) and the NEXT AGE cost factor. `AgeTasks`
(`src/gameplay/tasks.py`, `GameSession.tasks`) measures them every frame, keeps the done ones, and unlocks
BOOST when the first age's tasks are done. The checklist over the NEXT AGE button is
`src/ui/task_list.py`.

## Money, feedback and effects

`GameSession` changes the money and reports it: `Game._show_spend` floats what a rule cost and
`Game._on_building_payout` shows what a payout paid, so the cash
display (`src/ui/cash_display.py`, with a rolling-digit `Odometer`) and the floating "+X$" texts
(`src/ui/floating_text.py`) always agree. Selling plays a dust burst (`src/ui/dust_effect.py`).
The info panel (`src/ui/info_panel.py`) shows the selected building at the window's right edge.

## Persistence

Saves are a SQLite database (`database.db`, through pygamine's `Database`) with four
tables: `game` (age, map size, money, volumes), `tasks`, `buildings` (level, position, door side,
booster flag, held-back income) and `settings` (language, skip intro, UI scale, master volume). The
tables are created on first run and older ones are migrated (the added columns are the
`MIGRATIONS` list in `app/sqlite_saves.py`).

`Game.saves` is one of two stores with one interface, the `Saves` protocol in `app/saves.py`:
`SqliteSaves`, or `BrowserSaves` in the browser. A store reads and writes a `SaveData` and the
settings, and never touches `Game`: `Game.load_data` applies a `SaveData`
(`GameSession.apply_save`, with the checks on each building, plus the volumes) and `Game.save_game`
builds one. See
[ADR 0006](decisions/0006-save-stores.md). Leaving the board for the menu saves, and saving first finishes pending
merges. [ADR 0002](decisions/0002-settings-table.md) explains the separate settings table. The file is in `databases/` next to the project when run from source and in the per-user data folder (`%APPDATA%\VectorViolet\highrise\databases` on Windows) in the packaged build ([ADR 0003](decisions/0003-saves-in-the-user-data-folder.md)).

## Audio

Music streams through `pygame.mixer.music` and sound effects play on a pool of channels, through pygamine's `GameAudio`; the
master volume scales both. Build (one sound per age), NEXT AGE and sell have their own sounds,
chosen from `action_sounds` in `config/settings.yaml` by `src/app/action_sounds.py`. The background
track is optional: without the `bg` entry in `config/assets.yaml` the game plays no music and hides
the music volume row.

## Browser runtime

`web/main.py` starts `Game.run_async()`, which prepares the same board, settings
and menus as desktop before entering the yielding engine loop. The generic browser
operations (fullscreen, opening a tab) are pygamine's `pygamine.web`, including the `storage_available()` probe. The browser hides resolution and
intro controls, F11 and the window mode row ask the browser for fullscreen (pygamine does it, and
shows the mode label) and Exit opens a Thanks for playing page on Exit.

In the browser `BrowserSaves` keeps Highrise-specific JSON stores in localStorage, through the
engine's public `SaveStore`. A restore reads the save once and holds every value to a valid one
before the board changes (the checks on a building are shared with desktop); a save that cannot
be read stays stored until an explicit New Game. The board saves on ESC, shortly
after each build, sell, move, merge, NEXT AGE or expand, and every 10 s while it is
open if money or the board changed, since a closed tab gives the game no QUIT (`app/autosave.py`). One
browser notice says when nothing survives a reload (blocked storage, or a refused write;
`app/storage_notices.py`). SQLite is never imported on the browser
path. The browser presents 60 frames a second, so the motion steps (buildings, clouds)
run at the desktop rate inside the frame (a desktop update steps the buildings twice, and
the browser matches that). See [ADR 0004](decisions/0004-web-build.md).

## Tests and scripts

`tests/` is the app's own suite (pygamine has its own); `tests/conftest.py` sets dummy SDL drivers
and temporary saves so tests run headless and never touch a real save. Tests also guard the data:
`test_sources.py` (every asset has a source and license), `test_localization.py` and
`test_devlog_index.py` (the generated index tables). `scripts/smoke_test.py` boots the game headless;
`capture_readme.py` makes the README pictures, `make_cover.py` the cover and banner, and
`gen_credits.py` the generated credits; `gen_store.py` holds the store tool's config, and the devlog
index tables come from pygamine's `devlog_index` tool.
