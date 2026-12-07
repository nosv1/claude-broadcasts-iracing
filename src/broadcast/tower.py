"""The timing tower: which rows to show and the text in them, as JSON-ready dicts for the overlay page.

Rows (Chris's call, 11-29): 11 rows of the player's class. Top 3, the car in the iRating break-even position, then
3 ahead of the player, the player, 3 behind. Inside the top 11 it is simply P1-P11. Where positions skip, a gap row
shows the time across the skip (MotoGP style). In multiclass races each other class shows its leader and that
leader's gap to the player.
"""

import dataclasses
from dataclasses import dataclass
from typing import TYPE_CHECKING

from broadcast.irating import break_even_position, change_at
from broadcast.standings import Field, Gap, Standing, gap_between
from broadcast.telemetry import STATE_CHECKERED, STATE_RACING
from broadcast.weather import weather_text

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from broadcast.laps import LapTime
    from broadcast.session import Driver

type Json = dict[str, object]

TOWER_ROWS = 11
# The label beside the header while a track flag is out (instead of INTERVAL).
FLAG_LABELS = {"green": "GREEN FLAG", "yellow": "YELLOW", "caution": "CAUTION", "white": "FINAL LAP",
               "checkered": "CHECKERED"}
TOP = 3
AROUND = 3
# Team races: the tower shows team names, then the drivers in the cars, in turn (Chris, 11-29).
TEAM_NAMES_S = 20.0
DRIVER_NAMES_S = 10.0
MAX_OTHER_CLASSES = 6

_SESSION_NAMES = {"Lone Qualify": "Qualifying", "Open Qualify": "Qualifying", "Offline Testing": "Testing"}


@dataclass(frozen=True, slots=True)
class Highlights:
    """What the detectors mark on the tower: cars in a battle, driver marks (BLACK, SLOW, REPAIR, TOW, DQ, BLUE), cars
    that just changed driver, lap times just set, the rain trend (1 heavier, -1 lighter), and the track flag (green, yellow, caution,
    white, checkered, or None)."""

    fights: frozenset[int] = frozenset()
    marks: Mapping[int, str] = dataclasses.field(default_factory=dict)
    swaps: frozenset[int] = frozenset()
    laps: Mapping[int, LapTime] = dataclasses.field(default_factory=dict)
    rain_trend: int = 0
    flag: str | None = None


@dataclass(frozen=True, slots=True)
class _View:
    grid: Mapping[int, int]
    ir_pos: int
    highlights: Highlights


def select_rows(count: int, me: int | None, ir_pos: int) -> list[int]:
    """0-based indexes into the class order to show. `me` is the player's index; `ir_pos` is 1-based, 0 for none."""
    if count < 0 or (me is not None and not 0 <= me < count):
        raise ValueError(f"player index {me} is outside a field of {count}")
    if count <= TOWER_ROWS or me is None or me < TOWER_ROWS:
        return list(range(min(count, TOWER_ROWS)))
    start = min(me - AROUND, count - (2 * AROUND + 1))
    end = start + 2 * AROUND
    chosen = set(range(TOP)) | set(range(start, end + 1))
    if 1 <= ir_pos <= count:
        chosen.add(ir_pos - 1)
    for _ in range(TOWER_ROWS):
        if len(chosen) >= TOWER_ROWS:
            break
        if end + 1 < count:
            end += 1
            chosen.add(end)
        elif start - 1 >= TOP:
            start -= 1
            chosen.add(start)
    return sorted(chosen)


def lap_time_text(seconds: float) -> str:
    """1:33.614"""
    if seconds <= 0:
        return "—"
    minutes, rest = divmod(seconds, 60)
    return f"{int(minutes)}:{rest:06.3f}"


def gap_text(gap: Gap) -> str:
    """+0.4, +1 LAP, +3 LAPS"""
    if gap.laps >= 1:
        return f"+{gap.laps} LAP" + ("S" if gap.laps > 1 else "")
    if gap.seconds is None:
        return "—"
    return f"+{gap.seconds:.1f}"


def _clock(seconds: float) -> str:
    """6:12, or 5:32:10 for an endurance race."""
    whole = max(int(seconds), 0)
    hours, rest = divmod(whole, 3600)
    if hours:
        return f"{hours}:{rest // 60:02d}:{rest % 60:02d}"
    return f"{rest // 60}:{rest % 60:02d}"


def _header(field: Field, leader: Standing | None) -> str:
    frame = field.frame
    if not field.race:
        name = field.info.types.get(frame.session_num, "Session")
        return f"{_SESSION_NAMES.get(name, name)} · {_clock(frame.time_remain)}"
    if frame.session_state >= STATE_CHECKERED:
        return "Finish"
    if frame.session_state < STATE_RACING or leader is None:
        return "Grid"
    lap = max(leader.car.lap, 1)
    total = field.info.laps.get(frame.session_num)
    if total is not None:
        return f"Lap {lap} / {total}"
    if frame.time_remain > 0:
        return f"Lap {lap} · {_clock(frame.time_remain)}"
    return f"Lap {lap}"


def _name(field: Field, driver: Driver) -> str:
    """The team name, or in team races for DRIVER_NAMES_S of every cycle, the driver in the car."""
    if not field.info.team_race or not driver.person:
        return driver.short
    cycle = field.frame.session_time % (TEAM_NAMES_S + DRIVER_NAMES_S)
    return driver.person if cycle >= TEAM_NAMES_S else driver.short


