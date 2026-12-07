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
opacity (a multiply turned the cyan sky green at dusk). Look B makes a lit city at night, in two
parts. The ground gets a soft warm pool of light around every building's base: a cached isometric
ellipse in a light map (a darker ambient color plus the pools, drawn at a quarter of the
resolution, scaled up and multiplied onto the scene), moved a little toward the side with the
windows, kept to the board's tiles and flattened under every building's body, so the sky and the
walls get none. The windows light up: the dark pane pixels of the window pieces (the pack's one
pane color in every material; doors and gates have the same color but reach the foot of the floor
piece, so they are left out) are found once per sprite, at the offsets the sprite is composed at,
and drawn warm yellow after the tint, so they are bright like the moon, and cut out wherever a
building in front covers them. The sell dust is drawn after them, so it is over the windows (and
untinted by the night). About one pane in five is dark, picked from a seed per building (the
order buildings appear in), so it never flickers. Both fade in with the window glow over dusk. A
building with no window (levels 1 and 3, a door or a gate only) gets only its ground light, and
boosters get nothing.

Look A is the tint only. Look B is the tint plus lit windows and ground light. All pictures are real captures of
the same seeded 6x6 board at 1920x1080 (`scripts/capture_day_night.py`).

<table>
<tr><th></th><th>A: tint only</th><th>B: tint plus lit windows and ground light</th></tr>
<tr><td>Dawn</td><td><img src="img/88-day-night/dawn-tint.jpg" width="400"></td><td><img src="img/88-day-night/dawn-tint-glow.jpg" width="400"></td></tr>
<tr><td>Morning (sun partway up)</td><td><img src="img/88-day-night/morning-tint.jpg" width="400"></td><td><img src="img/88-day-night/morning-tint-glow.jpg" width="400"></td></tr>
<tr><td>Day</td><td><img src="img/88-day-night/day-tint.jpg" width="400"></td><td><img src="img/88-day-night/day-tint-glow.jpg" width="400"></td></tr>
<tr><td>Golden hour (sun low, warm light)</td><td><img src="img/88-day-night/golden-tint.jpg" width="400"></td><td><img src="img/88-day-night/golden-tint-glow.jpg" width="400"></td></tr>
<tr><td>Sunset (sun at the horizon)</td><td><img src="img/88-day-night/dusk-tint.jpg" width="400"></td><td><img src="img/88-day-night/dusk-tint-glow.jpg" width="400"></td></tr>
<tr><td>Night (moon at the top)</td><td><img src="img/88-day-night/night-tint.jpg" width="400"></td><td><img src="img/88-day-night/night-tint-glow.jpg" width="400"></td></tr>
<tr><td>Late night (moon partway down)</td><td><img src="img/88-day-night/late-night-tint.jpg" width="400"></td><td><img src="img/88-day-night/late-night-tint-glow.jpg" width="400"></td></tr>
</table>

The light warms along with the sun, whose color and size follow its height. The key times (time
of day, 0 = midnight, 0.5 = noon; the tint is an overlay color and opacity, the sky its own color):
clear from 0.40 to 0.60; a light golden tint in the afternoon (0.63); amber (0.67); a clearly warm
orange at golden hour (0.71); orange-red, the strongest, at sunset (0.75, the sun touching the
horizon); then pink and purple twilight (0.79 to 0.83) into the dark navy night. The morning
mirrors it, softer and pinker: rose at sunrise (0.25), early golden (0.29), clear by 0.40. The
tint is not computed from the sun's warmth (that would tie the two modules together): the keys are
tuned against it, and a test checks that the light and the sun only rise together toward sunset
and that the light is strongest exactly when the sun touches the horizon. Everything between keys
uses the same smoothstep, so nothing steps. The board's tint is toned down at golden hour and
sunset (opacity 0.24 and 0.30) so it stays cheerful and readable. The sky has its own keys and is a
vertical gradient, described below; the clouds are under the tint, so they warm with the board.

