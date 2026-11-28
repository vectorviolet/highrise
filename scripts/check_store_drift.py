"""Compare the public itch.io page with docs/store/store.yaml and report what differs.

    uv run python scripts/check_store_drift.py                    # fetch the live page
    uv run python scripts/check_store_drift.py --html page.html   # use a saved copy
    uv run python scripts/check_store_drift.py --report out.md    # also write the report

No login and no secrets: a plain GET of the public page. Exit code 0: the page matches,
1: it differs (the report lists each field), 2: the page could not be fetched or parsed.
The weekly workflow .github/workflows/store-drift.yml opens or updates one issue from the
report, and closes it when everything matches.

Compared, per field: title, tagline, status, platforms, genre, tags, AI disclosure (kinds
and statement), the description's text and its links. The checks that the page can't show
(upload files, theme, embed size) stay in the checklist for the owner.
"""

from __future__ import annotations

import argparse
import http.client
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import gen_store

USER_AGENT = "Mozilla/5.0 (compatible; store-drift-check)"
# Edit-page labels that the public page shows under another name.
PLATFORM_LABELS = {"Web": "HTML5"}
AI_KIND_LABELS = {"Text & Dialog": "Text", "Sounds": "Audio"}
VOID = {"br", "img", "hr", "meta", "link", "input"}


class PageError(ValueError):
    """The page lacks something the check reads (the layout may have changed)."""


