"""Per-driver marks: black flag, slowdown, meatball, tow, disqualified. Each car gets at most one mark for its tower
row, and a popup when a mark appears on the player, a car near the player, or a car in the top 3.

What the data shows (Oulton, 11-29): a black flag lasts until the car serves it in the pits; a furled black flag
blinks for 1-3 s as a warning and stays on for 20-40 s while a slowdown is served on track; the meatball lasts until
a pit stop. Other cars' tows aren't reported: a towed car vanishes from the track for about a second and reappears
in its pit stall, while a network blip brings it back on track where it was. The player's tow has a timer.
"""

from typing import TYPE_CHECKING

from broadcast.popups import Popup
from broadcast.telemetry import (
    CAR_BLACK,
    CAR_DISQUALIFIED,
    CAR_FURLED,
    CAR_REPAIR,
    FLAG_BLUE,
    SURFACE_IN_PIT_STALL,
    SURFACE_OFF_TRACK,
    SURFACE_ON_TRACK,
)

if TYPE_CHECKING:
    from broadcast.standings import Field, Standing

SLOWDOWN_AFTER_S = 4.0
TOW_WINDOW_S = 10.0  # from last seen on track to appearing in the stall
TOW_SHOWN_S = 60.0
COOLDOWN_S = 120.0
BLUE_S = 1.5  # a lapping (or faster-class) car this close behind on track means a blue flag
BLUE_HOLD_S = 1.0  # stays shown this long after the condition ends, so it doesn't flicker
MAX_REMEMBERED = 256

# mark -> (popup tag, what it means, priority for the player, priority for a car near the player or in the top 3)
WORDS: dict[str, tuple[str, str, int, int]] = {
    "DQ": ("DISQUALIFIED", "disqualified", 90, 60),
    "TOW": ("TOWED", "back to the pits", 90, 45),
    "BLACK": ("BLACK FLAG", "penalty, must pit", 85, 45),
    "SLOW": ("SLOWDOWN", "giving back time", 75, 40),
    "REPAIR": ("MEATBALL", "must pit for repairs", 80, 45),
}


def _clock(seconds: float) -> str:
    whole = max(int(seconds), 0)
    return f"{whole // 60}:{whole % 60:02d}"


class MarkWatch:
    """Marks for every car in a race, with the hysteresis the raw flags need."""

    def __init__(self) -> None:
        self._marks: dict[int, str] = {}
        self._furled_since: dict[int, float] = {}
        self._on_track_at: dict[int, float] = {}
        self._towed_at: dict[int, float] = {}
        self._called: dict[tuple[int, str], float] = {}
        self._blue_at: dict[int, float] = {}  # CarIdx -> last time it was being blue-flagged

    @property
    def marks(self) -> dict[int, str]:
        """CarIdx -> mark, for the tower."""
        return dict(self._marks)

    def update(self, field: Field) -> list[Popup]:
        """Recompute every car's mark; popups for new marks worth one."""
        if not field.race:
            self._marks.clear()
            return []
        out: list[Popup] = []
        for idx in _blue_flagged(field):
            self._blue_at[idx] = field.frame.session_time
        for group in field.classes.values():
            for row in group:
                mark = self._mark(field, row)
                before = self._marks.pop(row.car.idx, None)
                if mark is None:
                    continue
                self._marks[row.car.idx] = mark
                if mark not in {before, "BLUE"} and self._worth(field, row, mark):
                    out.append(self._popup(field, row, mark))
        return out

    def _mark(self, field: Field, row: Standing) -> str | None:
        car, now = row.car, field.frame.session_time
        if car.flags & CAR_DISQUALIFIED:
            return "DQ"
        if self._towed(field, row):
            return "TOW"
        if car.flags & CAR_BLACK:
            return "BLACK"
        if car.flags & CAR_FURLED:
            since = self._furled_since.setdefault(car.idx, now)
            if now - since >= SLOWDOWN_AFTER_S:
                return "SLOW"
        else:
            self._furled_since.pop(car.idx, None)
        if car.flags & CAR_REPAIR:
            return "REPAIR"
        return "BLUE" if now - self._blue_at.get(car.idx, -1e9) <= BLUE_HOLD_S else None

    def _towed(self, field: Field, row: Standing) -> bool:
        car, now = row.car, field.frame.session_time
        me = field.me is not None and car.idx == field.me.car.idx
        if me and field.frame.tow_s > 0:
            return True
        if car.surface in {SURFACE_ON_TRACK, SURFACE_OFF_TRACK} and not car.on_pit_road:
            self._on_track_at[car.idx] = now
            self._towed_at.pop(car.idx, None)
            return False
        last = self._on_track_at.get(car.idx)
        if car.surface == SURFACE_IN_PIT_STALL and last is not None and now - last <= TOW_WINDOW_S:
            self._towed_at.setdefault(car.idx, now)
            self._on_track_at.pop(car.idx, None)
        towed = self._towed_at.get(car.idx)
        return towed is not None and car.surface == SURFACE_IN_PIT_STALL and now - towed <= TOW_SHOWN_S

    def _worth(self, field: Field, row: Standing, mark: str) -> bool:
        now = field.frame.session_time
        if now - self._called.get((row.car.idx, mark), -1e9) < COOLDOWN_S:
            return False
        me = field.me
        mine = me is not None and row.car.idx == me.car.idx
        near = me is not None and me.driver.class_id == row.driver.class_id and abs(me.pos - row.pos) <= 3
        return mine or near or row.pos <= 3

    def _popup(self, field: Field, row: Standing, mark: str) -> Popup:
        now = field.frame.session_time
        if len(self._called) >= MAX_REMEMBERED:
            self._called.clear()
        self._called[(row.car.idx, mark)] = now
        tag, meaning, mine_priority, other_priority = WORDS[mark]
        mine = field.me is not None and row.car.idx == field.me.car.idx
        if mine and mark == "TOW":
            meaning = f"tow {_clock(field.frame.tow_s)}"
        name = row.driver.short if mine else row.driver.surname
        return Popup(key=f"mark:{row.car.idx}:{mark}", kind=mark.lower(), priority=mine_priority if mine else other_priority,
                     tag=tag, title=name, detail=f"P{row.pos} · {meaning}", line=f"{name}, {tag.lower()}.",
                     created=now, max_wait=15.0)


