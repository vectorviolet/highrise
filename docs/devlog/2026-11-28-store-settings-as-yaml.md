# Store settings as YAML, a generated description and a drift check
<!-- index | refs: #109, PR #110 | area: Docs, release -->

**Date:** 2026-11-28 · **Area:** Docs, release · **Issue:** [#109](https://github.com/vectorviolet/highrise/issues/109) · **PR:** [#110](https://github.com/vectorviolet/highrise/pull/110)

## Context

itch.io has no API for editing a game page: butler only uploads builds, and the server-side API is
read-only for games. So the page is pasted by hand, and the facts behind it lived in prose in
`docs/store/README.md`. After the 1.1 releases that prose was wrong in five places: the kind of
project (Downloadable, now HTML), the platforms (no Web), the uploads (no `html5` channel, no
installer), the install text (nothing about the browser version or where it saves) and the release
status (1.0.0 instead of 1.1.0). Nothing noticed, because nothing compared the page to the repo.

## Options

- **Keep the prose README** and be more careful. This is what drifted.
- **YAML, a generator and a drift check.** The facts live in `store.yaml`; a script renders the
  description and a field-by-field checklist and cross-checks what the repo knows; a weekly job
  compares the public page with the YAML and opens an issue when they differ. The owner still pastes.
- **Browser automation of the edit page**, with a login cookie in CI, so the page updates itself.

Before and after, side by side: the old prose table (left) said Downloadable and had no Web
platform; the generated checklist (right) is one row per edit-page field, from the same data as the
description.

<img src="img/109-store-before-after.png" width="640">

## Decision

The owner chose the second option on 2026-11-28. Highrise goes first and is the model for the other
games; the scripts are game-agnostic and all game values are in `store.yaml`.

## Rejected alternatives

- **Browser automation with a login cookie:** the cookie gives full access to the whole itch.io
  account (a CI secret that can publish, delete or change payouts), 2FA and captchas break unattended
  logins, and the edit form changes without notice, so the automation would fail silently or, worse,
  half-save.

## Result

`store.yaml` replaces the prose tables; `CHECKLIST.md` and `description.html` are generated; the
description changes only where facts were stale (the browser version and installer in "Installing", the
LinkedIn author link). The first drift run against the live page lists exactly those differences until
the owner pastes the new text (see the PR).

## Revisit if

- itch.io adds a page API, which would let the generator push instead of the owner pasting.
- itch.io changes the public page's layout and the drift parser fails (fix the parser and the
  fixture in `tests/fixtures/`).
