# Day and night cycle: prototype
<!-- index | refs: #88, PR #122 | area: Visuals -->

**Date:** 2026-11-30 · **Area:** Visuals · **Issue:** [#88](https://github.com/vectorviolet/highrise/issues/88) · **Status:** PROTOTYPE, nothing decided

## Context

Issue #88 asks for a day loop (dawn, day, dusk, night) with lit windows at night. Its plan starts
with a prototype that compares two looks, then the owner picks. This entry is that prototype: it
only answers "does it look good?". It is off by default, not saved, has no effect on play and has
no setting; every open design question in the issue is still open.

## Options

CPU only (pygame-ce has no shaders without OpenGL), applied to the board only (sky, clouds, tiles,
buildings); the HUD is never tinted. A time of day (0 = midnight, 0.25 dawn, 0.5 noon, 0.75 dusk)
drives a color overlay and a window glow strength. The overlay is laid over the scene with an
opacity (a multiply turned the cyan sky green at dusk). Look B adds a light map: a darker ambient
color plus a cached soft warm disc added per building, drawn at a quarter of the resolution and
scaled up, multiplied onto the scene. One light per building.

Look A is the tint only. Look B is the tint plus window glow. All pictures are real captures of
the same seeded 6x6 board at 1920x1080 (`scripts/capture_day_night.py`).

<table>
<tr><th></th><th>A: tint only</th><th>B: tint plus window glow</th></tr>
<tr><td>Dawn</td><td><img src="img/88-day-night/dawn-tint.jpg" width="400"></td><td><img src="img/88-day-night/dawn-tint-glow.jpg" width="400"></td></tr>
<tr><td>Morning (sun partway up)</td><td><img src="img/88-day-night/morning-tint.jpg" width="400"></td><td><img src="img/88-day-night/morning-tint-glow.jpg" width="400"></td></tr>
<tr><td>Day</td><td><img src="img/88-day-night/day-tint.jpg" width="400"></td><td><img src="img/88-day-night/day-tint-glow.jpg" width="400"></td></tr>
<tr><td>Dusk</td><td><img src="img/88-day-night/dusk-tint.jpg" width="400"></td><td><img src="img/88-day-night/dusk-tint-glow.jpg" width="400"></td></tr>
<tr><td>Night (moon at the top)</td><td><img src="img/88-day-night/night-tint.jpg" width="400"></td><td><img src="img/88-day-night/night-tint-glow.jpg" width="400"></td></tr>
<tr><td>Late night (moon partway down)</td><td><img src="img/88-day-night/late-night-tint.jpg" width="400"></td><td><img src="img/88-day-night/late-night-tint-glow.jpg" width="400"></td></tr>
</table>

A sun and a moon, drawn in code (no assets), cross the sky in both looks: the sun from the left edge at
dawn to the right edge at dusk, the moon the same from dusk to dawn, both driven by the same time of
day. The sun sits in the sky layer, under the clouds and the board. The moon is drawn after the tint and the light map (the owner wanted it bright), so it is over the clouds but still under the HUD, and its arc stays above the board. The arcs stay in the upper half
so the HUD bar is never touched; all sizes and positions are fractions of the window size. The sun
is a flat disc with a soft glow, warmer, orange and larger near the horizon; the moon is a pale disc
with a few craters and a bluish glow. The tint covers the sun like the rest of the board; the moon is not tinted. Checked at 1280x720 and 1920x1080.

Stars twinkle at night in both looks. They fade in over dusk and out over dawn with the night strength
(none by day), so F6-F8 move them too. They sit at the back of the sky layer, under the sun, the
clouds, the board and the moon, so clouds pass in front of them, and the night tint covers them like
the rest of the scene (so they are fainter than the moon; drawing them after the tint would put them
over the clouds). About 100 at 1920x1080 (the count follows the window area), from a fixed seed, as
fractions of the window, above the HUD bar; mostly tiny, a few small, and a few big four-point
sparkles. Each star pulses smoothly with its own phase, speed and depth in real time (so they keep
twinkling while the clock is paused), and a few sparkle brighter now and then. Three moments of the
night sky, a few seconds apart (look A):

<img src="img/88-day-night/twinkle-strip.jpg" width="640">

Day is identical in both looks (the clear, untinted game). The glow is placed on each building's
sprite as a whole, not on its actual windows, and it also lights the sky behind a building; both are
things to refine only if the owner picks look B.

Cost at 1920x1080 on the dev machine, the whole `Game.draw()` of the board, 14 buildings (median of
a run; runs vary by about 1 ms, and the machine was busier than for the first numbers, so compare
only within this list): no prototype 1.7 ms, look A at night with stars 6.0 ms, look B at night
without stars 8.5 ms, look B at night with stars 10.4 ms, look B by day 4.3 ms (the sun only; the
glow and stars draw nothing by day).

## Try it

From the repo root:

    HIGHRISE_DAYNIGHT=b uv run python __main__.py

(`a` for look A; PowerShell: `$env:HIGHRISE_DAYNIGHT="b"; uv run python __main__.py`.)
`HIGHRISE_DAYNIGHT_SECONDS=120` sets the real seconds per day (default 120). On the game panel:
F6 pause or resume, F7 and F8 step the time back or forward by an eighth of a day, F9 switch the
look. It starts at dawn.

## Decision

None yet. Left for the owner: which look (or neither), and the issue's open questions: the length
of a day, whether it affects play, whether the time is saved, a settings toggle and how dark the
night may get, boosters glowing, whether to keep the sun and moon, tinting the UI, and which time of day the
screenshots and the README GIF show.

## Rejected alternatives

OpenGL shaders (driver risk, breaks pygamine's surface drawing, complicates the builds), and a
multiply-only tint (turns the sky green at dusk).

## Result

A throwaway prototype in `src/gameplay/day_night.py` (and `sky_bodies.py` for the sun and moon), hooked into the game panel between the world
and the HUD in `Game.add_world_objects`. Delete the two modules and that hook to remove it (the panel passes it the key events).
