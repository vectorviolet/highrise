"""docs/store/store.yaml is valid, the generated description and checklist are exactly what
scripts/gen_store.py renders from it, and the generator catches what disagrees with the repo."""

from __future__ import annotations

import copy
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


gen = _load("gen_store")


@pytest.fixture
def store():
    return gen.load_store()


def test_store_yaml_is_valid(store):
    assert gen.validate(store) == []


def test_generated_files_are_up_to_date():
    assert gen.main(["--check"]) == 0, "run scripts/gen_store.py"


def test_check_mode_fails_on_a_stale_file_and_never_writes(
    tmp_path, monkeypatch, capsys
):
    stale = tmp_path / "description.html"
    stale.write_text("old\n", encoding="utf-8")
    monkeypatch.setattr(gen, "DESCRIPTION", stale)
    monkeypatch.setattr(gen, "CHECKLIST", tmp_path / "CHECKLIST.md")
    assert gen.main(["--check"]) == 1
    assert "out of date" in capsys.readouterr().err
    assert stale.read_text(encoding="utf-8") == "old\n"


def test_write_mode_rewrites_a_stale_file(tmp_path, monkeypatch):
    target = tmp_path / "description.html"
    target.write_text("old\n", encoding="utf-8")
    monkeypatch.setattr(gen, "DESCRIPTION", target)
    monkeypatch.setattr(gen, "CHECKLIST", tmp_path / "CHECKLIST.md")
    assert gen.main([]) == 0
    assert target.read_text(encoding="utf-8") == gen.render_description(
        gen.load_store()
    )
    assert gen.main(["--check"]) == 0


def test_description_uses_only_the_allowed_html(store):
    text = gen.render_description(store)
    tags = set(re.findall(r"</?([a-z0-9]+)", text))
    assert tags <= {"h2", "p", "ul", "li", "a", "strong", "code", "img"}
    assert text.count("<img") == 1
    assert "style=" not in text


def test_inline_markup_and_placeholders(store):
    html = gen.inline_html(
        "**Bold** `a<b` [link](https://x.test/?a=1&b=2) {{author.name}}", store
    )
    assert html == (
        "<strong>Bold</strong> <code>a&lt;b</code> "
        '<a href="https://x.test/?a=1&amp;b=2">link</a> ' + store["author"]["name"]
    )


def test_release_status_follows_the_project_version(store):
    assert f"(as of {gen.project_version()})" in gen.render_checklist(store)


def _problems(store, mutate):
    store = copy.deepcopy(store)
    mutate(store)
    return gen.validate(store)


def _set_placeholder(s):
    s["description"][0]["blocks"][0]["p"] = "{{nope.value}}"


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda s: s.pop("tagline"), "missing key 'tagline'"),
        (lambda s: s["tags"].extend(["a", "b", "c"]), "itch.io allows"),
        (lambda s: s["tags"].append("strategy"), "repeat the genre"),
        (lambda s: s["tags"].__setitem__(0, 2048), "quoted string"),
        (
            lambda s: s["media"].__setitem__("cover", "docs/store/missing.png"),
            "does not exist",
        ),
        (lambda s: s["languages"].pop("tr"), "config/lang"),
        (lambda s: s["platforms"].remove("Web"), "differ from the release workflow"),
        (lambda s: s["uploads"].pop(), "differ from release.yml"),
        (
            lambda s: s["github_release_files"][0].__setitem__("file", "gone.exe"),
            "not in release.yml",
        ),
        (lambda s: s["theme"].__setitem__("bg", "blue"), "not a #RRGGBB"),
        (lambda s: s.__setitem__("slug", "other"), "release.yml"),
        (_set_placeholder, "nope.value"),
    ],
)
def test_validate_reports_mismatches(store, mutate, expected):
    assert any(expected in p for p in _problems(store, mutate))


def test_a_newer_tag_than_the_version_is_an_error(store, monkeypatch):
    monkeypatch.setattr(gen, "latest_tag", lambda root=gen.ROOT: "v99.0.0")
    assert any("newer than pyproject" in p for p in gen.validate(store))


def test_a_prerelease_version_is_a_problem_not_a_traceback(store, monkeypatch):
    monkeypatch.setattr(gen, "project_version", lambda root=gen.ROOT: "1.2.0.dev0")
    problems = gen.validate(store)
    assert any("1.2.0.dev0" in p and "X.Y.Z" in p for p in problems)


def test_table_cells_escape_pipes(store):
    store = copy.deepcopy(store)
    store["uploads"][3]["kind"] = "a | b"
    store["theme"]["font"] = "Mono | Bold"
    text = gen.render_checklist(store)
    assert r"a \| b" in text
    assert r"Mono \| Bold" in text


def test_languages_are_not_checked_without_a_lang_folder(store, tmp_path):
    assert gen._check_languages(store, tmp_path) == []
    (tmp_path / "config" / "lang").mkdir(parents=True)
    assert any("languages:" in p for p in gen._check_languages(store, tmp_path))


def test_a_game_without_a_banner_is_valid_and_the_checklist_says_none(store):
    store = copy.deepcopy(store)
    store["media"]["banner"] = None
    store["media"]["banner_preview"] = None
    assert gen.validate(store) == []
    text = gen.render_checklist(store)
    assert "| Banner | none |" in text
    assert "| Images | Banner | none |" in text


def test_no_github_release_files_is_valid_and_leaves_out_the_note(store):
    store = copy.deepcopy(store)
    store["github_release_files"] = []
    assert gen.validate(store) == []
    assert "Only on the [GitHub release]" not in gen.render_checklist(store)