def _row_gap(field: Field, row: Standing, leader: Standing, view: _View) -> str:
    if field.race:
        return _race_gap(field, row, view)
    if row is leader or row.car.best_lap <= 0 or leader.car.best_lap <= 0:
        return lap_time_text(row.car.best_lap)
    return f"+{row.car.best_lap - leader.car.best_lap:.3f}"


def _race_gap(field: Field, row: Standing, view: _View) -> str:
    """OUT, a mark (BLACK, SLOW, REPAIR, TOW with the player's countdown, DQ), PIT, Leader, or the interval."""
    if not row.car.in_world:
        return "OUT"
    mark = view.highlights.marks.get(row.car.idx)
    if mark is not None:
        mine = field.me is not None and row.car.idx == field.me.car.idx
        return f"TOW {_clock(field.frame.tow_s)}" if mark == "TOW" and mine and field.frame.tow_s > 0 else mark
    if row.car.on_pit_road:
        return "PIT"
    return "Leader" if row.ahead is None else gap_text(row.ahead)


def _car_row(field: Field, row: Standing, leader: Standing, view: _View) -> Json:
    if row.pos < 1 or leader.pos != 1:
        raise ValueError(f"bad tower row: P{row.pos} under leader P{leader.pos}")
    start = view.grid.get(row.car.idx)
    delta = start - row.pos if start is not None and field.race else 0
    lit = view.highlights
    swap = row.car.idx in lit.swaps
    mark = lit.marks.get(row.car.idx)
    lap = lit.laps.get(row.car.idx)
    return {
        "kind": "car",
        "pos": str(row.pos),
        "name": row.driver.person if swap and row.driver.person else _name(field, row.driver),
        "make": row.driver.make or None,
        "gap": _row_gap(field, row, leader, view),
        "delta": delta,
        "me": field.me is not None and row.car.idx == field.me.car.idx,
        "fight": row.car.idx in lit.fights,
        "pit": row.car.on_pit_road and field.race,
        "ir": row.pos == view.ir_pos,
        "mark": mark.lower() if mark is not None and field.race else None,
        "wet": row.car.tire >= 0 and row.car.tire in field.info.wet_tires,
        "swap": swap,
        "lap": None if lap is None else {"text": lap_time_text(lap.seconds), "kind": lap.kind},
    }


def _relative(me: Standing, other: Standing) -> str:
    if other.car.progress >= me.car.progress:
        gap, side = gap_between(other.car, me.car, me.driver.est_lap), "ahead"
    else:
        gap, side = gap_between(me.car, other.car, other.driver.est_lap), "behind"
    if gap.laps >= 1:
        return f"{gap.laps} lap{'s' if gap.laps > 1 else ''} {side}"
    return "—" if gap.seconds is None else f"{gap.seconds:.1f} {side}"


def _other_classes(field: Field) -> list[Json]:
    me = field.me
    if me is None or not field.info.multiclass:
        return []
    leaders = [group[0] for cid, group in field.classes.items() if group and cid != me.driver.class_id]
    leaders.sort(key=lambda s: s.driver.est_lap)
    out: list[Json] = []
    for leader in leaders[:MAX_OTHER_CLASSES]:
        gap = _relative(me, leader) if field.race else lap_time_text(leader.car.best_lap)
        out.append({"name": leader.driver.class_name, "color": leader.driver.class_color,
                    "leader": _name(field, leader.driver), "gap": gap})
    return out


def _ir(order: Sequence[Standing], me: Standing | None) -> tuple[int, int | None]:
    """(break-even position, estimated change at the player's current position)."""
    if me is None or len(order) < 2:
        return 0, None
    ratings = [s.driver.irating for s in order]
    mine = me.pos - 1
    return break_even_position(ratings, mine), round(change_at(ratings, mine, me.pos))


def build_tower(field: Field, grid: Mapping[int, int], highlights: Highlights) -> Json:
    """The tower for this frame. `grid`: CarIdx -> starting position in class."""
    order = field.my_class()
    if not order:
        raise ValueError("no cars to show in the tower")
    me = field.me
    ir_pos, ir_change = _ir(order, me) if field.race else (0, None)
    view = _View(grid=grid, ir_pos=ir_pos, highlights=highlights)
    rows: list[Json] = []
    shown = select_rows(len(order), None if me is None else me.pos - 1, ir_pos)
    for prev, index in zip([None, *shown[:-1]], shown, strict=True):
        if prev is not None and index - prev > 1:
            ahead, behind = order[prev], order[index]
            rows.append({"kind": "gap", "text": gap_text(gap_between(ahead.car, behind.car, behind.driver.est_lap))})
        rows.append(_car_row(field, order[index], order[0], view))
    return {
        "header": _header(field, order[0]),
        "label": FLAG_LABELS.get(highlights.flag or "", "INTERVAL" if field.race else "BEST LAP"),
        "flag": highlights.flag if highlights.flag in FLAG_LABELS else None,
        "rows": rows,
        "classes": _other_classes(field),
        "foot": weather_text(field.frame.weather, highlights.rain_trend),
        "ir": None if ir_change is None else f"iR {ir_change:+d}",
    }
