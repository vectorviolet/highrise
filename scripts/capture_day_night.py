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

import capture_readme as cr  # noqa: E402  (this script sits next to it, so it is importable)
from gameplay import day_night as day_night_module  # noqa: E402
from pygamine import SpriteRenderer2D  # noqa: E402


def studio_with_prototype() -> "cr.Studio":
    """A Studio whose Game has the prototype on (it reads the environment when it is built;
    capture_readme cleared the shell's value on import). The looks switch below."""
    os.environ[day_night_module.ENV_LOOK] = "b"
    return cr.Studio()


STRIP_SECONDS = (0.0, 1.5, 3.0)  # real seconds from the start of the twinkle strip
PHASES = {
    "dawn": 0.27,
    "morning": 0.36,  # the sun partway up
    "day": 0.5,
    "golden": 0.70,  # golden hour: the sun low and warm
    "dusk": 0.74,  # sunset: the sun at the horizon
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
    studio = studio_with_prototype()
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
        closeup(studio, out)
    finally:
        studio.close()


def twinkle_strip(studio: "cr.Studio", out: Path) -> None:
    """The night sky at three moments (look A, the moon's corner and all), stacked."""
    day_night = studio.game.day_night
    assert day_night is not None
    day_night.look, day_night.time = "a", 0.0
    rows = []
    start = studio.now_ms
    for seconds in STRIP_SECONDS:
        studio.now_ms = start + round(seconds * 1000)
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


PERF_ROUNDS = (
    3  # every case is measured this many times, interleaved; the best is shown
)
PERF_COOLDOWN = (
    2.0  # seconds of rest before each case (a laptop slows down under a long load)
)


def closeup(studio: "cr.Studio", out: Path) -> None:
    """Two lit buildings at night in look B, at full resolution, enlarged."""
    game = studio.game
    day_night = game.day_night
    assert day_night is not None
    day_night.look, day_night.time = "b", 0.0
    target = next(
        b for b in game.session.buildings if not b.is_booster and b.level == 5
    )
    frame = studio.shot()
    cx, cy = target.rect.center
    box = (cx - 230, cy - 130, cx + 230, cy + 170)
    crop = frame.crop(box).resize((920, 600), cr.Image.Resampling.NEAREST)
    path = out / "closeup-night-glow.jpg"
    crop.save(path, quality=92, optimize=True)
    print(f"Captured {path}")


def _perf_cases(names: tuple[str, ...]) -> tuple:
    """(label, look, time of day, the day/night objects shown) for each measured case."""
    no_stars = tuple(n for n in names if n != "stars")
    return (
        ("off", None, 0.0, ()),
        ("A night, with stars", "a", 0.0, names),
        ("B night, no stars", "b", 0.0, no_stars),
        ("B night, with stars", "b", 0.0, names),
        ("B day", "b", 0.5, names),
        ("A sunset, sky gradient", "a", 0.75, names),
        ("A golden hour, sky gradient", "a", 0.70, names),
    )


def _show_perf_case(game, look: str | None, time_of_day: float) -> None:
    """Puts the look and the time of day on screen."""
    if look is None:  # the clouds back to their own opacity, as if it were off
        for cloud in game.panel_manager["game"]["clouds"]:
            image = cloud.require_component(SpriteRenderer2D).require_image()
            image.set_alpha(255)
    else:
        game.day_night.look, game.day_night.time = look, time_of_day


def _draw_median(game) -> float:
    """The median time (ms) of 50 draws, after 10 warm-up ones."""
    time.sleep(PERF_COOLDOWN)
    samples = []
    for _ in range(60):
        start = time.perf_counter()
        game.draw()
        samples.append((time.perf_counter() - start) * 1000)
    return statistics.median(samples[10:])


def _print_draw_medians(game) -> None:
    """Prints each case's best median draw time over the rounds."""
    panel = game.panel_manager["game"]
    names = (
        "sky",
        "stars",
        "sun",
        "cloud_fade",
        "day_night",
        "lit_windows",
        "moon",
    )
    best: dict[str, float] = {}
    for _ in range(PERF_ROUNDS):
        for label, look, time_of_day, active in _perf_cases(names):
            for name in names:
                panel[name].active = name in active
            _show_perf_case(game, look, time_of_day)
            median = _draw_median(game)
            best[label] = min(best.get(label, median), median)
    for label, median in best.items():
        print(f"{label}: draw median {median:.2f} ms")


def perf() -> None:
    """Median frame time of the whole `Game.draw()` per case. A laptop slows down under a
    long load, so the cases are interleaved over several rounds and the best median is kept."""
    studio = studio_with_prototype()
    try:
        stage(studio)
        game = studio.game
        day_night = game.day_night
        assert day_night is not None
        day_night.paused = True
        print(
            f"canvas {game.window.get_size()}, {len(game.session.buildings)} buildings"
        )
        _print_draw_medians(game)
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