SWAP_SHOWN_S = 20.0


class SwapWatch:
    """Driver changes in team races: iRacing updates a car's driver name in the session info at the swap. The row
    shows the new driver, highlighted, for SWAP_SHOWN_S; a popup goes out for Chris's team, cars near him, and the
    top 3. Only during the race: practice swaps aren't news."""

    def __init__(self) -> None:
        self._people: dict[int, str] = {}  # CarIdx -> the driver last seen in that car
        self._swapped_at: dict[int, float] = {}

    def recent(self, now: float) -> frozenset[int]:
        """Cars whose driver changed within the last SWAP_SHOWN_S."""
        return frozenset(idx for idx, at in self._swapped_at.items() if 0 <= now - at <= SWAP_SHOWN_S)

    def update(self, field: Field) -> list[Popup]:
        """Compare each car's driver with the last one seen."""
        if not field.info.team_race:
            return []
        out: list[Popup] = []
        for group in field.classes.values():
            for row in group:
                person = row.driver.person
                before = self._people.get(row.car.idx)
                self._people[row.car.idx] = person
                if not field.race or not before or not person or before == person:
                    continue
                self._swapped_at[row.car.idx] = field.frame.session_time
                popup = self._popup(field, row, before)
                if popup is not None:
                    out.append(popup)
        return out

    def _popup(self, field: Field, row: Standing, before: str) -> Popup | None:
        me = field.me
        mine = me is not None and row.car.idx == me.car.idx
        near = me is not None and me.driver.class_id == row.driver.class_id and abs(me.pos - row.pos) <= 3
        if not (mine or near or row.pos <= 3):
            return None
        team, now = row.driver.short, row.driver.person
        return Popup(key=f"swap:{row.car.idx}", kind="swap", priority=70 if mine else 45, tag="DRIVER CHANGE",
                     title=team, detail=f"P{row.pos} · {before} hands over to {now}",
                     line=f"Driver change for {team}: {now} takes over.", created=field.frame.session_time,
                     max_wait=20.0)


def _blue_flagged(field: Field) -> set[int]:
    """Cars being blue-flagged. iRacing reports a blue flag for the player only (SessionFlags; never per car, Sebring
    11-29), so for the rest: a car a lap or more ahead, or of a faster class, within BLUE_S behind on track."""
    racing = [s for g in field.classes.values() for s in g if s.car.progress >= 0 and not s.car.on_pit_road]
    flagged = {s.car.idx for s in racing if any(_closing_on(fast, s) for fast in racing if fast is not s)}
    if field.me is not None and field.frame.flags & FLAG_BLUE:
        flagged.add(field.me.car.idx)
    return flagged


def _closing_on(fast: Standing, slow: Standing) -> bool:
    """True when `fast` is just behind `slow` on track and should be let by."""
    if slow.driver.est_lap <= 0:
        return False
    ahead = fast.car.progress - slow.car.progress
    if ahead % 1.0 <= 1.0 - BLUE_S / slow.driver.est_lap:
        return False
    faster_class = fast.driver.class_id != slow.driver.class_id and fast.driver.est_lap < slow.driver.est_lap
    return ahead > 0.5 or faster_class
