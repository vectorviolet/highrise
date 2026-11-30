"""docs/store/store.yaml is valid, the generated description and checklist are current,
and the generator catches what disagrees with the repo. The checks are pygamine's
(`StoreChecks`); this game adds none."""

from pygamine.devtools.store_testing import StoreChecks
from tooling_config import STORE_CONFIG


class TestStore(StoreChecks):
    config = STORE_CONFIG
