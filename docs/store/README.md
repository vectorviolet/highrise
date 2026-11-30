# Store page (itch.io)

The itch.io page at <https://umutcanekinci.itch.io/highrise> is edited by hand on itch.io, which has
no API for editing a game page. What goes into it lives in data, not prose:

- [`store.yaml`](store.yaml): the one source for every edit-page field (tagline, kind, platforms,
  genre, tags, uploads, browser embed, AI disclosure, install text, media files, theme, the
  description's text).
- [`CHECKLIST.md`](CHECKLIST.md) and [`description.html`](description.html): generated from it. The
  checklist says field by field what to set on the edit page; the description is pasted in HTML mode.
  Don't edit them by hand.
- `cover-itchio.png` and `banner-itchio.png`: the cover (630x500) and the banner preview (960x300),
  made by `scripts/make_cover.py` from the art in `docs/design/art/`.

## Changing the page

1. Edit `store.yaml` (the facts) and run `uv run python scripts/gen_store.py gen`. The tool (pygamine's `pygamine.devtools.store`, its ADR 0009; the script only holds its config) also checks
   the YAML against the repo and fails with one message per mismatch: the version in `pyproject.toml`
   (and the latest git tag), the release workflow's butler channels and platforms, the languages in
   `config/lang/`, the tag count, and that every listed file exists. `check` fails when the
   committed outputs are stale; `tests/test_store.py` runs it in CI.
2. Paste `description.html` into the description field and set the fields `CHECKLIST.md` lists.
3. A weekly workflow (`.github/workflows/store-drift.yml`, also runnable by hand) fetches the public
   page, compares it with the YAML (pygamine's reusable workflow, pinned to a commit) and keeps one issue
   open, titled "itch.io page differs from docs/store", while they differ. Run it locally with
   `uv run python scripts/gen_store.py drift`; `tests/fixtures/itch_highrise.html` is a saved copy of
   the live page for the drift tests (it checks the tool's parser, not that the page is current). The release workflow only uploads builds with
   Butler; it never touches the page text.

The release status in the checklist comes from the version in `pyproject.toml`, so a "Release
x.y.z" PR reruns the generator ("as of x.y.z"). The latest git tag is only cross-checked (it may not
be newer than the version), because CI checkouts have no tags and the output must not depend on them.

When the game changes in a way players see (controls, features, ages), update `store.yaml` in the same
PR, regenerate and paste again. The reasoning for this setup is in
[ADR 0005](../decisions/0005-store-settings-as-data.md).

## Why these values

- **Tagline:** it does not repeat the title.
- **Genre:** Strategy, with Puzzle as the second (the merge mechanic).
- **Tags:** at most 10, and itch.io says not to repeat the genre or the platforms (the generator
  checks both). Prefer itch.io's own suggestions when it offers a near match, and don't tag the game's
  own name.
- **AI disclosure:** the answers match the description's line. Claude Code was a coding assistant
  (code); the icon, cover, banner and key arts were generated with OpenAI Codex (graphics); the store
  text and the Turkish strings were drafted with Claude (text). The in-game art is Kenney's CC0 packs
  and the music is by Sakura Girl, so no AI there.
- **Screenshots:** itch.io wants at least 4 (1920x1080 in `docs/screenshots/`, plus one from the
  devlog candidates). They show apart from the description, so the description embeds only the
  preview GIF.
- **Images:** `description.html` links the GIF from GitHub so it works when pasted as is. Better:
  upload `docs/preview.gif` through itch.io's editor and swap the image for the uploaded one, so it
  loads fast and doesn't break if the file moves in the repo.
- **Cover and banner:** `docs/design/cover.png` (1402x1122) is the larger master of the 630x500 cover.
  The banner (1920x600) is shown about 960 px wide (some players 1200 px), so 1920 px is 2x. Keep the
  key content in the central 80% of its height and check it in the theme editor on the live page.
- **GitHub social preview:** `docs/design/social-preview.png` (1280x640, built from the banner by
  `scripts/make_social_preview.py`) is uploaded by hand in the repository's Settings > Social preview
  (GitHub has no API for it); remake it when the banner changes.
- **Browser embed:** 1280 x 720 with the Fullscreen button; mobile friendly is off because the game
  needs a keyboard and mouse.

## Theme contrast

The theme colors are in `store.yaml`; they match the cover and banner, not plain black on white.
Contrast (WCAG ratio, 4.5 is the readable minimum for body text): the navy text is fine (9.6 on BG,
10.2 on BG 2), but the yellow link `#FFE278` is not (1.3 on both), so links are hard to read. A darker
link color fixes it: `#0A3AA8` (a deep blue, 5.7 on BG and 6.0 on BG 2) keeps the palette. Keep
`#FFE278` for text on dark panels only. Check the result on the live page.

## Retaking media

- Screenshots and the preview GIF: `uv run --group dev python scripts/capture_readme.py` (headless,
  1920x1080); it also writes the devlog's candidate pictures.
- Cover and banner preview: `uv run python scripts/make_cover.py`; social preview:
  `uv run python scripts/make_social_preview.py`.