class PageParser(HTMLParser):
    """Collects the visible facts of an itch.io game page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title = ""
        self.rows: dict[str, list[str]] = {}
        self.statement = ""
        self.description_text: list[str] = []
        self.description_links: list[str] = []
        self._row: str | None = None
        self._cell = 0
        self._in_title = False
        self._stack: list[tuple[str, str]] = []  # (tag, role)

    def _depth_of(self, role: str) -> int:
        return sum(1 for _, r in self._stack if r == role)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "meta" and a.get("name") == "description":
            self.meta["description"] = a.get("content", "")
        if tag == "h1" and a.get("itemprop") == "name":
            self._in_title = True
        role = ""
        classes = a.get("class", "").split()
        if tag == "div" and "formatted_description" in classes:
            role = "description"
        elif tag == "div" and "ai_disclosure_statement" in classes:
            role = "statement"
        elif tag == "tr":
            role = "row"
            self._row = None
            self._cell = 0
        elif tag == "td":
            self._cell += 1
            role = "cell"
        if tag == "a" and self._depth_of("description"):
            self.description_links.append(a.get("href", ""))
        if tag not in VOID:
            self._stack.append((tag, role))
        if tag == "a" and self._depth_of("cell") and self._cell == 2 and self._row:
            self.rows.setdefault(self._row, []).append("")

    def handle_endtag(self, tag: str) -> None:
        if tag == "h1":
            self._in_title = False
        if tag in VOID:
            return
        if not any(open_tag == tag for open_tag, _ in self._stack):
            return  # a stray end tag must not empty the stack
        while self._stack:
            popped, _ = self._stack.pop()
            if popped == tag:
                break

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if self._depth_of("description"):
            self.description_text.append(data)
        if self._depth_of("statement"):
            self.statement += data
            return
        if self._depth_of("cell"):
            text = data.strip()
            if not text:
                return
            if self._cell == 1:
                self._row = text
            elif self._cell == 2 and self._row and self._stack[-1][0] == "a":
                self.rows[self._row][-1] += text


def normalize(text: str) -> str:
    return " ".join(text.split())


def parse_page(page: str, uses_ai: bool = True) -> dict[str, Any]:
    parser = PageParser()
    parser.feed(page)
    if (
        not parser.title
        or "description" not in parser.meta
        or not parser.description_text
    ):
        raise PageError(
            "title, meta description or description not found; did itch.io's layout change?"
        )
    rows = parser.rows
    required = ["Status", "Platforms", "Genre", "Tags"]
    if uses_ai:
        required.append("AI Disclosure")
    missing = [name for name in required if not rows.get(name)]
    if uses_ai and not parser.statement.strip():
        missing.append("the AI disclosure statement")
    if missing:
        raise PageError(
            f"info table row(s) not found: {', '.join(missing)}; "
            "did itch.io's layout change?"
        )
    return {
        "title": normalize(parser.title),
        "tagline": normalize(parser.meta["description"]),
        "status": rows["Status"],
        "platforms": rows["Platforms"],
        "genre": rows["Genre"],
        "tags": rows["Tags"],
        "ai_kinds": rows.get("AI Disclosure", []),
        "ai_statement": normalize(parser.statement),
        "description": normalize("".join(parser.description_text)),
        "links": sorted({link for link in parser.description_links if link}),
    }


def expected(store: dict[str, Any]) -> dict[str, Any]:
    """The same fields, from store.yaml and its generated description."""
    description = PageParser()
    description.feed(
        f'<div class="formatted_description">{gen_store.render_description(store)}</div>'
    )
    ai = store["ai_disclosure"]
    return {
        "title": store["title"],
        "tagline": normalize(store["tagline"]),
        "status": [store["release_status"]],
        "platforms": [PLATFORM_LABELS.get(p, p) for p in store["platforms"]],
        "genre": list(store["genre"]),
        "tags": [str(t) for t in store["tags"]],
        "ai_kinds": [AI_KIND_LABELS.get(k, k) for k in ai["kinds"]]
        if ai["uses_ai"]
        else [],
        "ai_statement": normalize(str(ai["statement"])) if ai["uses_ai"] else "",
        "description": normalize("".join(description.description_text)),
        "links": sorted({link for link in description.description_links if link}),
    }


def compare(want: dict[str, Any], got: dict[str, Any]) -> list[str]:
    """One line per differing field."""
    lines = []
    for field, expect in want.items():
        actual = got[field]
        if isinstance(expect, list) and field != "links":
            same = sorted(x.lower() for x in expect) == sorted(
                x.lower() for x in actual
            )
        else:
            same = expect == actual
        # The AI disclosure row also holds the "AI Assisted" label next to the kinds.
        if field == "ai_kinds" and not same:
            same = sorted(x.lower() for x in expect) == sorted(
                x.lower() for x in actual if x.lower() != "ai assisted"
            )
        if same:
            continue
        if field == "description":
            lines.append(f"- **description**: {describe_text_diff(expect, actual)}")
        elif field == "links":
            missing = [x for x in expect if x not in actual]
            extra = [x for x in actual if x not in expect]
            lines.append(
                f"- **description links**: missing on the page {missing}, only on the page {extra}"
            )
        else:
            lines.append(
                f"- **{field}**: store.yaml has `{expect}`, the page shows `{actual}`"
            )
    return lines


def describe_text_diff(expect: str, actual: str) -> str:
    """Where the two texts first differ, with a little context."""
    index = next(
        (i for i, (a, b) in enumerate(zip(expect, actual)) if a != b),
        min(len(expect), len(actual)),
    )
    start = max(0, index - 30)
    return (
        f"first difference at character {index}: store.yaml has `...{expect[start : index + 60]}...`, "
        f"the page shows `...{actual[start : index + 60]}...` (paste docs/store/description.html)"
    )


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 (fixed https URL)
        return response.read().decode("utf-8")


def report(store: dict[str, Any], differences: list[str]) -> str:
    if not differences:
        return f"The itch.io page <{store['url']}> matches docs/store.\n"
    return (
        f"The public itch.io page <{store['url']}> differs from `docs/store/store.yaml` "
        "in these fields. Paste the generated `docs/store/description.html` and set the fields "
        "from `docs/store/CHECKLIST.md`, or fix the YAML if the page is right.\n\n"
        + "\n".join(differences)
        + "\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--html", type=Path, help="read this saved page instead of fetching"
    )
    parser.add_argument(
        "--report", type=Path, help="also write the report to this file"
    )
    args = parser.parse_args(argv)
    try:
        return run(args)
    except Exception as error:  # noqa: BLE001 (any failure is "could not check", never "differs")
        print(f"could not check the page: {error!r}", file=sys.stderr)
        return 2


def run(args: argparse.Namespace) -> int:
    store = gen_store.load_store()
    problems = gen_store.validate(store)
    if problems:
        print(
            "store.yaml is invalid; run scripts/gen_store.py\n" + "\n".join(problems),
            file=sys.stderr,
        )
        return 2
    try:
        page = (
            args.html.read_text(encoding="utf-8") if args.html else fetch(store["url"])
        )
        got = parse_page(page, store["ai_disclosure"]["uses_ai"])
    except (OSError, ValueError, http.client.HTTPException, PageError) as error:
        print(f"could not read the page: {error}", file=sys.stderr)
        return 2
    differences = compare(expected(store), got)
    text = report(store, differences)
    print(text)
    if args.report:
        args.report.write_text(text, encoding="utf-8", newline="\n")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
