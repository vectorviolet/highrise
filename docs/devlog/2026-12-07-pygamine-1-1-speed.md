# Keeping the game's speed on pygamine 1.1
<!-- index | refs: PR #128 | area: Engine, web -->

**Date:** 2026-12-07 · **Area:** Engine, web · **PR:** [#128](https://github.com/vectorviolet/highrise/pull/128)

## Context

pygamine 1.1 replaces `Clock.tick(fps)` with an exact frame pacer. Highrise moves buildings and clouds a
fixed step per update, and `window.fps` was 165. The old call really ran about 152 updates a second in a
visible window (149.4 to 153.2 over six 2 s runs), so an exact 165 would make the motion about 8.5% faster.
Payouts, the day/night cycle and the floating texts use real time and are not affected. The browser adds
motion steps from `1000 / window.fps`, so it ran 165 steps a second.

## Options

- **Cap 152 on desktop, `window.web_motion_fps: 165` for the browser** (chosen): the smallest change that
  keeps both speeds, one setting for each number.
- Keep 165 and make the motion time-based: the right long-term fix, but it changes how every step is
  written; a separate card.
- Keep 165 and accept 8.5% faster motion: rejected, the owner was told the speed stays.

## Decision and result

`window.fps` is 152 and the browser's rate has its own key. Measured in a visible window: 152.0 to 152.2
updates a second (before, 151.2 on average); a building slide takes the same number of updates. Browser
motion is unchanged at 165 steps a second.
