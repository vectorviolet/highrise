# 0007. Game rules in GameSession
<!-- index | refs: #3, PR #142 -->

- **Status:** Accepted
- **Date:** 2026-12-28
- **Issues / PRs:** [#3](https://github.com/vectorviolet/highrise/issues/3), [PR #142](https://github.com/vectorviolet/highrise/pull/142)

## Context

The game rules (buying, expanding, NEXT AGE, selling, payouts, loading a board) lived in `Game`
and its event mixin, between the sounds, floating texts and panel updates they cause. A rule could
only be tested through a `Game` with faked panels and audio, and the mixin declared
`__getattr__ -> Any`, which hid what it used from `Game`.

## Decision

- `gameplay/session.py`'s `GameSession` owns the player, the board (`buildings`, `tilemap`) and the
  age tasks, and the rules that change them. It plays no sound and knows no panel.
- A rule reports what happened: the building it placed, the cost it paid, or a `Refusal`. A refused
  action changes nothing. `Game` turns the report into sounds, texts and autosaves.
- Input state (selection mode, the open info panel) and the booster highlight stay outside the
  session.
- The session applies and captures a `SaveData` (ADR 0006); the store and the volumes stay with
  `Game`.
- The menu, play and board event handlers are a `GameEvents` object that holds its host, the same
  shape as `SettingsScreens`; `GameEventsHost` lists what it uses of `Game`.

## Consequences

- Rules are tested without a `Game` (`tests/test_session.py`); `tests/test_game.py` covers the
  feedback.
- A new rule goes in `GameSession` and returns what happened; its feedback goes in `Game`.
- Payouts, merges and carried income still reach `Game` through the `Buildings` callbacks
  (ADR 0001).
- `gameplay` now imports the save model from `app/saves.py`.

## Alternatives considered

- Forwarding properties on `Game` (`game.player`, `game.buildings`): two names for one thing.
- Folding the event handlers back into `Game`: they would add to an already large class.
- Keeping the mixin with a `Protocol` as its `self` type: the protocol would have to list the
  mixin's own methods too.
