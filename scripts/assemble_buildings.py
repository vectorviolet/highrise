# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy>=2.5", "scipy>=1.18", "pillow>=12.3,<13"]
# ///
"""Rebuild the 44 building sprites from the modular pieces in art/buildings/pieces/.

Run from anywhere (uv reads the dependencies above; the game's own environment does not
have numpy or scipy):

    uv run scripts/assemble_buildings.py --check
    uv run scripts/assemble_buildings.py --out build/buildings [--age wood ...]

``--check`` rebuilds everything in memory and compares it with the committed files: the
4x masters in art/buildings/masters/ and the game-size sprites and window masks in
assets/images/buildings/. It writes nothing. ``--out DIR`` writes the result to DIR
(``DIR/masters/<age>/NN.png`` and ``NN_mask.png`` at 4x, ``DIR/game/<age>/NN.png`` and
``DIR/game/<age>/masks/NN_mask.png`` at game size, laid out like assets/images/buildings/),
and refuses a DIR inside assets/ or art/: copy the files over by hand once you have looked
at them. One of the two is required, so a plain run never overwrites anything.

Per age, 10 pieces (``ground_door``, ``ground_window``, ``floor``, ``floor_balcony``,
``roof_basic``, ``roof_chimney``, ``roof_dormer``, ``roof_tall``, ``roof_spire``,
``prop_porch``) are stacked on a fixed grid, bottom to top, following RECIPE. Sizes are
4x master pixels (divide by 4 for game pixels). The pieces share one footprint width W and
the right wall edge is the anchor, so heights rise by one floor pitch per floor. After
stacking, hairline seams and slits at the joints are closed, then the master is
downscaled 4x with LANCZOS, cleaned (alpha under 12 becomes 0, semi-transparent pixels take
the color of their nearest opaque pixel) and its window panes are snapped back to the exact
pane color, which is what the window mask (white = pane) is made of. Boosters and the tile
are not built here: see art/README.md.

The committed game sprites were made with Pillow 12.3.x; Pillow 13 resamples a few pixels
differently, which is why the dependency is capped. The grid and the recipe are the
numbers the committed art was built with, so changing them changes the art.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image
from scipy import ndimage as ndi

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "art" / "buildings"
SPRITES = ROOT / "assets" / "images" / "buildings"

SCALE = 4  # master pixels per game pixel
W = 264  # footprint (wall) width of every age
H = 80  # default pitch of one floor
G = 90  # default pitch of the ground piece
GW = 8  # ground_window is this much taller than ground_door
BW = 8  # floor_balcony is this much taller than floor
S = 12  # seam overlap: a piece sits S px lower so its bottom edge hides the rim below
PORCH_DX = 38  # default: the porch hangs this far left of the ground's left wall edge
PORCH_DY = 0  # default: the porch's bottom is this far below the ground's lowest corner
XR = 1200  # x of the right wall edge on the scratch canvas
CANVAS = (
    2400,
    1600,
)  # scratch canvas (width, height); the building stands at the bottom
BASE_MARGIN = 200  # rows between the lowest corner and the scratch canvas's bottom
SLIT_GAP = (
    41  # a see-through column shorter than this at a joint is closed (10 game px)
)
RGBA = "RGBA"
Mask = NDArray[np.bool_]


@dataclass(frozen=True)
class Style:
    """How an age is drawn: its chroma key and its flat window pane color."""

    key: str  # "green" or "magenta"
    pane: tuple[int, int, int]
    tolerance: tuple[int, int, int]  # per-channel distance that still counts as pane


STYLES = {
    "wood": Style("green", (255, 242, 160), (22, 22, 40)),
    "brick": Style("magenta", (255, 242, 160), (18, 18, 26)),
    "modern": Style("magenta", (160, 232, 252), (26, 14, 10)),
    "glass": Style("magenta", (200, 250, 238), (24, 12, 16)),
}

# Bottom to top; prop_porch is an overlay. Modern's roof_* pieces are flat roofs.
RECIPE: dict[int, list[str]] = {
    1: ["ground_door", "roof_basic"],
    2: ["ground_window", "roof_basic"],
    3: ["ground_window", "roof_chimney"],
    4: ["ground_window", "floor", "roof_chimney"],
    5: ["ground_window", "floor_balcony", "roof_chimney"],
    6: ["ground_window", "floor_balcony", "roof_dormer"],
    7: ["ground_window", "floor_balcony", "floor", "roof_dormer"],
    8: ["ground_window", "floor_balcony", "floor", "roof_dormer", "prop_porch"],
    9: ["ground_window", "floor_balcony", "floor", "roof_tall", "prop_porch"],
    10: ["ground_window", "floor_balcony", "floor", "floor", "roof_tall", "prop_porch"],
    11: [
        "ground_window",
        "floor_balcony",
        "floor",
        "floor",
        "roof_spire",
        "prop_porch",
    ],
}


@dataclass(frozen=True)
class Piece:
    """One cropped piece, its pane mask and its placement numbers (from meta.json)."""

    image: Image.Image
    mask: Mask
    pitch: int | None  # bottom V to top V; None: the grid default
    porch_dx: int | None
    porch_dy: int | None


@dataclass(frozen=True)
class Sprites:
    """One assembled level: the 4x master and mask, the game-size sprite and mask."""

    master: Image.Image
    master_mask: Mask
    game: Image.Image
    game_mask: Mask


def snap_panes(image: Image.Image, style: Style, grow: int) -> tuple[Image.Image, Mask]:
    """Set every pane-colored pixel to the exact pane color and return the mask.

    ``grow`` > 0 lets the mask grow by that many pixels (only into pixels within twice the
    tolerance) and fills its holes, so a gradient in a window leaves no ragged mask. Specks
    that are under 8 percent of the biggest pane (stone trim, highlights) are dropped.
    """
    pixels = np.asarray(image).copy()
    opaque = pixels[..., 3] > 250
    color = pixels[..., :3].astype(int)
    center = _pane_center(color, opaque, style)
    diff = np.abs(color - np.array(center))
    tol = np.array(style.tolerance)
    mask = (diff <= tol).all(axis=2) & opaque
    mask = _keep_big(mask, 0.08)
    if grow:
        near = (diff <= 2 * tol).all(axis=2) & opaque
        mask = ndi.binary_dilation(mask, iterations=grow) & (near | mask)
        closed = ndi.binary_closing(mask, iterations=max(1, grow)) | mask
        mask = ndi.binary_fill_holes(closed) & opaque
        labels, count = ndi.label(mask)
        if count:
            sizes = ndi.sum(mask, labels, range(1, count + 1))
            keep = [i + 1 for i, size in enumerate(sizes) if size >= 6 * grow**2]
            mask = np.isin(labels, keep)
    pixels[mask, :3] = style.pane
    return Image.fromarray(pixels, RGBA), mask


def _pane_center(
    color: NDArray[np.int_], opaque: Mask, style: Style
) -> tuple[int, ...]:
    """The pane color to measure against.

    The pale yellow ages use the sprite's own median pane color (the generator draws it
    a bit warmer or darker per piece); the others use the nominal color.
    """
    if style.pane != (255, 242, 160):
        return style.pane
    pale = (
        opaque
        & (color[..., 0] > 235)
        & (color[..., 1] > 195)
        & (color[..., 2] < 185)
        & (color[..., 1] - color[..., 2] > 35)
    )
    labels, count = ndi.label(pale)
    if not count:
        return style.pane
    sizes = ndi.sum(pale, labels, range(1, count + 1))
    big = np.isin(
        labels, [i + 1 for i, size in enumerate(sizes) if size >= 0.3 * sizes.max()]
    )
    return tuple(int(v) for v in np.median(color[big], axis=0))


def _keep_big(mask: Mask, fraction: float) -> Mask:
    """Drop the connected parts smaller than ``fraction`` of the biggest one."""
    labels, count = ndi.label(mask)
    if not count:
        return mask
    sizes = ndi.sum(mask, labels, range(1, count + 1))
    keep = [i + 1 for i, size in enumerate(sizes) if size >= fraction * sizes.max()]
    return np.isin(labels, keep)


def clean(image: Image.Image) -> Image.Image:
    """After a resize: alpha under 12 becomes 0 and each semi-transparent pixel takes the
    color of its nearest opaque pixel (no key-colored fringe is left)."""
    pixels = np.asarray(image).copy()
    alpha = pixels[..., 3]
    alpha[alpha < 12] = 0
    semi = alpha < 250
    if semi.any() and (~semi).any():
        idx = ndi.distance_transform_edt(
            semi, return_distances=False, return_indices=True
        )
        pixels[..., :3] = pixels[idx[0], idx[1]][..., :3]
    pixels[alpha == 0, :3] = 0
    return Image.fromarray(pixels, RGBA)


def drop_key_halo(image: Image.Image, key: str) -> Image.Image:
    """Make every key-tinted pixel fully transparent (the halo of the chroma key)."""
    pixels = np.asarray(image).copy()
    c = pixels[..., :3].astype(int)
    if key == "green":
        tint = (
            (c[..., 1] - np.maximum(c[..., 0], c[..., 2]) >= 50)
            & (c[..., 1] >= 200)
            & (c[..., 0] <= 100)
            & (c[..., 2] <= 100)
        )
    else:
        tint = np.minimum(c[..., 0], c[..., 2]) - c[..., 1] >= 40
    pixels[tint] = 0
    return Image.fromarray(pixels, RGBA)


def load_piece(folder: Path, name: str, style: Style) -> Piece:
    """Read ``<name>.png`` (cropped to its box) and its entry of ``meta.json``."""
    image = Image.open(folder / f"{name}.png").convert(RGBA)
    box = image.getbbox()
    if box is None:
        raise ValueError(f"{folder / name}.png is empty")
    image = drop_key_halo(image.crop(box), style.key)
    image, mask = snap_panes(image, style, 3)
    mask &= np.asarray(image)[..., 3] > 250
    meta_path = folder / "meta.json"
    meta = json.loads(meta_path.read_text()).get(name, {}) if meta_path.exists() else {}
    return Piece(
        image, mask, meta.get("pitch"), meta.get("porch_dx"), meta.get("porch_dy")
    )


def _alpha_fill(arr: NDArray[np.uint8], fill: Mask) -> None:
    """Make the ``fill`` pixels opaque, with the color of the nearest fully opaque pixel."""
    if not fill.any():
        return
    full = arr[..., 3] == 255
    idx = ndi.distance_transform_edt(~full, return_distances=False, return_indices=True)
    arr[fill, :3] = arr[idx[0][fill], idx[1][fill]][..., :3]
    arr[fill, 3] = 255


def close_seams(canvas: Image.Image) -> Image.Image:
    """Close hairlines inside the silhouette where two pieces' cut edges do not meet.

    Real openings (porch and balcony gaps, thicker than 4 px) and the 3 px outline of the
    silhouette stay as they are.
    """
    arr = np.array(canvas)
    silhouette = ndi.binary_fill_holes(arr[..., 3] > 128)
    interior = ndi.binary_erosion(silhouette, iterations=3)
    weak = interior & (arr[..., 3] < 255)
    thick = ndi.binary_opening(
        interior & (arr[..., 3] < 128), structure=np.ones((3, 3)), iterations=2
    )
    _alpha_fill(arr, weak & ~ndi.binary_dilation(thick, iterations=2))
    return Image.fromarray(arr, RGBA)


def close_joint_slits(canvas: Image.Image, joints: Sequence[int]) -> Image.Image:
    """Close see-through slits at the joints between stacked pieces.

    The pieces' V edges do not match exactly, so a slit runs out to the silhouette edge,
    where ``close_seams`` (interior only) misses it. In a band above each joint (the
    piece's bottom row, up to its V apex plus a margin) a pixel that is not fully opaque
    is made opaque when its column has opaque pixels less than SLIT_GAP px above and
    below it.
    """
    arr = np.array(canvas)
    solid = arr[..., 3] > 128
    band = np.zeros(solid.shape, bool)
    rise = W // 4 + 24  # the iso floor edge's V apex height, plus a margin
    for bottom in joints:
        band[max(bottom - rise - 24, 0) : bottom + 24] = True
    closed = ndi.binary_closing(solid, structure=np.ones((SLIT_GAP, 1), bool))
    _alpha_fill(arr, closed & (arr[..., 3] < 255) & band)
    return Image.fromarray(arr, RGBA)


def place(
    name: str, piece: Piece, ground: Piece | None, seam: int, base: int
) -> tuple[int, int]:
    """Top-left corner of ``piece`` on the scratch canvas; ``seam`` is the next free
    nominal seam row and ``base`` the lowest corner's row."""
    if name.startswith("ground"):
        return XR - piece.image.width, base - piece.image.height
    if name.startswith("floor"):
        return XR - piece.image.width, seam + S - piece.image.height
    if name.startswith("roof"):
        return XR - W // 2 - piece.image.width // 2, seam + S - piece.image.height
    assert name == "prop_porch" and ground is not None
    dx = PORCH_DX if piece.porch_dx is None else piece.porch_dx
    dy = PORCH_DY if piece.porch_dy is None else piece.porch_dy
    return XR - W - dx, base + dy - piece.image.height


def assemble_level(
    pieces: dict[str, Piece], recipe: Sequence[str]
) -> tuple[Image.Image, Mask]:
    """Stack the recipe's pieces; return the 4x RGBA image and its pane mask, cropped
    to the box centered on the footprint (the lowest corner is the last row).

    The box width is a multiple of SCALE but its height is not (35 of the 44 masters
    are not a multiple of 4 high), so ``to_game`` drops the remainder rows and squashes
    the sprite by up to 3 master rows. The shipped sprites were approved that way, so
    this is kept; padding the top to a multiple of SCALE would change their pixels.
    """
    canvas = Image.new(RGBA, CANVAS, (0, 0, 0, 0))
    mask = np.zeros((CANVAS[1], CANVAS[0]), bool)
    base = CANVAS[1] - BASE_MARGIN
    seam = base  # nominal seam (V center) the next piece sits on
    ground: Piece | None = None
    joints: list[int] = []  # bottom row of each stacked floor or roof piece
    for name in recipe:
        piece = pieces[name]
        x, y = place(name, piece, ground, seam, base)
        if name.startswith("ground"):
            ground = piece
            extra = GW if name == "ground_window" else 0
            seam = base - (piece.pitch or G) - extra
        elif name.startswith("floor"):
            extra = BW if name == "floor_balcony" else 0
            seam -= (piece.pitch or H) + extra
        if name.startswith(("floor", "roof")):
            joints.append(y + piece.image.height)
        canvas.alpha_composite(piece.image, (x, y))
        opaque = np.asarray(piece.image)[..., 3] > 0
        window = mask[y : y + piece.image.height, x : x + piece.image.width]
        window[opaque] = piece.mask[opaque]
    canvas = close_joint_slits(close_seams(canvas), joints)
    left, top, right, bottom = canvas.getbbox() or (0, 0, 0, 0)
    center = XR - W / 2
    half = int(np.ceil(max(center - left, right - center) / SCALE)) * SCALE
    box = (int(center - half), top, int(center + half), bottom)
    return canvas.crop(box), mask[box[1] : box[3], box[0] : box[2]]


def to_game(master: Image.Image, style: Style) -> tuple[Image.Image, Mask]:
    """The 4x master to the game sprite (LANCZOS, cleaned, panes re-snapped) and its mask.

    The size is ``width // SCALE`` by ``height // SCALE``: see ``assemble_level`` for the
    rounding of the height.
    """
    size = (master.width // SCALE, master.height // SCALE)
    small = clean(master.resize(size, Image.Resampling.LANCZOS))
    small, _ = snap_panes(small, style, 1)
    arr = np.asarray(small)
    mask = (arr[..., :3] == np.array(style.pane)).all(axis=2) & (arr[..., 3] > 250)
    return small, mask


def check_no_key(image: Image.Image, key: str) -> None:
    """Fail when any visible pixel still has the chroma key color."""
    a = np.asarray(image).astype(int)
    visible = a[..., 3] > 0
    if key == "green":
        bad = visible & (a[..., 1] > 200) & (a[..., 0] < 80) & (a[..., 2] < 80)
    else:
        bad = visible & (a[..., 0] > 200) & (a[..., 2] > 200) & (a[..., 1] < 80)
    if bad.any():
        raise ValueError(f"{int(bad.sum())} key-colored pixels left")


def build_age(age: str) -> dict[int, Sprites]:
    """Assemble the 11 levels of one age from its pieces."""
    style = STYLES[age]
    folder = ART / "pieces" / age
    names = sorted({n for recipe in RECIPE.values() for n in recipe})
    pieces = {name: load_piece(folder, name, style) for name in names}
    levels: dict[int, Sprites] = {}
    for level, recipe in RECIPE.items():
        master, master_mask = assemble_level(pieces, recipe)
        game, game_mask = to_game(master, style)
        check_no_key(master, style.key)
        check_no_key(game, style.key)
        levels[level] = Sprites(master, master_mask, game, game_mask)
    heights = [levels[level].game.height for level in RECIPE]
    if any(b <= a for a, b in zip(heights, heights[1:])):
        raise ValueError(f"{age}: heights must rise strictly, got {heights}")
    return levels


def mask_image(mask: Mask) -> Image.Image:
    """A boolean mask as an 8-bit grayscale image (white = pane)."""
    return Image.fromarray((mask * 255).astype(np.uint8), "L")


def write_age(age: str, levels: dict[int, Sprites], out: Path) -> None:
    """Write one age under ``out`` (masters/ at 4x, game/ at game size)."""
    masters = out / "masters" / age
    game = out / "game" / age
    (game / "masks").mkdir(parents=True, exist_ok=True)
    masters.mkdir(parents=True, exist_ok=True)
    for level, sprites in levels.items():
        sprites.master.save(masters / f"{level:02d}.png")
        mask_image(sprites.master_mask).save(masters / f"{level:02d}_mask.png")
        sprites.game.save(game / f"{level:02d}.png")
        mask_image(sprites.game_mask).save(game / "masks" / f"{level:02d}_mask.png")


def same_pixels(made: Image.Image, path: Path) -> bool:
    """True when the file at ``path`` has the same size and pixels as ``made``."""
    if not path.exists():
        return False
    with Image.open(path) as committed:
        other = committed.convert(made.mode)
        return other.size == made.size and np.array_equal(
            np.asarray(other), np.asarray(made)
        )


def check_age(age: str, levels: dict[int, Sprites]) -> list[str]:
    """The committed files of one age that differ from the rebuild."""
    wrong: list[str] = []
    for level, sprites in levels.items():
        name = f"{level:02d}"
        pairs = [
            (sprites.master, ART / "masters" / age / f"{name}.png"),
            (
                mask_image(sprites.master_mask),
                ART / "masters" / age / f"{name}_mask.png",
            ),
            (sprites.game, SPRITES / age / f"{name}.png"),
            (
                mask_image(sprites.game_mask),
                SPRITES / age / "masks" / f"{name}_mask.png",
            ),
        ]
        wrong += [
            str(path.relative_to(ROOT))
            for img, path in pairs
            if not same_pixels(img, path)
        ]
    return wrong


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Read and validate the command line (before any work or write is done)."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--check", action="store_true", help="compare with the committed files"
    )
    parser.add_argument("--out", type=Path, help="write the result into this folder")
    parser.add_argument(
        "--age", action="append", choices=list(STYLES), help="only this age"
    )
    args = parser.parse_args(argv)
    if args.check == (args.out is not None):
        parser.error("give exactly one of --check and --out DIR")
    if args.out is not None:
        out = args.out.resolve()
        for protected in (ROOT / "assets", ROOT / "art"):
            if out == protected or protected in out.parents:
                parser.error(f"--out must not be inside {protected.relative_to(ROOT)}/")
        if out.exists() and not out.is_dir():
            parser.error(f"--out {args.out} is a file")
        args.out = out
    for age in args.age or STYLES:
        if not (ART / "pieces" / age).is_dir():
            parser.error(f"missing {ART / 'pieces' / age}")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    """Rebuild (and check or write) the requested ages."""
    args = parse_args(argv)
    wrong: list[str] = []
    for age in args.age or STYLES:
        levels = build_age(age)
        print(f"{age}: heights {[levels[n].game.height for n in RECIPE]}")
        if args.check:
            wrong += check_age(age, levels)
        else:
            write_age(age, levels, args.out)
    if wrong:
        print(
            f"{len(wrong)} committed files differ from the rebuild (Pillow {Image.__version__}):"
        )
        print("\n".join(f"  {path}" for path in wrong))
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
