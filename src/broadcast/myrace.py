"""Popups about the player's own race (Chris, 12-02): the first lap, the race so far, and where this pace ends up.

The projection is for "if nothing changes": it compares each car's recent lap times and ignores pit stops still to
come, so it only runs near the end of the race.
"""

from statistics import median
from typing import TYPE_CHECKING

from broadcast.irating import change_at
from broadcast.popups import Popup

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from broadcast.standings import Field, Standing

LAPS_KEPT = 5
MIN_LAPS = 4
# Closer than this per lap is noise: the cars are taken to keep their order.
PACE_NOISE_S = 0.1


class PaceBook:
    """Each car's last few green-flag lap times, with laps touched by the pits or a caution left out."""

    def __init__(self) -> None:
        self._laps: dict[int, list[float]] = {}
        self._last: dict[int, float] = {}
        self._dirty: set[int] = set()

    def update(self, field: Field) -> None:
        """Record finished laps. A lap counts once its time appears, and only if the car stayed out of the pits."""
        if not field.racing or field.caution:
            self._laps.clear()
        for car in (s.car for group in field.classes.values() for s in group):
            if not field.racing or field.caution or car.on_pit_road:
                self._dirty.add(car.idx)
            if car.last_lap <= 0 or car.last_lap == self._last.get(car.idx):
                continue
            self._last[car.idx] = car.last_lap
            if car.idx not in self._dirty:
                self._laps[car.idx] = [*self._laps.get(car.idx, []), car.last_lap][-LAPS_KEPT:]
            if field.racing and not field.caution and not car.on_pit_road:
                self._dirty.discard(car.idx)

    def pace(self, idx: int) -> float | None:
        """The car's typical recent lap, or None when there aren't enough clean laps."""
        laps = self._laps.get(idx, [])
        return median(laps) if len(laps) >= MIN_LAPS else None


def seconds_left(field: Field, pace: PaceBook) -> float | None:
    """Race time left: laps to go at the leader's pace, or the clock."""
    order = field.my_class()
    total = field.info.laps.get(field.frame.session_num)
    if total is None:
        return field.frame.time_remain if field.frame.time_remain > 0 else None
    lead_pace = pace.pace(order[0].car.idx) if order else None
    if lead_pace is None or order[0].car.progress < 0:
        return None
    return max(total + 1 - order[0].car.progress, 0.0) * lead_pace


def projected_position(order: Sequence[Standing], me: Standing, left: float, pace: PaceBook) -> int | None:
    """The player's place when the race ends, if everyone keeps their recent pace."""
    mine = pace.pace(me.car.idx)
    if mine is None or left < 0:
        return None
    my_end = me.car.progress + left / mine
    ahead = 0
    for row in order:
        theirs = pace.pace(row.car.idx)
        if row.car.idx == me.car.idx:
            continue
        if theirs is None or abs(theirs - mine) < PACE_NOISE_S or row.car.progress < 0:
            ahead += row.pos < me.pos  # no clear pace difference: keep today's order
        elif row.car.progress + left / theirs > my_end:
            ahead += 1
    return ahead + 1


def _moved(start: int, pos: int) -> str:
    places = start - pos
    if places == 0:
        return "Same place as the start"
    return f"{'Up' if places > 0 else 'Down'} {abs(places)} place{'s' if abs(places) > 1 else ''}"


def _journey(start: int, pos: int) -> str:
    return f"Still P{pos}" if start == pos else f"P{start} to P{pos}"


def ir_text(field: Field, position: int) -> str:
    """"iRating +46" for finishing at `position`, or an empty string when there is no field to rate."""
    order, me = field.my_class(), field.me
    if me is None or len(order) < 2 or not 1 <= position <= len(order):
        return ""
    return f"iRating {round(change_at([s.driver.irating for s in order], me.pos - 1, position)):+d}"


class MyRaceWatch:
    """Three popups about the player: after lap 1, the race so far every few minutes, and the projected finish."""

    RECAP_EVERY_S = 360.0
    RECAP_FROM_LAP = 5
    PROJECT_WITHIN_S = 900.0
    PROJECT_EVERY_S = 240.0
    PROJECT_MIN_LAPS_LEFT = 3.0

    def __init__(self) -> None:
        self._pace = PaceBook()
        self._seen_lap_zero = False
        self._lap_one_done = False
        self._recap_at: float | None = None
        self._recap_pos = 0
        self._projected_at = -1e9

    def update(self, field: Field, grid: Mapping[int, int]) -> list[Popup]:
        """Watch the player; `grid` gives starting positions."""
        self._pace.update(field)
        me = field.me
        if me is None or not field.racing:
            return []
        self._seen_lap_zero = self._seen_lap_zero or me.car.lap_completed == 0
        if field.caution or me.car.on_pit_road or not me.car.in_world:
            return []
        found = (self._lap_one(field, me, grid), self._recap(field, me, grid), self._projection(field, me))
        return [p for p in found if p is not None]

    def _popup(self, field: Field, kind: str, text: tuple[str, str, str], line: str) -> Popup:
        tag, title, detail = text
        return Popup(key=kind, kind=kind, priority=58, tag=tag, title=title, detail=detail, line=line,
                     created=field.frame.session_time, max_wait=45.0)

    def _lap_one(self, field: Field, me: Standing, grid: Mapping[int, int]) -> Popup | None:
        if self._lap_one_done or me.car.lap_completed < 1:
            return None
        self._lap_one_done = True
        start = grid.get(me.car.idx)
        if start is None or not self._seen_lap_zero:
            return None
        return self._popup(field, "lap_one", ("AFTER LAP 1", _journey(start, me.pos), _moved(start, me.pos)),
                           f"Lap 1 done. P{me.pos}, started P{start}.")

    def _recap(self, field: Field, me: Standing, grid: Mapping[int, int]) -> Popup | None:
        now = field.frame.session_time
        if self._recap_at is None:
            self._recap_at = now
        if me.car.lap_completed < self.RECAP_FROM_LAP or now - self._recap_at < self.RECAP_EVERY_S:
            return None
        self._recap_at = now
        if me.pos == self._recap_pos:
            return None  # nothing new to say
        self._recap_pos = me.pos
        start = grid.get(me.car.idx)
        title = f"P{me.pos} of {len(field.my_class())}" if start is None else _journey(start, me.pos)
        parts = ([] if start is None else [_moved(start, me.pos)]) + [ir_text(field, me.pos)]
        detail = " · ".join(p for p in parts if p)
        return self._popup(field, "recap", ("RACE SO FAR", title, detail), f"P{me.pos} right now.")

    def _projection(self, field: Field, me: Standing) -> Popup | None:
        now = field.frame.session_time
        mine, left = self._pace.pace(me.car.idx), seconds_left(field, self._pace)
        if mine is None or left is None or now - self._projected_at < self.PROJECT_EVERY_S:
            return None
        if left > self.PROJECT_WITHIN_S or left < mine * self.PROJECT_MIN_LAPS_LEFT:
            return None
        end = projected_position(field.my_class(), me, left, self._pace)
        if end is None:
            return None
        self._projected_at = now
        parts = [f"Now P{me.pos}" if end != me.pos else "Holding position", ir_text(field, end)]
        return self._popup(field, "projected",
                           ("PROJECTED FINISH", f"On pace for P{end}", " · ".join(p for p in parts if p)),
                           f"On pace for P{end}.")
