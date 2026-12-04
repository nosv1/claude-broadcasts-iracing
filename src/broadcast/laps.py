"""Lap times that pop up beside the tower when a car finishes a lap (Chris, 12-03).

Purple: the fastest lap of anyone in the class this session. Green: the driver's best of this stint. Yellow: slower
than that. Plain: nothing fair to compare with (lap 1, a pit or caution lap, the first full lap of a stint).
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from broadcast.telemetry import SURFACE_IN_PIT_STALL

if TYPE_CHECKING:
    from broadcast.standings import Field, Standing
    from broadcast.telemetry import Car

SHOW_S = 8.0
# iRacing posts a lap time 1.0 to 2.2 s after the car crosses the line (12-03 recording).
WAIT_S = 5.0
SAME_S = 0.0005


@dataclass(frozen=True, slots=True)
class LapTime:
    """A finished lap: its time, and purple, green, yellow or plain."""

    seconds: float
    kind: str


@dataclass(slots=True)
class _Run:
    """One car. `dirty`: the lap in progress can't be compared. `crossed`: when it finished a lap whose time hasn't
    arrived yet, and `crossed_dirty` is that lap's `dirty`. `best` is the stint's best lap."""

    completed: int
    last: float
    dirty: bool = True
    crossed: float | None = None
    crossed_dirty: bool = True
    best: float | None = None


class LapWatch:
    """Each car's newest lap time and its colour. A stint ends when the car stops in its pit stall."""

    def __init__(self) -> None:
        self._runs: dict[int, _Run] = {}
        self._shown: dict[int, tuple[float, LapTime]] = {}  # CarIdx -> (when it appeared, the lap)

    def recent(self, now: float) -> dict[int, LapTime]:
        """The lap times to show now, by CarIdx."""
        return {idx: lap for idx, (at, lap) in self._shown.items() if 0 <= now - at <= SHOW_S}

    def update(self, field: Field) -> None:
        """Follow every car over the line, and colour each lap time as it arrives."""
        for group in field.classes.values():
            for car in (row.car for row in group):
                run = self._runs.get(car.idx)
                if run is None:
                    self._runs[car.idx] = _Run(completed=car.lap_completed, last=car.last_lap)
                    continue
                self._follow(field, car, run)
                if self._arrived(field, car, run):
                    lap = LapTime(car.last_lap, _kind(run, car.last_lap, _class_best(group)))
                    self._shown[car.idx] = (field.frame.session_time, lap)
                    if not run.crossed_dirty:
                        run.best = car.last_lap if run.best is None else min(run.best, car.last_lap)

    def _follow(self, field: Field, car: Car, run: _Run) -> None:
        """Note a finished lap, and whether the lap in progress can still be compared."""
        if car.lap_completed != run.completed:
            one_lap = car.lap_completed == run.completed + 1
            standing_start = field.race and car.lap_completed <= 1
            run.crossed = field.frame.session_time if one_lap else None
            run.crossed_dirty = run.dirty or standing_start
            run.dirty = not one_lap
            run.completed = car.lap_completed
        if not car.in_world or car.on_pit_road or field.caution:
            run.dirty = True
        if car.surface == SURFACE_IN_PIT_STALL:
            run.dirty, run.best = True, None

    def _arrived(self, field: Field, car: Car, run: _Run) -> bool:
        """True in the frame a finished lap's time appears. A time that belongs to no finished lap is only noted."""
        if car.last_lap <= 0 or car.last_lap == run.last:
            return False
        run.last = car.last_lap
        crossed, run.crossed = run.crossed, None
        return crossed is not None and field.frame.session_time - crossed <= WAIT_S


def _class_best(group: tuple[Standing, ...]) -> float:
    """The fastest lap of anyone in the class, or infinity when nobody has one."""
    if not group:
        raise ValueError("a class with no cars")
    return min((row.car.best_lap for row in group if row.car.best_lap > 0), default=float("inf"))


def _kind(run: _Run, seconds: float, class_best: float) -> str:
    """The lap's colour. `class_best` may or may not include this lap already."""
    if seconds <= 0 or class_best <= 0:
        raise ValueError(f"lap times must be positive: {seconds}, {class_best}")
    if run.crossed_dirty:
        return "plain"
    if seconds <= class_best + SAME_S:
        return "purple"
    if run.best is None:
        return "plain"
    return "green" if seconds < run.best else "yellow"
