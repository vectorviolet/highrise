# Private-window hint
<!-- index | refs: #103, PR #111 | area: Web -->

**Date:** 2026-11-28 · **Area:** Web · **Issue:** [#103](https://github.com/vectorviolet/highrise/issues/103) · **PR:** [#111](https://github.com/vectorviolet/highrise/pull/111)

## Context

In a private (incognito) window the browser build saves fine while the window is open, and
everything is wiped when it closes. The blocked-storage probe passes there, so the player got no
warning. The issue proposed detecting a private window and showing the storage notice.

## Options

- **Detection:** browsers have no "is private" flag; the usual trick is the storage quota from
  `navigator.storage.estimate()`. A first version of this PR implemented it.
- **Always-shown hint:** one line on the web main menu, whatever the window.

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

Owner decision, after the measurements: detection is not possible in Chrome 158, so the web main
menu always shows one small line under the menu panel, in the menu's dark navy: "Progress is saved
in this browser. Private windows don't keep it." It is built into `config/panels.yaml` (`web_hint`
in the `menu` panel) and switched on by `Game._apply_web_rows`, so desktop never shows it. The
blocked-storage notice (`storage.unavailable`) is unchanged.

![The web main menu with the hint](img/103-menu-hint.png)

The picture is a headless render of the desktop game with the web flag patched, cropped to the
menu. The real pygbag build (`scripts/build_web.py`, headless Chrome) shows the same line.

## Rejected alternatives

- **Best-effort detection (quota below a threshold):** the measured quota is the same in both
  windows, so it would almost never fire in current Chrome and could misfire elsewhere.
- **Reusing `storage.unavailable` for a guess:** it says storage is unavailable and progress is
  lost on reload, which is untrue in a private window.
- **`navigator.storage.persisted()`, file-system or heap probes:** identical in both windows.
- **Closing the card without a warning:** players in a private window would still lose progress
  without knowing.

## Result

The hint shows on the web main menu in English and Turkish and never on desktop; tests check
both. Not measured: Firefox and Safari private windows.
