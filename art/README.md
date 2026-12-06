# Source art

The game's own source art: what `assets/` is made from. Nothing here is loaded by the game or shipped
(the PyInstaller spec's `datas` and `WebBuildConfig.copied_dirs` name the folders they ship, and `art/` is
not one of them). Everything here was made for Highrise and is MIT-licensed like the code; third-party
files never go in `art/`.

| Folder | Holds | Becomes |
|---|---|---|
| `buildings/masters/<age>/` | The 4x masters: `NN.png` (level 01 to 11), `NN_mask.png` (white = window panes) and `boosterN.png` (1 to 5), for `wood`, `brick`, `modern`, `glass`. | `assets/images/buildings/<age>/` |
| `buildings/pieces/<age>/` | The 10 modular pieces each age's 11 levels are stacked from, `meta.json` (per-piece pitch and porch offsets) and `SOURCES.json` (where each piece was cut from). | the 4x masters and the game sprites, through `scripts/assemble_buildings.py` |
| `buildings/prompts/` | The generation prompts of the art, plain and variant files (see below). | nothing |
| `tile/` | `raw_summer.png`, the generated summer grass tile on a magenta background; `tile_<name>_4x.png`, the base tile and the four season tiles cut out at 4x (528x396); the tile prompts. | `assets/images/tile.png` (the summer tile) |
| `icon/` | `tower_cutout.png` and `tower_simplified_cutout.png`, the cutouts the icon was built from. | `docs/design/icon.png`, `packaging/icon.ico`, `assets/images/icon/icon_64.png` |

The icon master (`docs/design/icon.png`) and the original AI tower (`docs/devlog/img/game-icon/`)
live in `docs/`, so they are not repeated here.

## How the buildings become `assets/`

Sizes below are 4x master pixels (divide by 4 for game pixels).

1. **Generation.** Every image was made with OpenAI Codex's image generation (see
   `assets/SOURCES.yaml`), each level an edit of the previous one: the game's cover as the style
   reference, level 1 for the scale, and the previous level on a tall 1024x1536 canvas. The
   background is a flat chroma key: green `#00FF00` for the wood buildings, magenta `#FF00FF` for
   everything else (the other ages, all boosters including wood's, and the tiles). Windows are one flat pane color per age that nothing else uses: `#FFF2A0`
   (wood, brick), about `#A0E8FC` (modern) and `#C8FAEE` (glass).
2. **Pieces.** The first, whole-sprite versions of the ladder (one obvious change per level) did not
   rise cleanly in height, so the final levels are *modular*: each age has 10 pieces (`ground_door`,
   `ground_window`, `floor`, `floor_balcony`, `roof_basic`, `roof_chimney`, `roof_dormer`,
   `roof_tall`, `roof_spire`, `prop_porch`). They were cut out of the generated whole sprites along
   2:1 isometric V-shaped seams. The only piece that is a direct generation is modern's `roof_tall`
   (a flat roof with a tall penthouse, `prompts/pc_m_roof_tall.txt`).
3. **Assembly.** `scripts/assemble_buildings.py` stacks the pieces on a fixed grid (footprint 264
   px, floor pitch per piece from `meta.json`, a 12 px seam overlap, right wall edge as the
   anchor) following the recipe in the script, closes hairline seams and slits at the joints, and
   checks that the heights rise strictly from level to level. The result is the 4x master and
   its window mask. The crop is made to a width that is a multiple of 4, but not to a height that
   is: 35 of the 44 masters have a height that is not a multiple of 4.
4. **Game size.** The master is downscaled to `width // 4` by `height // 4` with Pillow's LANCZOS
   filter (so a master whose height is not a multiple of 4 is squashed by up to 3 rows, a
   fraction of a game pixel: the shipped sprites were approved that way and the script keeps it), cleaned (alpha under 12
   becomes 0, semi-transparent pixels take the color of their nearest opaque pixel), and its panes
   are snapped to the exact pane color. The window mask (`masks/NN_mask.png`) is the pixels with
   exactly that color.

`uv run scripts/assemble_buildings.py --check` does steps 3 and 4 in memory and compares the 44
masters, 44 game sprites and 44 window masks with the committed files; they are pixel-identical.
That holds with Pillow 12.3 (the script's pinned range); Pillow 13 resamples a few pixels of
a few levels (wood 07 and 11, for example) differently, so `--check` reports those. `--out DIR`
writes the rebuild to a folder (never into `assets/` or `art/`) when you want to replace the
sprites.

**Not rebuilt by the script:**

- **Boosters.** They are whole generated sprites (a gem fountain, one per level and age), cut out
  from the generation with the chroma key, scaled with LANCZOS to game size, and the pink tint
  the magenta key left in the sparkle ring around the gem was recolored to white. Only the
  results are kept: `buildings/masters/<age>/boosterN.png` is the 4x master (it has no mask; boosters
  have no windows), and `assets/` has the game-size sprite. The game-size boosters were recolored
  separately from the masters, so they are not an exact downscale of them.
- **The grass tile.** `assets/images/tile.png` (132x99) is the summer tile, cut from
  `tile/raw_summer.png` (magenta key removed, cropped to its box, LANCZOS), and so is
  `tile_summer_4x.png`. The keying code is not in this repo, and re-cutting the raw file gives a
  close, not identical, picture. The base tile and the spring, autumn and winter tiles were
  separate generations (`tile/prompts/t_*.txt`); only their 4x cut-outs are kept, not their raw
  files, and they are not used yet.
- **The icon.** Built from the original AI tower with a NumPy script (cutout, plate, premultiplied
  LANCZOS exports) that is not in this repo; see `docs/devlog/2026-11-11-game-icon.md`.

## Prompts (`buildings/prompts/`)

Plain text, one file per generated image, sent to Codex together with the reference images named in
the text:

- `common_building.txt`: the text shared by the wood level prompts (the other ages' prompts carry
  their own text, with a magenta background).
- `wNN.txt`, `kNN.txt`, `mNN.txt`, `gNN.txt`: level NN of wood, brick (`k`), modern and glass. Wood
  level 1 comes from the first test and is `w01.txt`. `k01door.txt`, `m01door.txt`, `g01door.txt` are
  the door-only level 1 of the other ages.
- `bwNN.txt`, `bkNN.txt`, `bmNN.txt`, `bgNN.txt`: booster level NN of each age; `b_*.txt` are the
  booster concepts and `a_*.txt` the concepts of the later ages.
- `bk05redo.txt`, `bm05redo.txt`, `bg05redo.txt`: booster level 5 of brick, modern and glass was
  generated a second time because the first one was shorter than level 4 (`notes.md` of the art
  working folder). The redo's picture replaced the first one, so the redo prompt made the shipped
  booster 5 of those three ages (wood has no redo: `bw05.txt`).
- `redo_w06.txt`, `redo_w10.txt`, `redo_m05.txt`: the height redos that were kept.
- Files with a suffix such as `-generation`, `-imagegen`, `-used` or `-final` are variants whose
  text differs from the plain file (hand-written versions for the built-in generator and the
  like). Which of the two made a given shipped level is not recorded.
- `pc_m_roof_tall.txt`: modern's `roof_tall` piece.

Most of the plain prompts end with a line telling Codex to copy the result to `raw/<name>.png`;
those raw generations are not kept (they were 188 MB). The prompts are the record of how the art was made;
they do not reproduce it exactly, because image generation is not deterministic.
