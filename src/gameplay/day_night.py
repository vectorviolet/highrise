"""Day and night cycle PROTOTYPE (issue #88): a time of day drives a color curve that
tints the board (sky, clouds, tiles, buildings; never the HUD) and, in look B, lights windows.

Dev only and off by default. Switched on by the environment (see `from_env`):

    HIGHRISE_DAYNIGHT=a   tint only (look A)
    HIGHRISE_DAYNIGHT=b   tint plus window glow at night (look B)
    HIGHRISE_DAYNIGHT_SECONDS=240   real seconds per full day (default 240)

Keys while it is on, on the game panel: F6 pause or resume, F7 and F8 step the time back or
forward by an eighth of a day, F9 switch between the looks. Nothing here is saved or has any
effect on play. Throw it away or extend it once the owner has picked a look.
"""

import math
from collections.abc import Callable, Mapping, Sequence

import pygame

from gameplay.lit_city import CityLights, LitBuilding

ENV_LOOK = "HIGHRISE_DAYNIGHT"
ENV_SECONDS = "HIGHRISE_DAYNIGHT_SECONDS"
DEFAULT_DAY_SECONDS = 240.0
LOOKS = ("a", "b")
# Time of day is a fraction of a day: 0 is midnight, 0.25 dawn, 0.5 noon, 0.75 dusk.
START_TIME = 0.25
STEP = 1 / 8
# The clock only advances while the board is drawn: after a menu, the time spent away is dropped
# (a frame never moves it by more than this).
MAX_STEP_MS = 100

Color = tuple[int, int, int]

# (time, overlay color, overlay strength 0..1, window glow 0..1). The overlay is laid over the
# scene with that opacity, so the sky keeps a sane hue (a multiply turns cyan green at dusk).
# The curve wraps around: the last key (1.0) repeats the first. Gentle on purpose: buildings
# stay readable at night. The light warms along with the sun (whose color and size follow its
# height, see sky_bodies.sun_warmth): clear from 0.40 to 0.60, light golden in the afternoon
# (0.63), amber (0.67), a clearly warm orange (0.71) and orange-red at its strongest when the sun
# touches the horizon (0.75), then pink-purple twilight into the dark navy night. The morning
# mirrors it, softer and pinker: rose at sunrise (0.25), early golden (0.29), clear by 0.40.
KEYS: tuple[tuple[float, Color, float, float], ...] = (
    (0.00, (20, 30, 72), 0.50, 1.0),  # midnight: dark navy
    (0.20, (25, 35, 80), 0.45, 0.8),
    (0.25, (255, 160, 150), 0.25, 0.3),  # sunrise: rose and peach
    (0.29, (255, 195, 140), 0.15, 0.1),  # early morning: golden
    (0.34, (255, 230, 195), 0.06, 0.0),
    (0.40, (255, 255, 255), 0.0, 0.0),  # day: clear
    (0.60, (255, 255, 255), 0.0, 0.0),
    (0.63, (255, 232, 185), 0.08, 0.0),  # afternoon: light golden
    (0.67, (255, 205, 120), 0.14, 0.0),  # amber
    (0.71, (255, 160, 80), 0.24, 0.05),  # golden hour: warm orange
    (0.75, (255, 95, 50), 0.30, 0.4),  # sunset: orange-red, the strongest
    (0.79, (150, 60, 120), 0.32, 0.7),  # twilight: pink and purple
    (0.83, (60, 40, 110), 0.40, 0.9),
    (1.00, (20, 30, 72), 0.50, 1.0),
)
# The sky's own colors, as they show (after the overlay): (time, zenith, horizon, weight). The sky
# is a vertical gradient from the zenith (the top of the screen) to the horizon (the sun's
# horizon line, and everything below it); the weight is how far the sky is these colors instead
# of the base sky color (0 = the plain base sky, not painted at all). Golden hour: a softly warmed
# blue above a pale peach horizon; sunset: purple-blue above an orange-pink horizon; twilight:
# navy above purple; night: very dark blue, the horizon a touch lighter. The morning mirrors it,
# softer and pinker. The horizon stays paler than the sun, so the orange sun stands out.
SKY_KEYS: tuple[tuple[float, Color, Color, float], ...] = (
    (0.00, (10, 15, 36), (18, 26, 58), 1.0),  # deep night (the zenith is NIGHT_SKY)
    (0.20, (12, 18, 44), (30, 34, 74), 1.0),
    (0.25, (125, 175, 225), (248, 178, 175), 1.0),  # sunrise: rose horizon
    (0.29, (105, 198, 236), (252, 208, 170), 1.0),  # peach
    (0.34, (85, 208, 236), (190, 225, 230), 0.5),
    (0.40, (72, 218, 233), (72, 218, 233), 0.0),  # day: the base sky
    (0.60, (72, 218, 233), (72, 218, 233), 0.0),
    (0.64, (75, 208, 234), (245, 222, 175), 0.6),
    (0.68, (95, 190, 228), (255, 214, 170), 1.0),  # golden hour: soft blue over peach
    (0.72, (110, 155, 210), (250, 182, 160), 1.0),
    (
        0.75,
        (92, 100, 178),
        (240, 150, 148),
        1.0,
    ),  # sunset: purple-blue over orange-pink
    (0.79, (52, 48, 108), (140, 76, 132), 1.0),  # twilight: navy over purple
    (0.83, (22, 28, 70), (82, 52, 112), 1.0),
    (0.89, (12, 18, 48), (38, 36, 80), 1.0),
    (1.00, (10, 15, 36), (18, 26, 58), 1.0),
)
# Look B multiplies a darker ambient light map on top; its window lights bring the windows back.
AMBIENT_DARKEN = 0.45
LIGHT_MAP_SCALE = 4  # the light map is this much smaller than the scene
# The night strength (see `night_at`) starts at this window glow and is full at the second.
NIGHT_FADE_START = 0.3
NIGHT_FADE_FULL = 0.9
# The sky at the deepest night, as it shows after the night overlay (look A): very dark blue.
NIGHT_SKY: Color = (10, 15, 36)


