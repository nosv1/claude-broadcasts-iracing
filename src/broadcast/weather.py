"""Weather for the tower footer, and popups when it changes enough to matter: rain starting or stopping, a wet race
declared, the track getting wetter or drying by two steps or more (held 30 s, so a passing shower doesn't flicker),
and the track temperature moving 3°C (about 5°F) from the last one shown.

For the first seconds of a session iRacing reports placeholder weather (Pocono 12-09: track 32.6°C for 5 s, then the
real 20.6°C, in qualifying and the race; DRE made the same wrong calls on joining), so nothing is read until the watch
has seen SETTLE_S of the session.
"""

from collections import deque
from dataclasses import replace
from typing import TYPE_CHECKING

from broadcast.popups import Popup

if TYPE_CHECKING:
    from broadcast.standings import Field
    from broadcast.telemetry import Weather

# irsdk TrackWetness, 0-7, in plain words: iRacing's own ("Lightly Wet", "Mostly Dry"...) read badly on stream (11-29).
WETNESS = {0: "", 1: "Dry", 2: "Damp", 3: "Damp", 4: "Wet", 5: "Wet", 6: "Very Wet", 7: "Soaked"}
RAIN_ON = 0.05
RAIN_OFF = 0.01
LEVEL_STEP = 2
LEVEL_HOLD_S = 30.0
TEMP_STEP_C = 3.0
SETTLE_S = 10.0
# The footer's rain arrow: how hard it rains now against three minutes ago. Tonight's steady rain (12-03) drifted about
# one point in four minutes; its one real dip was about 20 points.
TREND_EVERY_S = 10.0
TREND_SAMPLES = 19  # 180 s
TREND_MIN_SAMPLES = 7  # no arrow from less than a minute of history
TREND_ON = 0.05
TREND_OFF = 0.03
ARROWS = {-1: " ↓", 0: "", 1: " ↑"}


def temperature(celsius: float, *, metric: bool) -> str:
    """22°C or 72°F, following iRacing's own unit setting."""
    return f"{celsius:.0f}°C" if metric else f"{celsius * 9 / 5 + 32:.0f}°F"


def weather_text(weather: Weather, rain_trend: int = 0) -> str:
    """The footer: "Dry · Track 22°C", or the wetness and rain when it isn't dry (title case, like the header). A wet
    declaration has its own popup; in the footer it made the line too long for the tower (12-03). `rain_trend`: 1 when
    the rain is getting heavier, -1 lighter."""
    if not 0 <= weather.wetness <= 7:
        raise ValueError(f"track wetness {weather.wetness} is outside 0..7")
    if rain_trend not in ARROWS:
        raise ValueError(f"rain trend {rain_trend} is not -1, 0 or 1")
    raining = weather.precipitation >= RAIN_ON
    if weather.wetness <= 2 and not raining:
        return f"{WETNESS[weather.wetness] or 'Dry'} · Track {temperature(weather.track_c, metric=weather.metric)}"
    wetness = WETNESS[weather.wetness] or "Wet"
    if not raining:
        return wetness
    return f"{wetness} · Rain {min(weather.precipitation, 1.0):.0%}{ARROWS[rain_trend]}"


class RainTrend:
    """Whether the rain is getting heavier (1), lighter (-1) or neither (0) over the last three minutes."""

    def __init__(self) -> None:
        self._samples: deque[float] = deque(maxlen=TREND_SAMPLES)
        self._sampled_at = -1e9
        self._trend = 0

    def update(self, now: float, precipitation: float) -> int:
        """The trend now. It starts at a five-point change and ends under three, so the arrow doesn't flicker."""
        if now < self._sampled_at:
            raise ValueError(f"time ran backwards: {now} after {self._sampled_at}")
        if now - self._sampled_at < TREND_EVERY_S:
            return self._trend
        self._sampled_at = now
        self._samples.append(precipitation)
        if len(self._samples) < TREND_MIN_SAMPLES:
            return self._trend
        change = precipitation - self._samples[0]
        way = 1 if change > 0 else -1
        needed = TREND_OFF if way == self._trend else TREND_ON
        self._trend = way if abs(change) >= needed else 0
        return self._trend


class WeatherWatch:
    """Edges in the weather during a race. The first frame after SETTLE_S only sets the baseline."""

    def __init__(self) -> None:
        self._raining: bool | None = None
        self._declared: bool | None = None
        self._level: int | None = None
        self._pending_since: float | None = None
        self._temp_c: float | None = None  # the track temperature last shown
        self._first_seen: float | None = None  # session time of the first frame this watch saw

    def update(self, field: Field) -> list[Popup]:
        """Popups for rain, a wet declaration, and a lasting change in wetness."""
        if not field.race:
            return []
        weather, now = field.frame.weather, field.frame.session_time
        self._first_seen = now if self._first_seen is None else self._first_seen
        if now - self._first_seen < SETTLE_S:
            return []
        out: list[Popup] = []
        raining = weather.precipitation >= RAIN_ON or (bool(self._raining) and weather.precipitation > RAIN_OFF)
        if self._raining is not None and raining != self._raining:
            words = ("RAIN", "Rain starting") if raining else ("RAIN STOPPED", "The rain has stopped")
            out.append(_popup(field, words, 55))
        self._raining = raining
        if self._declared is False and weather.declared_wet:
            out.append(_popup(field, ("WET RACE", "Track declared wet"), 70))
        self._declared = weather.declared_wet
        out += self._level_change(field, weather.wetness, now)
        out += self._temp_change(field)
        return out

    def _level_change(self, field: Field, level: int, now: float) -> list[Popup]:
        if self._level is None:
            self._level = level
            return []
        if abs(level - self._level) < LEVEL_STEP:
            self._pending_since = None
            return []
        self._pending_since = now if self._pending_since is None else self._pending_since
        if now - self._pending_since < LEVEL_HOLD_S:
            return []
        wetter = level > self._level
        self._level, self._pending_since = level, None
        words = ("TRACK GETTING WETTER", WETNESS[level] or "Wetter") if wetter else ("TRACK DRYING", WETNESS[level] or "Drier")
        return [_popup(field, words, 50)]

    def _temp_change(self, field: Field) -> list[Popup]:
        weather = field.frame.weather
        if self._temp_c is None or not -40 <= weather.track_c <= 90:
            self._temp_c = weather.track_c if -40 <= weather.track_c <= 90 else self._temp_c
            return []
        delta = weather.track_c - self._temp_c
        if abs(delta) < TEMP_STEP_C:
            return []
        self._temp_c = weather.track_c
        title = f"Track {temperature(weather.track_c, metric=weather.metric)}"
        popup = _popup(field, ("TRACK TEMP", title), 30)
        return [replace(popup, detail=f"{_temp_delta(delta, metric=weather.metric)} · {weather_text(weather)}")]


def _temp_delta(delta_c: float, *, metric: bool) -> str:
    """+3°C, or -5°F."""
    shown = delta_c if metric else delta_c * 9 / 5
    return f"{shown:+.0f}°{'C' if metric else 'F'}"


def _popup(field: Field, words: tuple[str, str], priority: int) -> Popup:
    tag, title = words
    return Popup(key=f"weather:{tag}", kind="weather", priority=priority, tag=tag, title=title,
                 detail=weather_text(field.frame.weather), line=f"{title}.", created=field.frame.session_time,
                 max_wait=20.0)
