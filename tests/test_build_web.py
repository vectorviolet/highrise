"""scripts/build_web.py (#97): this game's web build config and what its stage holds.
The build itself (staging rules, PyYAML, the loading page, pygbag, itch.io's limits) is
pygamine's and tested there; pygbag is never run here (it needs internet)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "build_web.py"


@pytest.fixture(scope="module")
def build_web():
    spec = importlib.util.spec_from_file_location("build_web", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def staged(build_web, tmp_path_factory):
    """Staged once for the module; the tests only read it."""
    from pygamine.devtools.web_build import stage

    return stage(
        build_web.CONFIG, ROOT, tmp_path_factory.mktemp("web") / build_web.CONFIG.name
    )


def _files(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def _luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [
        c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    ]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_config_names_the_game(build_web):
    config = build_web.CONFIG
    assert config.name == "highrise"
    assert config.display_name == "Highrise"
    assert (ROOT / config.icon).is_file()
    assert (ROOT / config.logo.source).is_file()
    for folder in config.copied_dirs:
        assert (ROOT / folder).is_dir()


def test_loader_color_pairs_have_7_to_1_contrast(build_web):
    look = build_web.CONFIG.look
    for text, background in (
        (look.text, look.page),  # loading status on the page
        (look.prompt, look.plate),  # CLICK TO PLAY on its plate
        (look.bar, look.plate),  # progress bar on its track
        (look.bar, look.page),
    ):
        assert _contrast(text, background) >= 7, (text, background)


def test_stage_has_the_entry_point_as_main_py(staged):
    assert (staged / "main.py").read_bytes() == (ROOT / "web" / "main.py").read_bytes()


def test_stage_has_pyproject_next_to_main_py_for_the_version_label(staged):
    assert (staged / "pyproject.toml").read_bytes() == (
        ROOT / "pyproject.toml"
    ).read_bytes()


def test_stage_has_the_game_engine_config_and_assets(staged):
    assert (staged / "src" / "app" / "game.py").is_file()
    assert (staged / "src" / "pygamine" / "pygamine" / "__init__.py").is_file()
    assert (staged / "config" / "settings.yaml").is_file()
    assert (staged / "assets" / "sounds" / "bg.ogg").is_file()
    assert (staged / "assets" / "SOURCES.yaml").is_file()
    # Logos the web menu still draws (config/assets.yaml, source: branding).
    branding = staged / "src" / "pygamine" / "pygamine" / "branding"
    assert (branding / "vectorviolet" / "lockup-light-solid.png").is_file()


def test_stage_has_every_module_and_package_of_src(staged):
    for item in (ROOT / "src").iterdir():
        if item.name in ("pygamine", "__pycache__") or item.suffix == ".pyc":
            continue
        assert (staged / "src" / item.name).exists(), f"src/{item.name} not staged"


def test_stage_leaves_out_everything_the_browser_never_uses(staged):
    files = _files(staged)
    assert {f.split("/")[0] for f in files} == {
        "main.py",
        "pyproject.toml",
        "src",
        "config",
        "assets",
    }  # no tests, saves, .git
    assert not any("/tests/" in f for f in files)
    assert not any("__pycache__" in f or f.endswith(".pyc") for f in files)
    assert "assets/maps/tiled_project.tiled-project" not in files
    assert not any("branding/vectorviolet/splash" in f for f in files)
    assert not any(f.endswith(".mp3") for f in files)
    # Only the engine's package is staged, not its repo (docs, tests, lock file).
    assert {f.split("/")[2] for f in files if f.startswith("src/pygamine/")} == {
        "pygamine"
    }
