"""Running order per class and the time between cars: what the tower and the popup detectors share.

During green-flag racing the order is live (laps plus distance into the lap), the way TV towers run; otherwise it is
iRacing's official order (best laps in practice and qualifying, the finish order after the flag).
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from broadcast.telemetry import FLAG_CAUTION, FLAG_CAUTION_WAVING, STATE_RACING, Car, Frame

if TYPE_CHECKING:
    from collections.abc import Mapping

    from broadcast.session import Driver, SessionInfo


@dataclass(frozen=True, slots=True)
class Gap:
    """Distance from one car back to another: whole laps, or seconds when on the same lap (None if unknown)."""

    laps: int
    seconds: float | None


@dataclass(frozen=True, slots=True)
class Standing:
    """One car's place in its class. `ahead` is the gap to the car directly ahead in class (None for the leader)."""

    car: Car
    driver: Driver
    pos: int
    ahead: Gap | None


@dataclass(frozen=True, slots=True)
class Field:
    """Every class's running order at one frame, plus the player's standing."""

    frame: Frame
    info: SessionInfo
    classes: Mapping[int, tuple[Standing, ...]]
    me: Standing | None
    race: bool
    racing: bool

    @property
    def caution(self) -> bool:
        """True under a full-course caution, when cars are only close because of the pace car."""
        return bool(self.frame.flags & (FLAG_CAUTION | FLAG_CAUTION_WAVING))

    def my_class(self) -> tuple[Standing, ...]:
        """The player's class, or the first class when the player isn't driving."""
        if self.me is not None:
            return self.classes.get(self.me.driver.class_id, ())
        return next(iter(self.classes.values()), ())


def gap_between(ahead: Car, behind: Car, lap_time: float) -> Gap:
    """Time from `behind` up to `ahead`, from iRacing's estimated time around the lap."""
    if lap_time <= 0:
        raise ValueError(f"lap time must be positive, got {lap_time}")
    if ahead.progress < 0 or behind.progress < 0:
        return Gap(0, None)
    diff = ahead.progress - behind.progress
    if diff >= 1:
        return Gap(int(diff), None)
    if ahead.est_time > 0 and behind.est_time > 0:
        seconds = ahead.est_time - behind.est_time
        if ahead.lap_pct < behind.lap_pct:
            seconds += lap_time
    else:
        seconds = diff * lap_time
    return Gap(0, max(seconds, 0.0))


def _live_key(car: Car) -> tuple[float, int]:
    return (-car.progress, car.position if car.position > 0 else 999)


def _official_key(car: Car) -> tuple[int, float, float]:
    best = car.best_lap if car.best_lap > 0 else 1e9
    return (car.position if car.position > 0 else 999, best, -car.progress)


def _ordered(cars: list[Car], live: bool) -> list[Car]:
    if live:
        return sorted(cars, key=_live_key)
    return sorted(cars, key=_official_key)


def _class_order(cars: list[Car], info: SessionInfo, live: bool) -> tuple[Standing, ...]:
    out: list[Standing] = []
    previous: Car | None = None
    for pos, car in enumerate(_ordered(cars, live), start=1):
        driver = info.drivers[car.idx]
        gap = None if previous is None else gap_between(previous, car, driver.est_lap)
        out.append(Standing(car=car, driver=driver, pos=pos, ahead=gap))
        previous = car
    return tuple(out)


def build_field(frame: Frame, info: SessionInfo) -> Field:
    """Order every class for this frame. Cars with no driver entry (pace car, spectators) are left out."""
    if not info.drivers:
        raise ValueError("session info lists no drivers")
    race = info.is_race(frame.session_num)
    racing = race and frame.session_state == STATE_RACING
    cars = [c for c in frame.cars if c.idx in info.drivers]
    no_official = all(c.position <= 0 for c in cars)
    live = racing or (race and no_official)
    by_class: dict[int, list[Car]] = {}
    for car in cars:
        by_class.setdefault(info.drivers[car.idx].class_id, []).append(car)
    classes = {cid: _class_order(group, info, live) for cid, group in by_class.items()}
    me = next((s for group in classes.values() for s in group if s.car.idx == frame.player_idx), None)
    return Field(frame=frame, info=info, classes=classes, me=me, race=race, racing=racing)
