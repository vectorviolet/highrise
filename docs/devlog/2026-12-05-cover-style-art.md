# Cover-style building art
<!-- index | refs: #124, PR #125 | area: Art -->

**Date:** 2026-12-05 · **Area:** Art · **Issue:** [#124](https://github.com/vectorviolet/highrise/issues/124) · **PR:** [#125](https://github.com/vectorviolet/highrise/pull/125)

## Context

The buildings were assembled at run time from Kenney's Hexagon Buildings pieces (floors, roofs,
rings) by recipes in `config/buildings.yaml`, with a computed outline and a left or right door
side. They looked like parts of a kit, and nothing about them matched the cover art. The owner
approved a new set drawn in the cover's style: 44 buildings (4 ages x 11 levels), 20 boosters (4
ages x 5 levels), a grass tile, and a window mask for every building level (for the night
windows of #88). They were generated with OpenAI Codex image generation, assembled and
post-processed with scripts outside the repo, and approved as a mock-up of a whole board for each
age before this change.

## Options

**A. Keep the Kenney recipes** and only restyle the pieces. Cheap, but the pieces are the reason for
the old look: every level is the same blocks restacked. Rejected.

**B. The new art, assembled at run time** from generated floor and roof pieces by recipes. Rejected:
the game would still carry the assembly code, the outline and the piece bookkeeping.

**C. Finished pictures** (chosen). The new art is made modularly outside the game (generated
pieces assembled by scripts, then checked level by level), and what ships is one finished picture
per (age, level) at game size. The game only loads and caches them.

Single orientation or a mirrored door side: the owner chose one orientation, so no mirrored
pictures are needed.

| Before (Kenney pieces, outline, door sides) | After (cover style) |
|---|---|
| <img src="img/cover-style-2026-12/wood-inspect-before.png" width="400"> | <img src="img/cover-style-2026-12/wood-inspect-after.png" width="400"> |
| <img src="img/cover-style-2026-12/later-age-before.png" width="400"> | <img src="img/cover-style-2026-12/later-age-after.png" width="400"> |

The four ages, as the game draws them (levels 1 to 11 and three boosters each):

| Wood | Brick |
|---|---|
| <img src="img/cover-style-2026-12/ages-wood.png" width="400"> | <img src="img/cover-style-2026-12/ages-brick.png" width="400"> |
| **Modern** | **Glass** |
| <img src="img/cover-style-2026-12/ages-modern.png" width="400"> | <img src="img/cover-style-2026-12/ages-glass.png" width="400"> |

## Decision

Option C, with one orientation, approved by the owner. The files are `assets/images/buildings/<age>/NN.png`,
`<age>/boosterN.png` and `<age>/masks/NN_mask.png`; `sprites.py` only loads and caches them.

- The ages are `wood`, `brick`, `modern`, `glass` (were wood, rock, sand, stone). Saves store the age
  number, so every save loads as before.
- The recipes and the Kenney pieces are gone, with `scripts/render_building_styles.py` (it rendered the
  recipes), the Hexagon Buildings and Isometric Landscape packs, their licenses and their credits.
- No runtime outline: the art has its own. The anchor and the 10 px lift of a selected building are
  the numbers of the approved mock-up (they matched the old ones); the sprite is centered on the tile
  (the tile is 132 px wide, so its middle is 66 px in; the mock-up used 68) by its own width, since the new sprites differ in width (66 to 102 px).
- The door side is no longer used for drawing. It is still picked, kept and saved, so a save stays
  readable by older versions and no migration is needed.
- The info panel shows the sprite at 1x (its box grew to 102x212 to fit the widest and tallest).
- The board tile is the summer grass tile. The other seasons wait for the seasons prototype.
- The window masks feed the night windows of the day and night prototype (#88, PR #122, merged first):
  `sprites.window_panes` now reads `<age>/masks/NN_mask.png` instead of finding pane pixels in the
  Kenney pieces (see the next section).
- The 4x masters were not in the repo at first; they are now in `art/buildings/masters/` (issue #126).

## Result

Every age looks like the cover. All 44 + 20 sprites and 44 masks load in tests; the tests also check
that the file layout matches `config/buildings.yaml` and that a building stands centered on its tile.
README and store screenshots were retaken at 1920x1080.

## Night windows (day and night prototype, #88)

PR #122 lit the windows of the Kenney pieces at night. With the new art `sprites.window_panes(age,
level, booster)` reads the level's mask instead: one mask per window (pieces of a window less than
2 px apart are one window, specks under 12 px are dropped), left to right then bottom to top; a
booster and a level without windows (wood level 1) have none. `lit_city.py` only changed its key
(no door side) and the day and night look is otherwise as #122 made it. With `HIGHRISE_DAYNIGHT=b`
at night, the lit windows sit exactly on the new glass, some stay dark, and the ground light pools
are under the buildings (modern and glass below; look A, tint only, is the same as before).

| Wood, look B | Wood, close-up |
|---|---|
| <img src="img/cover-style-2026-12/night-wood-look-b.jpg" width="400"> | <img src="img/cover-style-2026-12/night-wood-closeup-look-b.jpg" width="400"> |
| **Modern, look B** | **Glass, look B** |
| <img src="img/cover-style-2026-12/night-modern-look-b.png" width="400"> | <img src="img/cover-style-2026-12/night-glass-look-b.png" width="400"> |
