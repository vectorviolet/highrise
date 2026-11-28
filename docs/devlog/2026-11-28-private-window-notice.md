# Private-window notice
<!-- index | refs: #103 | area: Web -->

**Date:** 2026-11-28 · **Area:** Web · **Issue:** [#103](https://github.com/vectorviolet/highrise/issues/103)

## Context

In a private (incognito) window the browser build saves fine while the window is open, and
everything is wiped when it closes. The blocked-storage probe passes there, so the player got no
warning.

## Options

- **Detection:** browsers have no "is private" flag. The storage quota from
  `navigator.storage.estimate()` is much smaller in Chrome's incognito than in a normal profile;
  `navigator.storage.persisted()` says nothing about privacy.
- **Where it runs:** the answer is a Promise, so the page script in `web/template.tmpl` asks and
  sets `window.highriseIncognito`; the game reads it synchronously through
  `util/web.is_private_window()` (true, false, or None until the browser answers).
- **Wording:** reuse `storage.unavailable` (says the storage is unavailable, which is untrue here)
  or a new `storage.private_window` text.

## Decision

Default chosen by Claude, for the owner to review in the PR:

- Quota below 120 MiB means "private". A wrong "false" shows nothing (harmless); only a browser
  with a tiny quota in a normal window gets a false notice.
- A new text, "This looks like a private window. Progress will be lost when you close it." Same
  box as the blocked-storage notice. If storage is blocked or a write is refused, only that
  notice shows, because it says everything the private text would. An unreadable-save notice
  stacks on top as before.
- The game reads the answer once, on the first update after it arrives.

![The notice over the board](img/103-private-window-notice.png)

The picture is the template's own notice rule over an earlier board shot.

## Result

Tests cover the answer arriving late and at boot, a normal window, the notice surviving a good
save and yielding to a refused write. Not verified: the real quota in current Chrome and Firefox
private windows (needs a hand test; the threshold is `PRIVATE_QUOTA_BYTES` in the template).
