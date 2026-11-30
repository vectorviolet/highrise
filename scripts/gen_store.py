"""Render the itch.io page's description and checklist from docs/store/store.yaml.

    uv run python scripts/gen_store.py gen      # rewrite the generated files
    uv run python scripts/gen_store.py check    # exit 1 if one is out of date
    uv run python scripts/gen_store.py drift    # compare the public page with the YAML

itch.io has no API for editing a game page, so the owner pastes the output by hand.
The tool is pygamine's (`pygamine.devtools.store`, ADR 0009); this file only holds the
config. It exists because CHECKLIST.md prints the command that regenerates it, and the
module's own command line always prints the default script name.
"""

from pathlib import Path

from pygamine.devtools.store import StoreConfig, main

ROOT = Path(__file__).resolve().parent.parent

CONFIG = StoreConfig(root=ROOT, generator="scripts/gen_store.py gen")

if __name__ == "__main__":
    raise SystemExit(main(config=CONFIG))
