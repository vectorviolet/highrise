"""Render the itch.io page's description and checklist from docs/store/store.yaml.

    uv run python scripts/gen_store.py          # rewrite the generated files
    uv run python scripts/gen_store.py --check  # exit 1 if one is out of date

itch.io has no API for editing a game page, so the owner pastes the output by hand:

- docs/store/description.html: the description, in the HTML subset itch.io phones read
  well (headings, paragraphs, lists, links, strong, code, one image).
- docs/store/CHECKLIST.md: every edit-page field and the value to set.

The script also cross-checks the facts the repo already knows and fails with a message
per mismatch: the version (pyproject.toml, and the latest git tag when tags are
present), the release workflow's butler channels and itch.io game, config/lang/, and
that every listed file exists. The generator is game-agnostic: the game's values live
only in store.yaml (and in these repo conventions: pyproject.toml, release.yml,
config/lang/). tests/test_store.py runs the check in CI.
"""

from __future__ import annotations

import html
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "docs" / "store"
STORE_YAML = STORE / "store.yaml"
DESCRIPTION = STORE / "description.html"
CHECKLIST = STORE / "CHECKLIST.md"
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
LANG_DIR = ROOT / "config" / "lang"

MAX_TAGS = 10
# The platform each butler channel makes (itch.io's channel naming conventions).
CHANNEL_PLATFORMS = {
    "windows": "Windows",
    "linux": "Linux",
    "osx": "macOS",
    "html5": "Web",
}
REQUIRED_KEYS = (
    "title",
    "slug",
    "itch_user",
    "url",
    "repo",
    "author",
    "tagline",
    "classification",
    "kind",
    "release_status",
    "platforms",
    "genre",
    "tags",
    "languages",
    "inputs",
    "pricing",
    "uploads",
    "github_release_files",
    "browser_embed",
    "ai_disclosure",
    "app_store_links",
    "custom_noun",
    "trailer",
    "install_instructions",
    "community",
    "visibility",
    "media",
    "theme",
    "description",
)
VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
PLACEHOLDER = re.compile(r"\{\{([\w.]+)\}\}")
INLINE = re.compile(r"\*\*(.+?)\*\*|`(.+?)`|\[(.+?)\]\((.+?)\)")


class StoreError(ValueError):
    """store.yaml is invalid or disagrees with the repo."""


def load_store(path: Path = STORE_YAML) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise StoreError(f"{path.name}: expected a mapping at the top level")
    return data


def project_version(root: Path = ROOT) -> str:
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return str(pyproject["project"]["version"])


