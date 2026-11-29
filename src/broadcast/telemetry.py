"""One telemetry sample: the iRacing values the overlay reads, checked and typed.

Live reads (pyirsdk) and recordings (one JSON object of irsdk variables per line) both arrive as a mapping of
irsdk variable names to values; `frame_from_vars` is the one place that mapping is checked.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

MAX_CARS = 64

# The irsdk variables the overlay reads. The live recorder saves exactly these.
FRAME_VARS: tuple[str, ...] = (
    "SessionTick",
    "SessionTime",
    "SessionNum",
    "SessionState",
    "SessionFlags",
    "SessionTimeRemain",
    "PlayerCarIdx",
    "CarIdxLap",
    "CarIdxLapCompleted",
    "CarIdxLapDistPct",
    "CarIdxPosition",
    "CarIdxEstTime",
    "CarIdxOnPitRoad",
    "CarIdxTrackSurface",
    "CarIdxBestLapTime",
    "CarIdxLastLapTime",
)

# irsdk SessionState values.
STATE_RACING = 4
STATE_CHECKERED = 5

# irsdk SessionFlags bits.
FLAG_CHECKERED = 0x0001
FLAG_WHITE = 0x0002
FLAG_YELLOW = 0x0008
FLAG_YELLOW_WAVING = 0x0100
FLAG_CAUTION = 0x4000
FLAG_CAUTION_WAVING = 0x8000

SURFACE_NOT_IN_WORLD = -1


class BadDataError(ValueError):
    """Telemetry or session info that is missing, the wrong type, or out of range."""


@dataclass(frozen=True, slots=True)
class Car:
    """One car's state in a frame. Times are seconds; a lap time of 0 or less means none yet."""

    idx: int
    lap: int
    lap_completed: int
    lap_pct: float
    position: int
    est_time: float
    on_pit_road: bool
    in_world: bool
    best_lap: float
    last_lap: float

    @property
    def progress(self) -> float:
        """Laps run as one number (lap 3 at 40% is 3.4); negative when the car isn't on track."""
        if not self.in_world or self.lap < 0 or self.lap_pct < 0:
            return -1.0
        return self.lap + self.lap_pct


@dataclass(frozen=True, slots=True)
class Frame:
    """The session and every car at one moment. `cars[i].idx == i`."""

    tick: int
    session_time: float
    session_num: int
    session_state: int
    flags: int
    time_remain: float
    player_idx: int
    cars: tuple[Car, ...]

    def car(self, idx: int) -> Car | None:
        """The car with this CarIdx, or None when out of range."""
        if 0 <= idx < len(self.cars):
            return self.cars[idx]
        return None


def _number(values: Mapping[str, object], name: str) -> float:
    value = values.get(name)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise BadDataError(f"{name} is not a number: {value!r}")
    return float(value)


def _integer(values: Mapping[str, object], name: str) -> int:
    value = values.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        raise BadDataError(f"{name} is not an integer: {value!r}")
    return value


def _array(values: Mapping[str, object], name: str) -> Sequence[object]:
    value = values.get(name)
    if not isinstance(value, list | tuple) or len(value) < MAX_CARS:
        raise BadDataError(f"{name} is not a {MAX_CARS}-car array")
    return value


def _ints(values: Mapping[str, object], name: str) -> list[int]:
    out = [v for v in _array(values, name)[:MAX_CARS] if isinstance(v, int) and not isinstance(v, bool)]
    if len(out) != MAX_CARS:
        raise BadDataError(f"{name} holds a non-integer")
    return out


def _floats(values: Mapping[str, object], name: str) -> list[float]:
    raw = _array(values, name)[:MAX_CARS]
    out = [float(v) for v in raw if isinstance(v, int | float) and not isinstance(v, bool)]
    if len(out) != MAX_CARS:
        raise BadDataError(f"{name} holds a non-number")
    return out


def _bools(values: Mapping[str, object], name: str) -> list[bool]:
    out = [v for v in _array(values, name)[:MAX_CARS] if isinstance(v, bool)]
    if len(out) != MAX_CARS:
        raise BadDataError(f"{name} holds a non-boolean")
    return out


def _cars(values: Mapping[str, object]) -> tuple[Car, ...]:
    lap, done = _ints(values, "CarIdxLap"), _ints(values, "CarIdxLapCompleted")
    pct, pos = _floats(values, "CarIdxLapDistPct"), _ints(values, "CarIdxPosition")
    est, pit = _floats(values, "CarIdxEstTime"), _bools(values, "CarIdxOnPitRoad")
    surface = _ints(values, "CarIdxTrackSurface")
    best, last = _floats(values, "CarIdxBestLapTime"), _floats(values, "CarIdxLastLapTime")
    return tuple(
        Car(
            idx=i,
            lap=lap[i],
            lap_completed=done[i],
            lap_pct=pct[i],
            position=pos[i],
            est_time=est[i],
            on_pit_road=pit[i],
            in_world=surface[i] != SURFACE_NOT_IN_WORLD,
            best_lap=best[i],
            last_lap=last[i],
        )
        for i in range(MAX_CARS)
    )


def frame_from_vars(values: Mapping[str, object]) -> Frame:
    """Check and convert one sample of irsdk variables. Raises BadDataError when anything is missing or malformed."""
    if not isinstance(values, Mapping):
        raise BadDataError("a frame must be a mapping of irsdk variables")
    frame = Frame(
        tick=_integer(values, "SessionTick"),
        session_time=_number(values, "SessionTime"),
        session_num=_integer(values, "SessionNum"),
        session_state=_integer(values, "SessionState"),
        flags=_integer(values, "SessionFlags"),
        time_remain=_number(values, "SessionTimeRemain"),
        player_idx=_integer(values, "PlayerCarIdx"),
        cars=_cars(values),
    )
    if frame.session_time < 0:
        raise BadDataError(f"SessionTime is negative: {frame.session_time}")
    return frame
