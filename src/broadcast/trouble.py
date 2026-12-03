"""Cars stopped or crawling out on the track: what a yellow flag is for. iRacing doesn't say which car caused one, so
this goes by speed around the lap. The map flashes these cars yellow (Chris, 12-02)."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from broadcast.standings import Field, Standing

EVERY_S = 0.5
CRAWL = 0.12  # share of normal lap speed; behind a pace car is about 0.35
UP_TO_SPEED = 0.3  # a car must get going first, so the grid doesn't count
AFTER_S = 1.5
MAX_GAP_S = 3.0


class TroubleWatch:
    """Which cars are in trouble now. State is per car, so it is bounded by the 64-car field."""

    def __init__(self) -> None:
        self._at: dict[int, tuple[float, float]] = {}  # CarIdx -> (time, lap fraction) last measured
        self._moved: set[int] = set()
        self._slow_since: dict[int, float] = {}
        self._cars: frozenset[int] = frozenset()

    def update(self, field: Field) -> frozenset[int]:
        """Measure each car's speed and return the ones in trouble."""
        now = field.frame.session_time
        if not field.racing:
            self._moved.clear()
            self._slow_since.clear()
            self._cars = frozenset()
            return self._cars
        for row in (s for group in field.classes.values() for s in group):
            self._measure(row, now)
        self._cars = frozenset(idx for idx, since in self._slow_since.items() if now - since >= AFTER_S)
        return self._cars

    def _measure(self, row: Standing, now: float) -> None:
        car = row.car
        before = self._at.get(car.idx)
        if not car.in_world or car.on_pit_road or car.lap_pct < 0 or row.driver.est_lap <= 0:
            self._at.pop(car.idx, None)
            self._slow_since.pop(car.idx, None)
            return
        if before is not None and 0 <= now - before[0] < EVERY_S:
            return
        self._at[car.idx] = (now, car.lap_pct)
        if before is None or not 0 < now - before[0] <= MAX_GAP_S:
            return
        step = (car.lap_pct - before[1] + 0.5) % 1.0 - 0.5  # the short way round, so crossing the line is fine
        speed = abs(step) / (now - before[0]) * row.driver.est_lap
        if speed >= UP_TO_SPEED:
            self._moved.add(car.idx)
        if speed < CRAWL and car.idx in self._moved:
            self._slow_since.setdefault(car.idx, before[0])
        else:
            self._slow_since.pop(car.idx, None)