def _lerp(a: float, b: float, amount: float) -> float:
    return a + (b - a) * amount


def _smooth(amount: float) -> float:
    return amount * amount * (3 - 2 * amount)


def _blend(a: Color, b: Color, amount: float) -> Color:
    return (
        round(_lerp(a[0], b[0], amount)),
        round(_lerp(a[1], b[1], amount)),
        round(_lerp(a[2], b[2], amount)),
    )


def _segment(time: float, keys: Sequence[tuple] = KEYS) -> tuple[int, float]:
    """The key before `time` (wrapped into [0, 1)) and how far it is toward the next one."""
    time %= 1.0
    for index in range(len(keys) - 1):
        start, end = keys[index][0], keys[index + 1][0]
        if start <= time <= end:
            return index, (time - start) / (end - start)
    raise AssertionError("the keys cover 0..1")


def overlay_at(time: float) -> tuple[Color, float]:
    """The overlay color and its opacity (0..1) at `time` of day."""
    index, amount = _segment(time)
    smooth = _smooth(amount)
    return (
        _blend(KEYS[index][1], KEYS[index + 1][1], smooth),
        _lerp(KEYS[index][2], KEYS[index + 1][2], smooth),
    )


def glow_at(time: float) -> float:
    """How strongly windows glow at `time` of day (0 by day, 1 at night)."""
    index, amount = _segment(time)
    return _lerp(KEYS[index][3], KEYS[index + 1][3], _smooth(amount))


def ambient_at(time: float) -> Color:
    """Look B's base of the light map: white by day, darker and bluer the stronger the glow."""
    glow = glow_at(time)
    level = 255 * (1 - AMBIENT_DARKEN * glow)
    return (
        round(level * (1 - 0.1 * glow)),
        round(level * (1 - 0.05 * glow)),
        round(min(255, level * (1 + 0.1 * glow))),
    )


