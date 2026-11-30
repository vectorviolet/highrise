# 0005. Store page settings as data, with a generated description and a drift check
<!-- index | refs: #109, PR #110 -->

- **Status:** Accepted
- **Date:** 2026-11-28
- **Issues / PRs:** [#109](https://github.com/vectorviolet/highrise/issues/109), [PR #110](https://github.com/vectorviolet/highrise/pull/110)

## Context

itch.io has no API for editing a game page (butler only uploads builds; the server API is read-only
for games), so the page stays a manual paste. The facts behind it lived in prose in
`docs/store/README.md` and drifted: the kind of project, the platforms, the web build and the
installer went stale after the 1.1 releases. Chokepoint, The Hunted and Logic Games will copy this
setup, and pygamine's `docs/STANDARDS.md` will list it.

## Decision

- `docs/store/store.yaml` holds every edit-page field and the description's text. It is the only
  place a game's store values are written.
- The generator renders `description.html` and `CHECKLIST.md` from it and cross-checks the
  facts the repo already knows (the `pyproject.toml` version and the latest tag, the release
  workflow's butler channels and itch.io game, `config/lang/`, the listed files). `check` fails
  when an output is stale and runs in the test suite (`tests/test_store.py`). The generator holds no
  game values. It was a copied `scripts/gen_store.py`; it is now pygamine's `pygamine.devtools.store`
  (its ADR 0009), and `scripts/gen_store.py` only holds Highrise's config.
- The weekly `store-drift` workflow and `gen_store.py drift` fetch the public page (plain
  GET, no login, no secrets), compare the visible fields with the YAML and keep one issue open while
  they differ. The owner still pastes.

## Consequences

A fact has one home, and a stale page is reported instead of discovered by chance. The comparison
reads itch.io's HTML, so a layout change makes the parser fail loudly (exit code 2, the job fails and
the issue is left alone) and needs a fix with a new fixture in `tests/fixtures/`. Fields the public
page does not show (upload files, theme, embed size, community) stay checklist-only.

## Alternatives considered

- Keep the prose README: what failed.
- Browser automation of the edit page with a login cookie in CI: rejected, see the
  [devlog](../devlog/2026-11-28-store-settings-as-yaml.md).
