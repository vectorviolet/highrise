"""Capture the day and night prototype (issue #88) for the devlog: both looks at dawn, day, dusk
and night over the same seeded board. Run from the repo root:

    uv run --group dev python scripts/capture_day_night.py [--out docs/devlog/img/88-day-night]

Headless, reuses capture_readme.py's Studio (a throwaway database, a fake clock, a pinned mouse).
With --perf it times the look B night frame at 1920x1080 instead of writing pictures.
"""

import argparse
import os
import random
import statistics
import tempfile
import time
from pathlib import Path

os.environ["HIGHRISE_DAYNIGHT"] = (
    "b"  # before the Game is built; the looks switch below
)

import capture_readme as cr  # noqa: E402  (this script sits next to it, so it is importable)

STRIP_SECONDS = (0.0, 1.5, 3.0)  # real seconds between the frames of the twinkle strip
PHASES = {
    "dawn": 0.27,
    "morning": 0.36,  # the sun partway up
    "day": 0.5,
    "dusk": 0.74,
    "night": 0.0,  # the moon at the top
    "late-night": 0.9,  # the moon partway down
}
LOOKS = {"a": "tint", "b": "tint-glow"}


def stage(studio: "cr.Studio") -> None:
    cr.mid_game(studio)
    studio.mouse(cr.IDLE_MOUSE)
    studio.step(30)  # the payout texts float away
    studio.game.floating_texts.clear()


def capture(out: Path) -> None:
    studio = cr.Studio()
    try:
        stage(studio)
        day_night = studio.game.day_night
        assert day_night is not None
        day_night.paused = True
        for phase, time_of_day in PHASES.items():
            for look, name in LOOKS.items():
                day_night.look, day_night.time = look, time_of_day
                image = cr.resized(studio.shot(), cr.DEVLOG_WIDTH)
                path = out / f"{phase}-{name}.jpg"
                path.parent.mkdir(parents=True, exist_ok=True)
                image.save(path, quality=90, optimize=True)
                print(f"Captured {path}")
        twinkle_strip(studio, out)
    finally:
        studio.close()


def twinkle_strip(studio: "cr.Studio", out: Path) -> None:
    """The night sky at three moments (look A, the moon's corner and all), stacked."""
    day_night = studio.game.day_night
    assert day_night is not None
    day_night.look, day_night.time = "a", 0.0
    rows = []
    for seconds in STRIP_SECONDS:
        studio.now_ms += round(seconds * 1000)
        frame = studio.shot()
        rows.append(frame.crop((0, 0, frame.width, frame.height * 4 // 14)))
    strip = cr.Image.new("RGB", (rows[0].width, sum(r.height for r in rows)))
    top = 0
    for row in rows:
        strip.paste(row, (0, top))
        top += row.height
    path = out / "twinkle-strip.jpg"
    cr.resized(strip, cr.DEVLOG_WIDTH).save(path, quality=90, optimize=True)
    print(f"Captured {path}")


def perf() -> None:
    studio = cr.Studio()
    try:
        stage(studio)
        day_night = studio.game.day_night
        assert day_night is not None
        day_night.paused = True
        game = studio.game
        print(f"canvas {game.window.get_size()}, {len(game.buildings)} buildings")
        names = ("day_night", "sun", "moon", "stars")
        for label, look, time_of_day, active in (
            ("off", None, 0.0, ()),
            ("A night (with stars)", "a", 0.0, names),
            ("B night, no stars", "b", 0.0, names[:3]),
            ("B night with stars", "b", 0.0, names),
            ("B day", "b", 0.5, names),
        ):
            for name in names:
                game.panel_manager["game"][name].active = name in active
            if look is not None:
                day_night.look, day_night.time = look, time_of_day
            samples = []
            for _ in range(80):
                start = time.perf_counter()
                game.draw()
                samples.append((time.perf_counter() - start) * 1000)
            samples = samples[10:]
            print(
                f"{label}: draw median {statistics.median(samples):.2f} ms, "
                f"max {max(samples):.2f} ms"
            )
    finally:
        studio.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=cr.ROOT / "docs/devlog/img/88-day-night"
    )
    parser.add_argument("--perf", action="store_true")
    parser.add_argument(
        "--size", default="1920x1080", help="canvas size to capture at, WxH"
    )
    args = parser.parse_args()
    width, height = (int(part) for part in args.size.split("x"))
    cr.RESOLUTION = (width, height)
    from pygamine import Database, SaveStore

    with tempfile.TemporaryDirectory() as temp:
        Database.__init__.__defaults__ = (str(Path(temp) / "databases"),)
        SaveStore.__init__.__defaults__ = (str(Path(temp) / "saves"),)
        random.seed(cr.SEED)
        perf() if args.perf else capture(args.out)


if __name__ == "__main__":
    main()
