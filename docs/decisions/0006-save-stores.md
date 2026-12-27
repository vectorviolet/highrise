# 0006. Two save stores and one save model
<!-- index | refs: #3, PR #141 -->

- **Status:** Accepted
- **Date:** 2026-12-27
- **Issues / PRs:** [#3](https://github.com/vectorviolet/highrise/issues/3), [PR #141](https://github.com/vectorviolet/highrise/pull/141)

## Context

Saving was two mixins of `Game`: `GamePersistenceMixin` (SQLite) and `WebPersistenceMixin`
(localStorage), the second overriding the first method by method and calling `super()` on desktop.
Both read and wrote the live game's objects directly, so neither could be used or tested without a
`Game`, or something shaped like one, and every new saved value touched both chains.

## Decision

- `app/saves.py` holds the model (`SaveData`, `GameSettings`) and the `Saves` protocol.
  `SqliteSaves` (`app/sqlite_saves.py`) and `BrowserSaves` (`app/browser_saves.py`) implement it.
- `Game` picks the store once, with `web.is_web()`. A store never touches `Game`: `Game` applies a
  `SaveData` to its objects and builds one from them.
- The checks on a saved building (level, door side, held-back income) are functions in
  `app/saves.py`, run by `Game` when it applies a save, so both stores share them. What only a
  hand-edited browser save needs (types, one building per tile) stays in `BrowserSaves`.
- When the browser saves on its own (`app/autosave.py`) and what it warns about
  (`app/storage_notices.py`) are not the store's business: they are small helpers `Game` drives.
- The save format does not change. New database columns go in `sqlite_saves.MIGRATIONS`.

## Consequences

- A new saved value is a `SaveData` (or `GameSettings`) field, one line each in `Game`'s apply and
  capture, and its reading and writing in both stores.
- Saves of released versions in `tests/fixtures/saves/` must keep loading
  (`tests/test_save_fixtures.py`), and a database keeps the schema it had before this change.
- A desktop save is still several separate transactions, as it was before.

## Alternatives considered

- One store class with `if web.is_web()` in each method: the two share almost no code.
- Stores that take `Game` and fill it: the dependency this removes.
