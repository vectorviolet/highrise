# Version label and the new pygamine
<!-- index | refs: #114, #103, PR #116 | area: Menus, web -->

**Date:** 2026-11-29 · **Area:** Menus, web · **Issues:** [#114](https://github.com/vectorviolet/highrise/issues/114), [#103](https://github.com/vectorviolet/highrise/issues/103) · **Engine ADRs:** pygamine [0006](https://github.com/vectorviolet/pygamine/blob/main/docs/decisions/0006-web-helpers.md), [0007](https://github.com/vectorviolet/pygamine/blob/main/docs/decisions/0007-version-label.md)

## Context

pygamine gained a version label (a small `v1.1.0` in a menu's bottom-right corner), browser
helpers (`pygamine.web`, F11 fullscreen in the browser with a mode label), one shared
bottom-center notice slot, and a private-window notice. Highrise kept its own copies of the browser
helpers and showed its "storage unavailable" warning in a yellow box at the top of the page, where
the browser's own fullscreen notice also appears. This PR bumps the submodule and adopts all of it.

## Options

- **Where the label shows:** menus only, everywhere, or never in the game. The owner picked menus
  only: it is for bug reports and screenshots of the menus, and it would sit on the board.
- **What it says:** `v1.1.0` in a release and `v1.1.0-dev` from source, so a checkout can't pass for
  a release. The web is always a release.
- **Default:** on, with a DISPLAY row to turn it off (the owner's choice).
- **Where the version comes from:** the `version` in `pyproject.toml` (the engine's ADR 0007).
  The PyInstaller spec and the web stage bundle that file; a missing file fails loudly.
- **The old notice box:** keep it beside the engine's notice, or move to the one slot. The owner's
  rule is bottom center, one slot, newest wins, so the page's box is gone.
- **Reset:** the DISPLAY page's reset button also resets the label, so it is now RESET UI (it was
  RESET UI SCALE, which would have been wrong).

Before and after (the menu, and the DISPLAY page, whose panel grew by one row and moved up to
stay centered):

![Main menu before](img/version-label/version-label-menu-before.png)
![Main menu after](img/version-label/version-label-menu-after.png)
![Display page before](img/version-label/version-label-display-before.png)
![Display page after](img/version-label/version-label-display-after.png)

## Decision (owner: menus only, text, default on; Claude: the rest)

- Every panel except the board draws the label, before the notice slot. It follows the UI scale and
  uses the game's font, and a test checks that no menu button is covered at any UI scale and
  resolution.
- Color: the engine's light gray at low opacity was unreadable on the yellow menus (owner
  play-test), so the label uses the dark navy of the text on yellow buttons (`YELLOW_TEXT_COLOR`,
  #1E1D3B) at opacity 190 of 255. A test requires 4.5:1 contrast on every menu's background.
- The setting is saved the moment it changes (the `settings` table, a `version_label` column added
  to old databases; the browser's localStorage), applied at once and reset by RESET UI.
- `util/web.py` keeps only Highrise's own `storage_available()` probe; everything else is
  `pygamine.web`. The `Game.cycle_window_mode` override is gone: the engine does the browser
  fullscreen request and shows the F11 label. The DISPLAY page's window mode text is kept (Game
  re-texts it, now from `window_mode`, so it shows the requested state at once).
- The storage warnings use `app.notice`, after the engine's first-frame private-window notice
  (the newest message wins). The owner decided: while a warning still applies (blocked storage,
  a refused write, a kept unreadable save) it is shown again after a save attempt, at most once
  every 60 s per warning (`STORAGE_NOTICE_REPEAT_MS`), and it is hidden when it stops applying.
  If both a refused write and a kept unreadable save apply, they show one after the other (they
  don't fit the pill's two lines together), the worse news first.
- The private-window notice stays on (engine default). `notice.private_window` and
  `window_mode.*` are in both language files; the Turkish texts for the notice and the row
  ("SÜRÜMÜ GÖSTER") are the owner's. The F11 label texts are written like sentences ("Tam ekran"),
  unlike the DISPLAY page's capitals; the owner can change them. This closes #103.
- `menu_btn_red` and `menu_btn_green` extend `menu_btn` now that pygamine resolves template chains.

## Rejected alternatives

- Drawing the label in the engine's menus: the engine can't tell a menu from the board.
- Keeping the template's notice box too: two places for messages, and it covered the browser's
  fullscreen notice.
- Showing a storage warning once as a 6 s toast: a player who looked away would never see it
  while their progress is at risk.
- Holding the warning on screen until the problem is fixed: it would sit over the game for the
  whole session.
- The engine's default light gray: about 1.1:1 contrast on yellow, unreadable.
- A separate "reset version label" button: the page already has one reset.

## Result

The label shows on every menu page in a build, and `scripts/build_web.py` copies `pyproject.toml`
next to `main.py`. The README's main menu picture and the DISPLAY and Game page candidates were
recaptured (they show `v1.1.0-dev`, as they come from source).