def night_at(time: float) -> float:
    """How night it is (0..1): 0 by day, rising over dusk, 1 at deep night, falling over dawn.
    The stars, the sky color and the clouds share this curve."""
    amount = (glow_at(time) - NIGHT_FADE_START) / (NIGHT_FADE_FULL - NIGHT_FADE_START)
    return min(1.0, max(0.0, amount))


def cloud_alpha_at(time: float) -> float:
    """The clouds' opacity (0..1): fully visible by day, gone at deep night."""
    return 1 - night_at(time)


def sky_weight_at(time: float) -> float:
    """How far the sky is painted its own colors instead of the base sky (0 = not painted)."""
    index, amount = _segment(time, SKY_KEYS)
    return _lerp(SKY_KEYS[index][3], SKY_KEYS[index + 1][3], _smooth(amount))


def sky_shown_at(time: float, base: Color) -> tuple[Color, Color]:
    """The sky's (zenith, horizon) colors wanted at `time` of day, as they should show (after
    the overlay): the base sky by day, softly warmed blue over peach at golden hour, purple-blue
    over orange-pink at sunset, navy over purple at twilight, very dark blue at night."""
    index, amount = _segment(time, SKY_KEYS)
    weight = sky_weight_at(time)
    smooth = _smooth(amount)
    zenith = _blend(SKY_KEYS[index][1], SKY_KEYS[index + 1][1], smooth)
    horizon = _blend(SKY_KEYS[index][2], SKY_KEYS[index + 1][2], smooth)
    return _blend(base, zenith, weight), _blend(base, horizon, weight)


def sky_paint_at(time: float, base: Color) -> tuple[Color, Color]:
    """The (zenith, horizon) colors to paint under the overlay, so that the sky shows
    `sky_shown_at` (the overlay's own color and opacity are worked out of the paint, which is
    why the night sky can be near black and the sunset horizon orange although the same overlay
    covers the board)."""
    color, strength = overlay_at(time)

    def paint(shown: Color) -> Color:
        channels = [
            round(min(255, max(0, (shown[i] - color[i] * strength) / (1 - strength))))
            for i in range(3)
        ]
        return (channels[0], channels[1], channels[2])

    zenith, horizon = sky_shown_at(time, base)
    return paint(zenith), paint(horizon)


def sky_ease(fraction: float) -> float:
    """How far down the sky, from the zenith (0) to the horizon line (1), the color has moved
    from the zenith's to the horizon's: a smoothstep, so both ends are calm."""
    return _smooth(min(1.0, max(0.0, fraction)))


def parse_env(environ: Mapping[str, str]) -> tuple[str, float] | None:
    """(look, seconds per day) from the environment, None when the prototype is off.
    A wrong value is an error, not a silent default."""
    look = environ.get(ENV_LOOK, "").strip().lower()
    if look in ("", "off", "0"):
        return None
    if look not in LOOKS:
        raise ValueError(f"{ENV_LOOK} must be 'a' or 'b' (or unset), not {look!r}")
    raw = environ.get(ENV_SECONDS, "").strip()
    try:
        seconds = float(raw) if raw else DEFAULT_DAY_SECONDS
    except ValueError:
        raise ValueError(f"{ENV_SECONDS} must be a number, not {raw!r}") from None
    if not math.isfinite(seconds) or not seconds > 0:
        raise ValueError(
            f"{ENV_SECONDS} must be a positive, finite number, not {raw!r}"
        )
    return look, seconds


