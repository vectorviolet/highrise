# Hardware cursor
<!-- index | refs: #118, PR #120 | area: UI -->

**Date:** 2026-11-30 · **Area:** UI · **Issue:** [#118](https://github.com/vectorviolet/highrise/issues/118) · **PR:** [#120](https://github.com/vectorviolet/highrise/pull/120) · **Engine ADR:** pygamine [0011](https://github.com/vectorviolet/pygamine/blob/main/docs/decisions/0011-hardware-cursor-states.md)

## Context

Highrise hid the system cursor and drew Kenney's pointer (`cursor.png`, 32x32) as a sprite every
frame, so it trailed the real mouse by a frame. pygamine now offers named hardware cursor states
(`Mouse.set_cursors`), which the operating system draws with no lag.

## Options

- **Scaling.** The hardware cursor is in screen pixels, the game in design pixels (1920x1080).
  Fractional scaling keeps the size relative to the window exactly but stretches pixel art unevenly
  at most window sizes. `integer_scale` keeps whole-pixel art and steps the size (32 px in any window up to
  about 2880 px wide, 64 px from there). `native_size` never scales.
- **Hotspot.** The sprite is a rounded pointer whose tip is its top-left corner. The old sprite was
  placed with its top-left corner (a transparent pixel) on the mouse, so clicks landed about
  3 px up-left of the visible tip. The hotspot is now (3, 3), the first opaque pixel on the corner's diagonal.

## Decision

`integer_scale=True`, one state, hotspot (3, 3). Chosen by Claude for crisp pixel art at every
window size; the owner reviews it by playing. The web keeps pygamine's default (a software cursor
drawn by `Mouse.draw()`). The README capture script uses the software path on purpose, so its
pictures still show the pointer.

## Result

The cursor follows the mouse with no lag, clicks land on its tip, and `cursor_size` and the sprite
cursor code are gone.
