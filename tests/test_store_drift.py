"""pygamine's store drift tool reads the facts of the public itch.io page (a saved copy
in tests/fixtures) and reports per field where docs/store/store.yaml differs. The checks
are pygamine's (`StoreDriftChecks`); this file adds what the saved page says. It does not
compare the saved page with store.yaml: the live page changes when the owner pastes, and
store.yaml edits must not be blocked by an old copy."""

import re
import subprocess

import pytest
from pygamine.devtools import store_drift
from pygamine.devtools.store_testing import StoreDriftChecks
from tooling_config import ROOT, STORE_CONFIG


class TestStoreDrift(StoreDriftChecks):
    config = STORE_CONFIG
    fixture = ROOT / "tests" / "fixtures" / "itch_highrise.html"

    @pytest.fixture
    def page(self, data):
        text = self.fixture.read_text(encoding="utf-8")
        return store_drift.parse_page(text, data["ai_disclosure"]["uses_ai"])

    @staticmethod
    def test_parses_the_saved_page(page):
        assert page["title"] == "Highrise"
        assert (
            page["tagline"]
            == "An isometric city-builder where same-level buildings merge 2048-style."
        )
        assert page["status"] == ["Released"]
        assert page["platforms"] == ["HTML5", "Windows", "macOS", "Linux"]
        assert page["genre"] == ["Strategy", "Puzzle"]
        assert page["ai_kinds"] == ["AI Assisted", "Code", "Graphics", "Text"]
        assert page["ai_statement"].startswith(
            "Built with Claude Code as a coding assistant"
        )
        assert page["description"].startswith(
            "Place. Merge. Rise. Highrise is an isometric city-builder"
        )
        assert "https://github.com/vectorviolet/highrise" in page["links"]


def test_the_drift_workflow_is_pinned_to_the_submodule_commit():
    """A pygamine bump must move the workflow's ref and `pygamine-ref` with the submodule."""
    listing = subprocess.run(
        ["git", "ls-files", "--stage", "src/pygamine"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if listing.returncode != 0 or not listing.stdout:
        pytest.skip("not a git checkout with the pygamine submodule")
    gitlink = listing.stdout.split()[1]
    text = (ROOT / ".github" / "workflows" / "store-drift.yml").read_text(
        encoding="utf-8"
    )
    uses = re.search(r"store-drift\.yml@(\S+)", text)
    ref = re.search(r"^\s*pygamine-ref:\s*(\S+)", text, re.MULTILINE)
    assert uses and ref
    assert uses.group(1) == ref.group(1) == gitlink