class DayNight:
    """The clock and the drawing. A panel draws it (`draw`) over the world, under the HUD."""

    def __init__(
        self,
        look: str,
        day_seconds: float,
        buildings: Sequence[LitBuilding],
        ground: Callable[[], list[list[tuple[float, float]]]] | None = None,
    ) -> None:
        assert look in LOOKS
        self.look = look
        self.day_seconds = day_seconds
        self.buildings = buildings
        self.city = CityLights(buildings, ground)
        self.time = START_TIME
        self.paused = False
        self._last_ms: int | None = None
        self._overlay: pygame.Surface | None = None
        self._light_map: pygame.Surface | None = None
        self._lights: pygame.Surface | None = None
        self._full: pygame.Surface | None = None

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str],
        buildings: Sequence[LitBuilding],
        ground: Callable[[], list[list[tuple[float, float]]]] | None = None,
    ) -> "DayNight | None":
        parsed = parse_env(environ)
        return None if parsed is None else cls(parsed[0], parsed[1], buildings, ground)

    def handle_event(
        self, event: pygame.event.Event, mouse_position: object = None
    ) -> None:
        """Called by the panel (its objects get every event and the mouse position)."""
        if event.type != pygame.KEYUP:
            return
        if event.key == pygame.K_F6:
            self.paused = not self.paused
        elif event.key == pygame.K_F7:
            self.time = (self.time - STEP) % 1.0
        elif event.key == pygame.K_F8:
            self.time = (self.time + STEP) % 1.0
        elif event.key == pygame.K_F9:
            self.look = LOOKS[(LOOKS.index(self.look) + 1) % len(LOOKS)]

    def advance(self, now_ms: int) -> None:
        """Moves the clock by the real time since the last call (nothing while paused, at most
        MAX_STEP_MS at once). Calling it again with the same time changes nothing."""
        if self._last_ms is not None and not self.paused:
            step_ms = min(max(now_ms - self._last_ms, 0), MAX_STEP_MS)
            self.time = (self.time + step_ms / 1000 / self.day_seconds) % 1
        self._last_ms = now_ms

    def draw(self, surface: pygame.Surface) -> None:
        self.advance(pygame.time.get_ticks())
        self._draw_overlay(surface)
        if self.look == "b":
            self._draw_lit(surface)

    def draw_windows(self, surface: pygame.Surface) -> None:
        """Look B's lit windows: bright, drawn after the dark (the `LitWindows` panel object
        draws them after this one, so effects the panel draws after them, like the sell dust,
        are over them)."""
        glow = glow_at(self.time)
        if self.look == "b" and glow > 0:
            self.city.draw_windows(surface, glow)

    def _draw_overlay(self, surface: pygame.Surface) -> None:
        color, strength = overlay_at(self.time)
        if strength <= 0:
            return
        if self._overlay is None or self._overlay.get_size() != surface.get_size():
            self._overlay = pygame.Surface(surface.get_size())
        self._overlay.fill(color)
        self._overlay.set_alpha(round(strength * 255))
        surface.blit(self._overlay, (0, 0))

    def _draw_lit(self, surface: pygame.Surface) -> None:
        glow = glow_at(self.time)
        if glow <= 0:
            return  # by day the ambient is white and no window glows: nothing to draw
        size = surface.get_size()
        small = (size[0] // LIGHT_MAP_SCALE, size[1] // LIGHT_MAP_SCALE)
        if self._light_map is None or self._light_map.get_size() != small:
            self._light_map = pygame.Surface(small)
            self._lights = pygame.Surface(small)
        if self._full is None or self._full.get_size() != size:
            self._full = pygame.Surface(size)
        assert self._full is not None and self._lights is not None
        # The ground light is added at full strength, then scaled by the glow in 256 steps (so
        # it fades in smoothly over dusk), then added to the ambient light.
        self._lights.fill((0, 0, 0))
        self.city.draw_ground(self._lights, LIGHT_MAP_SCALE)
        level = round(255 * glow)
        self._lights.fill((level, level, level), special_flags=pygame.BLEND_MULT)
        ambient = ambient_at(self.time)
        self._light_map.fill(ambient)
        self._light_map.blit(self._lights, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        pygame.transform.smoothscale(self._light_map, size, self._full)
        self.city.flatten_bodies(self._full, ambient)
        surface.blit(self._full, (0, 0), special_flags=pygame.BLEND_MULT)


class LitWindows:
    """A panel object drawn right after the `DayNight` one: look B's lit windows."""

    def __init__(self, day_night: DayNight) -> None:
        self.day_night = day_night

    def draw(self, surface: pygame.Surface) -> None:
        self.day_night.draw_windows(surface)
