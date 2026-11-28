"""scripts/check_store_drift.py reads the facts of the public itch.io page (a saved copy in
tests/fixtures) and reports per field where docs/store/store.yaml differs."""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "itch_highrise.html"
SCRIPTS = str(ROOT / "scripts")


@pytest.fixture(scope="module")
def drift():
    # check_store_drift imports gen_store by name, so the scripts folder must be importable.
    sys.path.insert(0, SCRIPTS)
    try:
        spec = importlib.util.spec_from_file_location(
            "check_store_drift", ROOT / "scripts" / "check_store_drift.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(SCRIPTS)
    return module


@pytest.fixture
def store(drift):
    return drift.gen_store.load_store()


@pytest.fixture
def page(drift):
    return drift.parse_page(FIXTURE.read_text(encoding="utf-8"))


def test_parses_the_saved_page(page):
    assert page["title"] == "Highrise"
    assert (
        page["tagline"]
        == "An isometric city-builder where same-level buildings merge 2048-style."
    )
    assert page["status"] == ["Released"]
    assert page["platforms"] == ["HTML5", "Windows", "macOS", "Linux"]
    assert page["genre"] == ["Strategy", "Puzzle"]
    assert page["tags"] == [
        "2048", "2D", "Casual", "City Builder", "Idle", "Isometric", "Open Source", "Relaxing", "Singleplayer",
    ]  # fmt: skip
    assert page["ai_kinds"] == ["AI Assisted", "Code", "Graphics", "Text"]
    assert page["ai_statement"].startswith(
        "Built with Claude Code as a coding assistant"
    )
    assert page["description"].startswith(
        "Place. Merge. Rise. Highrise is an isometric city-builder"
    )
    assert page["description"].endswith("playtesting and review by me.")
    assert page["links"] == [
        "https://github.com/pygame-community/pygame-ce",
        "https://github.com/vectorviolet/highrise",
        "https://github.com/vectorviolet/highrise/blob/main/CREDITS.md",
        "https://umutcanekinci.itch.io",
        "https://www.kenney.nl/",
        "https://youtu.be/vAv9KtrU_5c",
    ]


def test_saved_page_differs_only_where_the_facts_changed(drift, store, page):
    lines = drift.compare(drift.expected(store), page)
    assert [line.split("**")[1] for line in lines] == [
        "description",
        "description links",
    ]
    assert "Installing" in lines[0]


def test_equal_facts_have_no_differences(drift, store):
    want = drift.expected(store)
    assert drift.compare(want, copy.deepcopy(want)) == []


def test_each_changed_field_is_reported(drift, store, page):
    page["tagline"] = "Something else."
    page["tags"] = ["2D"]
    fields = [
        line.split("**")[1] for line in drift.compare(drift.expected(store), page)
    ]
    assert "tagline" in fields
    assert "tags" in fields


def test_page_built_from_the_yaml_matches(drift, store, tmp_path):
    ai = store["ai_disclosure"]

    def links(items):
        return "".join(f"<a>{item}</a>" for item in items)

    rows = {
        "Status": links([store["release_status"]]),
        "Platforms": links(drift.PLATFORM_LABELS.get(p, p) for p in store["platforms"]),
        "Genre": links(store["genre"]),
        "Tags": links(store["tags"]),
        "AI Disclosure": (
            links(
                ["AI Assisted", *(drift.AI_KIND_LABELS.get(k, k) for k in ai["kinds"])]
            )
            + f'<div class="ai_disclosure_statement">{ai["statement"]}</div>'
        ),
    }
    table = "".join(
        f"<tr><td>{name}</td><td>{value}</td></tr>" for name, value in rows.items()
    )
    saved = tmp_path / "page.html"
    saved.write_text(
        f'<meta name="description" content="{store["tagline"]}">'
        f'<h1 itemprop="name">{store["title"]}</h1><table>{table}</table>'
        f'<div class="formatted_description user_formatted">{drift.gen_store.render_description(store)}</div>',
        encoding="utf-8",
    )
    report = tmp_path / "report.md"
    assert drift.main(["--html", str(saved), "--report", str(report)]) == 0
    assert "matches" in report.read_text(encoding="utf-8")


def test_exit_codes(drift, tmp_path, capsys):
    report = tmp_path / "report.md"
    assert drift.main(["--html", str(FIXTURE), "--report", str(report)]) == 1
    assert "**description**" in report.read_text(encoding="utf-8")
    assert drift.main(["--html", str(tmp_path / "missing.html")]) == 2
    broken = tmp_path / "broken.html"
    broken.write_text("<html><body>nothing here</body></html>", encoding="utf-8")
    assert drift.main(["--html", str(broken)]) == 2
    assert "layout" in capsys.readouterr().err


# What a layout change looks like: each row label (or the statement's class) renamed.
RENAMES = {
    "<td>Status</td>": "<td>State</td>",
    "<td>Platforms</td>": "<td>Systems</td>",
    "<td>Genre</td>": "<td>Kind</td>",
    "<td>Tags</td>": "<td>Labels</td>",
    "<td>AI Disclosure</td>": "<td>AI</td>",
    'class="ai_disclosure_statement"': 'class="renamed"',
}


@pytest.mark.parametrize("old", RENAMES)
def test_a_missing_info_row_is_a_parse_error_not_drift(drift, old):
    text = FIXTURE.read_text(encoding="utf-8")
    assert old in text
    with pytest.raises(drift.PageError, match="layout change"):
        drift.parse_page(text.replace(old, RENAMES[old], 1))


def test_ai_rows_are_optional_when_the_game_uses_no_ai(drift):
    text = FIXTURE.read_text(encoding="utf-8").replace(
        "<td>AI Disclosure</td>", "<td>AI</td>"
    )
    assert drift.parse_page(text, uses_ai=False)["ai_kinds"] == []


def test_a_stray_end_tag_does_not_drop_the_rest(drift):
    text = FIXTURE.read_text(encoding="utf-8")
    stray = text.replace("<h2>How to play</h2>", "</span></p><h2>How to play</h2>", 1)
    assert stray != text
    assert drift.parse_page(stray) == drift.parse_page(text)


def test_any_unexpected_error_exits_2(drift, monkeypatch, capsys):
    def boom(url):
        raise UnicodeDecodeError("utf-8", b"x", 0, 1, "bad")

    monkeypatch.setattr(drift, "fetch", boom)
    assert drift.main([]) == 2
    assert "could not" in capsys.readouterr().err
    monkeypatch.setattr(drift, "run", lambda args: 1 / 0)
    assert drift.main(["--html", str(FIXTURE)]) == 2
