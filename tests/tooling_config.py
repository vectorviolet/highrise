"""The configs of pygamine's store and devlog tools for this game's tests. The store
config is the one in scripts/gen_store.py, so the generator name the tests check is the
one the script writes into CHECKLIST.md."""

import importlib.util
from pathlib import Path

from pygamine.devtools.devlog_index import DevlogIndexConfig
from pygamine.devtools.store import StoreConfig

ROOT = Path(__file__).resolve().parent.parent


def _load_store_config() -> StoreConfig:
    spec = importlib.util.spec_from_file_location(
        "gen_store", ROOT / "scripts" / "gen_store.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    config = module.CONFIG
    assert isinstance(config, StoreConfig)
    return config


STORE_CONFIG = _load_store_config()
# The marker in both devlog READMEs names this command (pygamine's module has no script).
DEVLOG_CONFIG = DevlogIndexConfig(
    root=ROOT, generator="python -m pygamine.devtools.devlog_index gen"
)
