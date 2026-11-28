# Private-window notice
<!-- index | refs: #103, PR #111 | area: Web -->

**Date:** 2026-11-28 · **Area:** Web · **Issue:** [#103](https://github.com/vectorviolet/highrise/issues/103) · **PR:** [#111](https://github.com/vectorviolet/highrise/pull/111)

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

## Measurements

Chrome 158 on Windows, loading a page that prints `navigator.storage.estimate()`, driven over the
DevTools protocol: a normal profile, a `--incognito` window, and an off-the-record browser context.

| Probe | Normal | Incognito | Private context |
| --- | --- | --- | --- |
| `estimate().quota` | 10,737,418,240 (10 GiB) | 10,737,418,240 | 10,737,418,240 |
| `performance.memory.jsHeapSizeLimit` | 4,395,630,592 | 4,395,630,592 | 4,395,630,592 |
| OPFS (`getDirectory()`), `webkitRequestFileSystem`, IndexedDB | work | work | work |
| `storage.persisted()` | false | false | false |

Nothing separates them: the old "incognito quota is tiny" trick no longer holds in current Chrome,
and the old file-system probes no longer fail. Firefox is not installed here, so Firefox's private
windows were not measured.

## Decision

Default chosen by Claude, for the owner to review in the PR. Detection stays best effort:
nothing measured separates a private window from a normal one in current Chrome, so the notice
will mostly not show there. The page still treats a quota under 120 MiB as private (older Chrome
and other browsers may behave that way); a miss shows no notice, which is harmless. Worth
revisiting if a browser exposes a real signal.

- The page script sets `window.highriseIncognito` to the string "1" or "0" (a plain string
  survives pygbag's JavaScript proxy), answers "0" after 3 s if `estimate()` never settles, and
  `web.is_private_window()` parses it and returns None on any error.
- A new text, "This looks like a private window. Progress will be lost when you close it." Same
  box as the blocked-storage notice. If storage is blocked or a write is refused, only that
  notice shows, because it says everything the private text would. An unreadable-save notice
  stacks on top as before.
- The game reads the answer once, on the first update after it arrives.

![The notice over the board](img/103-private-window-notice.png)

The picture is the template's own notice rule over an earlier board shot.

## Rejected alternatives

- **Reuse `storage.unavailable`:** it says the browser storage is unavailable and the progress
  is lost on reload, which is untrue in a private window (saving works until it closes).
- **`navigator.storage.persisted()`:** returns false in a normal profile too (measured above), so
  it says nothing about privacy.
- **Probing the file-system APIs or heap size:** identical in a normal and a private window now.

## Result

Tests cover the answer arriving late and at boot, a normal window, the notice surviving a good
save and yielding to a refused write, and a page that throws. A real pygbag build
(`scripts/build_web.py`, served on 127.0.0.1, headless Chrome) read the string "1" through the
proxy and showed the notice; "0" showed nothing. That run forced the answer by setting the flag
by hand, because no real private window reports a small quota in Chrome 158.
