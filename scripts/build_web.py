"""Build the browser version of the game with pygbag (issue #97, ADR 0004).

    uv run python scripts/build_web.py                 # stage, build, write build/web/
    uv run python scripts/build_web.py --stage-only    # offline after uv sync; skips pygbag
    uv run python scripts/build_web.py --check-limits  # check build/web against itch.io

The build itself (staging, PyYAML, the loading page, pygbag, the itch.io limits) is
pygamine's `pygamine.devtools.web_build`; this file only says what is Highrise's.
"""

from pathlib import Path

from pygamine.devtools.web_build import LogoImage, WebBuildConfig, main

ROOT = Path(__file__).resolve().parent.parent

CONFIG = WebBuildConfig(
    name="highrise",
    display_name="Highrise",
    logo=LogoImage(Path("docs/design/cover.png"), alt="Highrise"),
    copied_dirs=("config", "assets"),
    icon=Path("assets/images/icon/icon_64.png"),
)

if __name__ == "__main__":
    raise SystemExit(main(CONFIG, ROOT))
