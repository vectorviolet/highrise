"""The index tables in docs/devlog/README.md and docs/decisions/README.md are exactly
what pygamine's devlog index generator builds from the entry files. The checks are
pygamine's (`DevlogIndexChecks`); this game adds none."""

from pygamine.devtools.devlog_index_testing import DevlogIndexChecks
from tooling_config import DEVLOG_CONFIG


class TestDevlogIndex(DevlogIndexChecks):
    config = DEVLOG_CONFIG
