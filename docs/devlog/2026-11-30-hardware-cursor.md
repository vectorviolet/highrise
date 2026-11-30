# Hardware cursor
<!-- index | refs: #118, PR #120 | area: UI -->

**Date:** 2026-11-30 · **Area:** UI · **Issue:** [#118](https://github.com/vectorviolet/highrise/issues/118) · **PR:** [#120](https://github.com/vectorviolet/highrise/pull/120) · **Engine ADR:** pygamine [0011](https://github.com/vectorviolet/pygamine/blob/main/docs/decisions/0011-hardware-cursor-states.md)

## Context

Highrise hid the system cursor and drew Kenney's pointer (`cursor.png`, 32x32) as a sprite every
frame, so it trailed the real mouse by a frame. pygamine now offers named hardware cursor states
(`Mouse.set_cursors`), which the operating system draws with no lag. The issue asks for the same
look as today at every window size.

## Options

The hardware cursor is in screen pixels, the game in design pixels (1920x1080), so the engine
scales the image with the window. Both pictures are mock-ups made from a game screenshot at a
1280 px wide window (the pointer is pasted in at the size each option gives, hotspot on the same
point); they are not captures of the real OS cursor.

<table>
<tr>
<td><img src="img/118-cursor-fractional.png" width="400"><br>Fractional (pygamine's default): 21 px at 1280 wide, 32 px at 1920, 48 px at 2880, 64 px at 3840. Same size relative to the window as the old sprite. Nearest-neighbor scaling is uneven between those sizes (a pixel row can be dropped or doubled).</td>
<td><img src="img/118-cursor-integer.png" width="400"><br>Integer (<code>integer_scale=True</code>): 32 px at 1280 wide, 32 px at 1920, 64 px from about 2880. Even pixels, but the pointer is a third larger relative to the window at 1280 than the old sprite was.</td>
</tr>
</table>

The hotspot is the other choice. The sprite is a rounded pointer whose tip is its top-left corner.
The old sprite was placed with its top-left corner (a transparent pixel) on the mouse, so clicks
landed about 3 px up-left of the visible tip. The hotspot is now (3, 3), the first opaque pixel on
the corner's diagonal; (2, 4) and (4, 2) are equally near the corner.

## Decision

One state (`pointer`), fractional scaling (the default, so no scaling argument is passed), hotspot
(3, 3). Chosen because the issue asks for the same look as today at every window size, and the old
sprite's size followed the window. At the game's own size (1920 wide) the cursor is the native
32x32 image, exact. The web keeps pygamine's default (a software cursor drawn by `Mouse.draw()`).
The README capture script uses the software path on purpose, so its pictures still show the
pointer.

## Rejected alternatives

- **Integer scaling.** Crisper at in-between sizes, but the cursor stays 32 px in small windows
  while the old sprite shrank with the window, and it jumps in size at 2880 px. It fails the
  "same look at every window size" request.
- **Native size (`native_size=True`).** Never scales: always 32 screen pixels, so it is tiny on a
  4K screen and large in a small window, unlike the old sprite.
- **Keeping the per-frame sprite.** Same look and full control, but it is drawn one frame behind
  the mouse and freezes when the game stalls, which is what the issue is about.

## Result

The cursor follows the mouse with no lag, clicks land on its tip, and `cursor_size` and the sprite
cursor code are gone. The README preview and screenshots were captured again (the pointer is drawn
3 px up-left of where it was, because its hotspot is the tip now).
