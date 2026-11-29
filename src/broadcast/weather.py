"""Weather for the tower footer, and popups when it changes enough to matter: rain starting or stopping, a wet race
declared, the track getting wetter or drying by two steps or more (held 30 s, so a passing shower doesn't flicker).
"""

from typing import TYPE_CHECKING

from broadcast.popups import Popup

if TYPE_CHECKING:
    from broadcast.standings import Field
    from broadcast.telemetry import Weather

# irsdk TrackWetness, 0-7.
WETNESS = {0: "", 1: "Dry", 2: "Mostly dry", 3: "Damp", 4: "Lightly wet", 5: "Wet", 6: "Very wet", 7: "Soaked"}
RAIN_ON = 0.05
RAIN_OFF = 0.01
LEVEL_STEP = 2
LEVEL_HOLD_S = 30.0


def temperature(celsius: float, *, metric: bool) -> str:
    """22°C or 72°F, following iRacing's own unit setting."""
    return f"{celsius:.0f}°C" if metric else f"{celsius * 9 / 5 + 32:.0f}°F"


def weather_text(weather: Weather) -> str:
    """The footer: "Dry · track 22°C", or the wetness and rain when it isn't dry."""
    if not 0 <= weather.wetness <= 7:
        raise ValueError(f"track wetness {weather.wetness} is outside 0..7")
    raining = weather.precipitation >= RAIN_ON
    if weather.wetness <= 2 and not raining:
        return f"{WETNESS[weather.wetness] or 'Dry'} · track {temperature(weather.track_c, metric=weather.metric)}"
    parts = [WETNESS[weather.wetness] or "Wet"]
    if raining:
        parts.append("rain")
    if weather.declared_wet:
        parts.append("declared wet")
    return " · ".join(parts)


class WeatherWatch:
    """Edges in the weather during a race. The first frame only sets the baseline."""

    def __init__(self) -> None:
        self._raining: bool | None = None
        self._declared: bool | None = None
        self._level: int | None = None
        self._pending_since: float | None = None

    def update(self, field: Field) -> list[Popup]:
        """Popups for rain, a wet declaration, and a lasting change in wetness."""
        if not field.race:
            return []
        weather, now = field.frame.weather, field.frame.session_time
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


def _popup(field: Field, words: tuple[str, str], priority: int) -> Popup:
    tag, title = words
    return Popup(key=f"weather:{tag}", kind="weather", priority=priority, tag=tag, title=title,
                 detail=weather_text(field.frame.weather), line=f"{title}.", created=field.frame.session_time,
                 max_wait=20.0)