def latest_tag(root: Path = ROOT) -> str | None:
    """The newest `vX.Y.Z` tag, or None when git or its tags are unavailable (a CI checkout)."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "tag", "--list", "v[0-9]*"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    tags = [t for t in out.split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
    if not tags:
        return None
    return max(tags, key=version_key)


def version_key(version: str) -> tuple[int, ...]:
    """(major, minor, patch) of `X.Y.Z` or `vX.Y.Z`."""
    match = VERSION.fullmatch(version)
    if match is None:
        raise StoreError(f"version '{version}' is not X.Y.Z")
    return tuple(int(part) for part in match.groups())


def release_channels(
    workflow: Path = RELEASE_WORKFLOW,
) -> tuple[set[str], set[tuple[str, str]], str]:
    """The butler channels, the (ITCH_USER, ITCH_GAME) pairs and the whole text of release.yml."""
    text = workflow.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    channels: set[str] = set()
    games: set[tuple[str, str]] = set()
    for job in data.get("jobs", {}).values():
        for step in job.get("steps", []):
            env = step.get("env") or {}
            if "CHANNEL" in env:
                channels.add(str(env["CHANNEL"]))
                games.add((str(env.get("ITCH_USER")), str(env.get("ITCH_GAME"))))
    return channels, games, text


def validate(store: dict[str, Any], root: Path = ROOT) -> list[str]:
    """Every mismatch between the store data and the repo, as readable messages."""
    missing = [
        f"store.yaml: missing key '{k}'" for k in REQUIRED_KEYS if k not in store
    ]
    if missing:
        return missing
    if not all(isinstance(t, str) for t in store["tags"]):
        return ["tags: every tag must be a quoted string (a bare 2048 is a number)"]
    problems = [
        *_check_listing(store),
        *_check_files(store, root),
        *_check_languages(store, root),
        *_check_version(root),
        *_check_release_workflow(store, root),
        *_check_uploads(store),
    ]
    try:
        render_description(store)
    except StoreError as error:
        problems.append(str(error))
    return problems


def _check_listing(store: dict[str, Any]) -> list[str]:
    problems = []
    tags = store["tags"]
    if not 1 <= len(tags) <= MAX_TAGS:
        problems.append(f"tags: {len(tags)} tags, itch.io allows 1 to {MAX_TAGS}")
    if len({t.lower() for t in tags}) != len(tags):
        problems.append("tags: duplicates")
    others = {x.lower() for x in [*store["genre"], *store["platforms"]]}
    overlap = {t.lower() for t in tags} & others
    if overlap:
        problems.append(f"tags: {sorted(overlap)} repeat the genre or a platform")
    if not store["genre"]:
        problems.append("genre: empty")
    for name in ("bg", "bg2", "text", "link"):
        if not HEX_COLOR.match(str(store["theme"][name])):
            problems.append(
                f"theme.{name}: '{store['theme'][name]}' is not a #RRGGBB color"
            )
    return problems


def _check_files(store: dict[str, Any], root: Path) -> list[str]:
    media = store["media"]
    # banner and banner_preview may be null (a game without a banner).
    files = [
        v for k, v in media.items() if k != "screenshots" and v is not None
    ] + list(media["screenshots"])
    problems = [
        f"media: file '{rel}' does not exist"
        for rel in files
        if not (root / rel).is_file()
    ]
    if len(media["screenshots"]) < 3:
        problems.append(
            "media.screenshots: itch.io wants at least 3 (4 or more is better)"
        )
    return problems


def _check_languages(store: dict[str, Any], root: Path) -> list[str]:
    lang_dir = root / "config" / "lang"
    if not lang_dir.is_dir():
        return []  # a game without translations has nothing to cross-check
    lang_files = {p.stem for p in lang_dir.glob("*.yaml")}
    if set(store["languages"]) == lang_files:
        return []
    return [
        f"languages: store.yaml has {sorted(store['languages'])}, "
        f"config/lang/ has {sorted(lang_files)}"
    ]


def _check_version(root: Path) -> list[str]:
    version = project_version(root)
    if VERSION.fullmatch(version) is None:
        return [f"version: pyproject.toml's '{version}' is not X.Y.Z"]
    tag = latest_tag(root)
    if tag is not None and version_key(tag) > version_key(version):
        return [f"version: latest tag {tag} is newer than pyproject.toml's {version}"]
    return []


def _check_release_workflow(store: dict[str, Any], root: Path) -> list[str]:
    problems = []
    channels, games, workflow_text = release_channels(
        root / ".github" / "workflows" / "release.yml"
    )
    upload_channels = {u["channel"] for u in store["uploads"]}
    if upload_channels != channels:
        problems.append(
            f"uploads: channels {sorted(upload_channels)} differ from release.yml's "
            f"butler channels {sorted(channels)}"
        )
    unknown = channels - set(CHANNEL_PLATFORMS)
    if unknown:
        problems.append(
            f"release.yml: channel(s) {sorted(unknown)} have no platform mapping"
        )
    expected = {CHANNEL_PLATFORMS[c] for c in channels if c in CHANNEL_PLATFORMS}
    if set(store["platforms"]) != expected:
        problems.append(
            f"platforms: {sorted(store['platforms'])} differ from the release "
            f"workflow's {sorted(expected)}"
        )
    if games != {(store["itch_user"], store["slug"])}:
        problems.append(
            f"release.yml: itch.io game(s) {sorted(games)} differ from "
            f"{store['itch_user']}/{store['slug']}"
        )
    if store["url"] != f"https://{store['itch_user']}.itch.io/{store['slug']}":
        problems.append("url: does not match itch_user and slug")
    problems += [
        f"github_release_files: '{item['file']}' is not in release.yml"
        for item in store["github_release_files"]
        if item["file"] not in workflow_text
    ]
    return problems


def _check_uploads(store: dict[str, Any]) -> list[str]:
    problems = [
        f"uploads: '{u['file']}' ticks unknown platform '{box}'"
        for u in store["uploads"]
        for box in u["executable_for"]
        if box not in store["platforms"]
    ]
    embeds = [u for u in store["uploads"] if u.get("kind")]
    if store["kind"] == "HTML" and len(embeds) != 1:
        problems.append(
            "uploads: an HTML page needs exactly one upload with a 'kind' (the embed)"
        )
    return problems


def lookup(store: dict[str, Any], path: str) -> str:
    value: Any = {**store, "version": project_version()}
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            raise StoreError(f"description: unknown placeholder '{{{{{path}}}}}'")
        value = value[part]
    return str(value)


def inline_html(text: str, store: dict[str, Any]) -> str:
    """One string of description text as HTML: placeholders, **strong**, `code`, [link](url)."""
    text = PLACEHOLDER.sub(lambda m: lookup(store, m.group(1)), text)
    out: list[str] = []
    position = 0
    for match in INLINE.finditer(text):
        out.append(html.escape(text[position : match.start()], quote=False))
        strong, code, label, href = match.groups()
        if strong is not None:
            out.append(f"<strong>{html.escape(strong, quote=False)}</strong>")
        elif code is not None:
            out.append(f"<code>{html.escape(code, quote=False)}</code>")
        else:
            out.append(
                f'<a href="{html.escape(href, quote=True)}">{html.escape(label, quote=False)}</a>'
            )
        position = match.end()
    out.append(html.escape(text[position:], quote=False))
    return "".join(out)


def render_description(store: dict[str, Any]) -> str:
    sections: list[str] = []
    for section in store["description"]:
        lines = [f"<h2>{inline_html(section['heading'], store)}</h2>"]
        for block in section["blocks"]:
            if "p" in block:
                lines.append(f"<p>{inline_html(block['p'], store)}</p>")
            elif "ul" in block:
                lines.append("<ul>")
                lines += [
                    f"  <li>{inline_html(item, store)}</li>" for item in block["ul"]
                ]
                lines.append("</ul>")
            elif "image" in block:
                image = block["image"]
                lines.append(
                    f'<p><img src="{html.escape(image["src"], quote=True)}" '
                    f'alt="{html.escape(image["alt"], quote=True)}"></p>'
                )
            else:
                raise StoreError(
                    f"description: unknown block {sorted(block)} (use p, ul, image)"
                )
        sections.append("\n".join(lines))
    return "\n\n".join(sections) + "\n"


def render_checklist(store: dict[str, Any]) -> str:
    version = project_version()
    embed = store["browser_embed"]
    ai = store["ai_disclosure"]
    media = store["media"]
    rows = [
        (
            "Title / project URL",
            f"{store['title']} / `{store['slug']}` ({store['url']})",
        ),
        ("Short description or tagline", store["tagline"]),
        ("Classification", store["classification"]),
        ("Kind of project", store["kind"]),
        ("Release status", f"{store['release_status']} (as of {version})"),
        ("Platforms", ", ".join(store["platforms"])),
        ("Genre", ", ".join(store["genre"])),
        ("Tags (max 10)", ", ".join(store["tags"])),
        ("Languages", ", ".join(store["languages"].values())),
        ("Inputs", ", ".join(store["inputs"])),
        ("Pricing", store["pricing"]),
        ("Description", "paste `docs/store/description.html` in HTML mode"),
        ("App store links", store["app_store_links"]),
        ("Custom noun", store["custom_noun"]),
        ("Gameplay video or trailer", store["trailer"]),
        ("Community", _community(store["community"])),
        ("Visibility and access", store["visibility"]),
        ("Cover image", f"`{media['cover']}`"),
        ("Banner", _banner(media)),
        ("Icon", f"`{media['icon']}`"),
        (
            "GitHub social preview",
            f"`{media['social_preview']}` (repository Settings, by hand)",
        ),
    ]
    lines = [
        "# Store page checklist",
        "",
        "<!-- Generated by scripts/gen_store.py from docs/store/store.yaml; don't edit by hand. -->",
        "",
        f"What to set on the edit page of <{store['url']}>, field by field. Edit `store.yaml`,",
        "run `uv run python scripts/gen_store.py`, then paste. The reasoning behind the values is in",
        "[README.md](README.md).",
        "",
        "| Field | Value |",
        "|---|---|",
        *[f"| {name} | {_cell(value)} |" for name, value in rows],
        "",
        "## Uploads",
        "",
        "The release workflow's butler jobs push the builds to these channels; itch.io names the",
        'files after them. Tick the "Executable for" boxes so the right download buttons and',
        "platform filters show.",
        "",
        "| File | Butler channel | Executable for | Kind |",
        "|---|---|---|---|",
    ]
    for upload in store["uploads"]:
        lines.append(
            f"| `{_cell(upload['file'])}` | `{_cell(upload['channel'])}` | "
            f"{_cell(', '.join(upload['executable_for']) or 'none')} | "
            f"{_cell(upload.get('kind', 'default'))} |"
        )
    if store["github_release_files"]:
        lines += [
            "",
            "Only on the [GitHub release]("
            f"{store['repo']}/releases/latest) (not uploaded to itch.io): "
            + "; ".join(
                f"`{f['file']}` ({f['note']})" for f in store["github_release_files"]
            )
            + ".",
        ]
    lines += [
        "",
        "## Browser embed",
        "",
        f"- Size: {embed['width']} x {embed['height']}",
        f"- Fullscreen button: {'on' if embed['fullscreen_button'] else 'off'}",
        f"- Mobile friendly: {'on' if embed['mobile_friendly'] else 'off'}",
        f"- Why: {embed['note']}",
        "",
        "## AI disclosure",
        "",
        f"- Uses AI: {'yes' if ai['uses_ai'] else 'no'}",
        f"- Kinds: {', '.join(ai['kinds'])}",
        f"- {' '.join(str(ai['kinds_note']).split())}",
        "- Statement of AI usage (shown publicly):",
        "",
        f"> {' '.join(str(ai['statement']).split())}",
        "",
        "## Download and install instructions",
        "",
        "Paste into the field:",
        "",
        "```",
        str(store["install_instructions"]).rstrip("\n"),
        "```",
        "",
        "## Screenshots",
        "",
        "Upload in this order (1920x1080):",
        "",
        *[f"{i}. `{path}`" for i, path in enumerate(media["screenshots"], 1)],
        "",
        "## Theme",
        "",
        'Set in the theme editor of the live page ("Edit theme").',
        "",
        "| Group | Setting | Value |",
        "|---|---|---|",
    ]
    theme = store["theme"]
    lines += [
        f"| Color | BG | `{theme['bg']}` |",
        f"| Color | BG 2 | `{theme['bg2']}` |",
        f"| Color | Text | `{theme['text']}` |",
        f"| Color | Link | `{theme['link']}` |",
        f"| Text | Font | {_cell(theme['font'])} |",
        f"| Text | Size | {_cell(theme['text_size'])} |",
        f"| Layout | Screenshots | {_cell(theme['screenshots_layout'])} |",
        f"| Images | Banner | {_theme_banner(media, theme)} |",
        f"| Images | Background | {_cell(theme['background_image'])} |",
        "",
        f"Author link: [{store['author']['name']}]({store['author']['url']}).",
        "",
    ]
    return "\n".join(lines)


def _banner(media: dict[str, Any]) -> str:
    if media["banner"] is None:
        return "none"
    return f"`{media['banner']}` (preview: `{media['banner_preview']}`)"


def _theme_banner(media: dict[str, Any], theme: dict[str, Any]) -> str:
    if media["banner"] is None:
        return "none"
    return f"`{media['banner']}`, align {_cell(theme['banner_align'])}"


def _cell(value: str) -> str:
    return " ".join(str(value).split()).replace("|", "\\|")


def _community(community: dict[str, Any]) -> str:
    comments = "on" if community["comments"] else "off"
    board = "on" if community["discussion_board"] else "off"
    return f"Comments {comments}, discussion board {board}. {community['note']}"


def outputs(store: dict[str, Any]) -> dict[Path, str]:
    return {DESCRIPTION: render_description(store), CHECKLIST: render_checklist(store)}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    check = "--check" in args
    store = load_store()
    problems = validate(store)
    if problems:
        print("store.yaml disagrees with the repo:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    stale = []
    for path, text in outputs(store).items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == text:
            continue
        if check:
            stale.append(path.name)
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote docs/store/{path.name}")
    if stale:
        print(
            f"out of date: {', '.join(stale)}; run scripts/gen_store.py",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