The sky is a gradient from a zenith color (the top of the screen) to a horizon color (the sun's
horizon line, 0.46 of the authored height, and everything below it), eased with a smoothstep. The
keys (the colors as they show; times as above): by day both are the base sky and nothing is painted;
golden hour (0.68) a softly warmed blue above a pale peach horizon; sunset (0.75) purple-blue above
an orange-pink horizon; twilight (0.79 to 0.89) navy above purple; deep night very dark blue, the
horizon a touch lighter; dawn mirrors it, softer and pinker (a blue-lilac zenith over a rose and
peach horizon). The horizon stays paler than the sun, so the orange sun stands out (a test checks
the sun's distance from the sky behind it, at least 70 in RGB, from 0.62 to 0.75 and at sunrise).
The gradient is painted under the overlay, with the overlay worked out of the paint, so each end
shows as its key says. It is a few hundred band fills a frame (bands 2 px high, under a color level
apart, no per-pixel work and no scaling) and moves continuously with the clock. The first version
painted one flat color over the whole sky (see the rejected alternatives).

The night sky is very dark blue, close to black (about #0A0F24 in look A, darker in look B), while
the board keeps its gentler navy tint so buildings stay readable: the sky has its own color curve,
painted under the overlay with the overlay worked out of it, so it shows the base sky by day and the
dark blue at deep night, and blends through dusk and dawn with the same night strength curve as the
stars. The clouds fade out with that curve too (fully visible by day, gone at deep night, back over
dawn); every cloud's opacity is set from the clock each frame, so clouds spawned in the dark are
faded too.

A sun and a moon, drawn in code (no assets), cross the sky in both looks: the sun from the left edge at
dawn to the right edge at dusk, the moon the same from dusk to dawn, both driven by the same time of
day. The sun sits in the sky layer, under the clouds and the board, so the tint covers it. The moon
is drawn after the tint and the light map (the owner wanted it bright), so it is over the board
layer but under the HUD. The board is drawn at fixed pixels of the authored 1920x1080 layout (it is
not scaled or centered with the canvas), so the arc runs across the canvas, and up and down in
pixels of the authored 1080 layout, with its top over the authored middle where the board is: on a
taller or wider canvas (16:10, 4:3, 21:9) the moon does not cross the buildings. The moon's path is the sun's raised
by 50 px of the authored layout (see "Moon raised" below). Tests check that the moon's disc never touches a building, selected or not, and
that its whole glow never touches an unselected one, on any tile of the biggest board at 1920x1080, 1920x1200,
1920x1440, 2304x1080, 2560x1080 and 2560x1440 (the last few pixels, 6 at most, of the glow's faintest edge may still touch a selected
modern tower on the back corner tile). The sun is a flat disc with a soft glow, warmer, orange and larger
near the horizon (its color, glow size and glow strength blend smoothly between six cached
surfaces, so nothing steps); the moon is a pale disc with a few craters and a bluish glow. The moon is not tinted.

Stars twinkle at night in both looks. They fade in over dusk and out over dawn with the night strength
(none by day), so F7 and F8 move them too (F6 pauses). They are drawn right after the sky color, under the sun, the
board and the moon, and the night tint covers them like the rest of the scene. On the dark sky that
reads well, so they are not drawn after the tint (that would put them over the board). About 100 at
1920x1080 (the count follows the canvas width only; the height used is the authored one), from a fixed seed,
placed across the canvas width and in the authored height, above the HUD bar; mostly tiny, a few small, and a few big four-point sparkles. Each star pulses smoothly
with its own phase, speed and depth in real time (so they keep twinkling while the clock is paused),
and a few sparkle brighter now and then. Three moments of the night sky, 0, 1.5 and 3 seconds after
the start (look A):

<img src="img/88-day-night/twinkle-strip.jpg" width="640">

Day is identical in both looks (the clear, untinted game). A close-up of a few buildings at night
in look B (full resolution, enlarged):

<img src="img/88-day-night/closeup-night-glow.jpg" width="640">

Cost at 1920x1080 on the dev machine, the whole `Game.draw()` of the board, 14 buildings (the best
of three interleaved medians, with a 2 second rest before each, because a laptop slows under a long
load): no prototype 1.9 ms, look A at night with stars 6.0 ms, look B at night without stars 9.9 ms,
look B at night with stars 10.1 ms, look B by day 1.9 ms (the lights draw nothing by day), look A at
sunset 7.6 ms and at golden hour 6.8 ms (the gradient itself is about 0.6 ms; the full-screen
tint is most of the rest).

## Moon raised

**Date:** 2026-12-07 · **Decided by:** the owner, from a before and after comparison.

At the top of its path the moon's glow touched the spire of a level 11 tower on the back corner
tile (row 1, column 1). The moon's whole path now goes 50 px up (`MOON_RAISE` in
`sky_bodies.py`; same shape and timing; the sun's path is unchanged, because the sky gradient,
`SkyFill` and several tests use it). The worst moment (progress 0.49, level 11 modern towers on
the back-left tiles), before and after:

<img src="img/88-moon-raised.png" width="640">

Measured at 1920x1080 with the glow as a full circle (radius 95) and unselected towers: before,
up to 515 px of the glow overlap a tower (798 px with a selected tower, lifted 10 px); raised by 40 px, 6 px;
by 50 px, 0. Selected towers still touch at most 6 px of the glow's faintest outer edge, on
the modern tower of the back corner tile (3 px on the wider canvases); that is accepted, since the glow is
almost transparent there. The disc misses every tower either way. At the peak the glow's top is cut off
by about 5 px at the top of the screen; also accepted.

Rejected: keeping the path (the glow touches the spires), and 60 px (the glow clears even selected
towers, but more of it is cut off at the top of the screen).

The pictures of the night above (`night-*`, `late-night-*` and `twinkle-strip`, and perhaps
`closeup-night-glow`) were made with the old moon path; they are not regenerated.

## Try it

From the repo root:

    HIGHRISE_DAYNIGHT=b uv run python __main__.py

(`a` for look A; PowerShell: `$env:HIGHRISE_DAYNIGHT="b"; uv run python __main__.py`.)
`HIGHRISE_DAYNIGHT_SECONDS=240` sets the real seconds per day (default 240, four minutes). On the game panel:
F6 pause or resume, F7 and F8 step the time back or forward by an eighth of a day, F9 switch the
look. It starts at dawn. To see the moon at its top over the tallest towers, press F6 (pause), then F8 six times (dawn plus six eighths is midnight), and build or merge to level 11.

## Decision

None yet. Left for the owner: which look (or neither), and the issue's open questions: the length
of a day, whether it affects play, whether the time is saved, a settings toggle and how dark the
night may get, boosters glowing, whether to keep the sun and moon, tinting the UI, and which time of day the
screenshots and the README GIF show.

## Rejected alternatives

OpenGL shaders (driver risk, breaks pygamine's surface drawing, complicates the builds), and a
multiply-only tint (turns the sky green at dusk).

The first look B: a round warm blob centered on every building's whole sprite, added to the light
map. It washed the walls pale pink, lit the sky behind each building and did not read as windows,
so it was replaced by the lit panes and the ground pools above:

<img src="img/88-day-night/rejected-blob-night.jpg" width="480">

The first sky of golden hour and sunset: one flat color over the whole sky (orange, then brick red).
It was heavy, and the orange sun disappeared into it, so the sky became a gradient:

<table>
<tr>
<td><img src="img/88-day-night/rejected-flat-golden.jpg" width="400"><br>Flat sky, golden hour</td>
<td><img src="img/88-day-night/rejected-flat-sunset.jpg" width="400"><br>Flat sky, sunset</td>
</tr>
</table>

## Result

A throwaway prototype in `src/gameplay/day_night.py` (and `sky_bodies.py` for the sun and moon, `stars.py`, and `lit_city.py` for look B's lights; `sprites.window_panes` finds the panes), hooked into the game panel between the world
and the HUD in `Game.add_world_objects`. Delete the two modules and that hook to remove it (the panel passes it the key events).
