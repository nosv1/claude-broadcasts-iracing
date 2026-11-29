"""Popup detectors: each watches the field frame by frame and returns the popups it wants queued.

Every threshold has hysteresis (a battle starts under 1.0 s and ends over 1.3 s) or a cooldown, so nothing flickers.
State is per car or per pair of cars, so it is bounded by the 64-car field.
"""


import itertools
from typing import TYPE_CHECKING

from broadcast.popups import Popup
from broadcast.telemetry import (
    FLAG_CAUTION,
    FLAG_CAUTION_WAVING,
    FLAG_CHECKERED,
    FLAG_WHITE,
    FLAG_YELLOW,
    FLAG_YELLOW_WAVING,
    STATE_RACING,
)
from broadcast.tower import lap_time_text
from broadcast.weather import weather_text

if TYPE_CHECKING:
    from collections.abc import Mapping

    from broadcast.standings import Field, Standing

MAX_REMEMBERED = 128


def _same_lap_seconds(row: Standing) -> float | None:
    """Seconds to the car ahead when both are racing on track on the same lap; otherwise None."""
    gap = row.ahead
    if gap is None or gap.laps > 0 or gap.seconds is None or row.car.on_pit_road or not row.car.in_world:
        return None
    return gap.seconds


def _remember[K](memory: dict[K, float], key: K, now: float) -> None:
    """Record `now` under `key`, dropping the oldest entry past the cap."""
    if len(memory) >= MAX_REMEMBERED:
        del memory[min(memory, key=memory.__getitem__)]
    memory[key] = now


def _near_me(field: Field, row: Standing, span: int) -> bool:
    me = field.me
    return me is not None and me.driver.class_id == row.driver.class_id and abs(me.pos - row.pos) <= span


class BattleWatch:
    """Any two cars within a second for two laps, anywhere in the field."""

    ENTER_S = 1.0
    EXIT_S = 1.3
    LAPS_TO_CALL = 2.0
    COOLDOWN_S = 300.0

    def __init__(self) -> None:
        self._active: dict[frozenset[int], float] = {}  # pair -> trailing car's progress when it began
        self._called: dict[frozenset[int], float] = {}  # pair -> session time last called

    @property
    def fights(self) -> frozenset[int]:
        """Every car in a battle right now (for the tower's red position numbers)."""
        return frozenset(idx for pair in self._active for idx in pair)

    def update(self, field: Field) -> list[Popup]:
        """Track every adjacent pair in every class; call a battle once it has lasted two laps."""
        if not field.racing:
            self._active.clear()
            return []
        active: dict[frozenset[int], float] = {}
        out: list[Popup] = []
        for group in field.classes.values():
            for ahead, behind in itertools.pairwise(group):
                pair = frozenset((ahead.car.idx, behind.car.idx))
                started = self._step(pair, behind)
                if started is None:
                    continue
                active[pair] = started
                popup = self._maybe_call(field, (ahead, behind), started)
                if popup is not None:
                    out.append(popup)
        self._active = active
        return out

    def _step(self, pair: frozenset[int], behind: Standing) -> float | None:
        seconds = _same_lap_seconds(behind)
        started = self._active.get(pair)
        if seconds is None:
            return None
        if started is None and seconds <= self.ENTER_S:
            return behind.car.progress
        if started is not None and seconds > self.EXIT_S:
            return None
        return started

    def _maybe_call(self, field: Field, cars: tuple[Standing, Standing], started: float) -> Popup | None:
        ahead, behind = cars
        now = field.frame.session_time
        pair = frozenset((ahead.car.idx, behind.car.idx))
        laps = behind.car.progress - started
        if laps < self.LAPS_TO_CALL or now - self._called.get(pair, -1e9) < self.COOLDOWN_S:
            return None
        _remember(self._called, pair, now)
        seconds = _same_lap_seconds(behind) or 0.0
        mine = field.me is not None and field.me.car.idx in pair
        where = "you" if mine else ("up the road" if field.me and ahead.pos < field.me.pos else "behind you")
        return Popup(
            key=f"battle:{min(pair)}:{max(pair)}", kind="battle",
            priority=65 if mine else (45 if _near_me(field, ahead, 3) else 35),
            tag=f"BATTLE FOR P{ahead.pos}", title=f"{ahead.driver.surname} vs {behind.driver.surname}",
            detail=f"{seconds:.1f} s apart · {int(laps)} laps running",
            line=f"Fight for P{ahead.pos}, {where}: {ahead.driver.surname} and {behind.driver.surname}, "
            f"{seconds:.1f} apart.",
            created=now, max_wait=20.0,
        )


class ClosingWatch:
    """The player catching the car ahead (`ahead=True`) or the car behind catching the player, sampled each lap."""

    ENTER_RATE = 0.2
    EXIT_RATE = 0.1
    MIN_GAP_S = 1.0
    MAX_LAPS_TO_CLOSE = 8.0
    COOLDOWN_S = 240.0

    def __init__(self, *, ahead: bool) -> None:
        self._ahead = ahead
        self._target = -1
        self._samples: list[float] = []
        self._last_lap = -99
        self._armed = True
        self._called: dict[int, float] = {}

    def update(self, field: Field) -> list[Popup]:
        """Sample the gap once per player lap; call when it shrinks 0.2 s/lap two laps running."""
        me = field.me
        if not field.racing or me is None:
            self._samples = []
            return []
        if me.car.lap_completed == self._last_lap:
            return []
        self._last_lap = me.car.lap_completed
        target, gap = self._pair(field, me)
        if target is None or gap is None or me.car.lap_completed < 2:
            self._samples = []
            return []
        if target.car.idx != self._target:
            self._target, self._samples, self._armed = target.car.idx, [], True
        self._samples = [*self._samples, gap][-3:]
        popup = self._judge(field, target, gap)
        return [] if popup is None else [popup]

    def _pair(self, field: Field, me: Standing) -> tuple[Standing | None, float | None]:
        order = field.my_class()
        if self._ahead:
            target = order[me.pos - 2] if me.pos >= 2 else None
            return target, _same_lap_seconds(me)
        target = order[me.pos] if me.pos < len(order) else None
        return target, None if target is None else _same_lap_seconds(target)

    def _judge(self, field: Field, target: Standing, gap: float) -> Popup | None:
        if len(self._samples) < 3:
            return None
        first, second = self._samples[0] - self._samples[1], self._samples[1] - self._samples[2]
        rate = (first + second) / 2
        if rate < self.EXIT_RATE:
            self._armed = True
            return None
        now = field.frame.session_time
        due = now - self._called.get(target.car.idx, -1e9) >= self.COOLDOWN_S
        closes = gap > self.MIN_GAP_S and gap / rate <= self.MAX_LAPS_TO_CLOSE
        if not (self._armed and due and closes and min(first, second) >= self.ENTER_RATE):
            return None
        self._armed = False
        _remember(self._called, target.car.idx, now)
        return self._popup(target, (gap, rate), now)

    def _popup(self, target: Standing, gap_rate: tuple[float, float], now: float) -> Popup:
        gap, rate = gap_rate
        laps = max(round(gap / rate), 1)
        name, pos = target.driver.surname, target.pos
        if self._ahead:
            return Popup(key="catching", kind="catching", priority=60, tag="CATCHING", title=f"P{pos} {name}",
                         detail=f"{rate:.1f} s/lap faster · caught in ~{laps} laps",
                         line=f"{name}, P{pos}, {gap:.1f} ahead. You're {rate:.1f} a lap quicker. About {laps} laps.",
                         created=now, max_wait=20.0)
        return Popup(key="pressure", kind="pressure", priority=60, tag="UNDER PRESSURE", title=f"P{pos} {name}",
                     detail=f"{gap:.1f} s behind · closing {rate:.1f} s/lap",
                     line=f"{name} behind, {gap:.1f} back and closing {rate:.1f} a lap.", created=now, max_wait=20.0)


class FastestLapWatch:
    """A new fastest lap in each class (from the class leader's third lap on), and the player's personal bests."""

    FROM_LAP = 3

    def __init__(self) -> None:
        self._best: dict[int, float] = {}
        self._mine = 0.0

    def update(self, field: Field) -> list[Popup]:
        """Compare each class's best lap with the last one seen."""
        if not field.race:
            return []
        out: list[Popup] = []
        class_best = False
        for class_id, group in field.classes.items():
            timed = [s for s in group if s.car.best_lap > 0]
            if not timed or not group:
                continue
            holder = min(timed, key=lambda s: s.car.best_lap)
            previous = self._best.get(class_id)
            self._best[class_id] = holder.car.best_lap
            late_enough = group[0].car.lap_completed >= self.FROM_LAP and field.racing
            if previous is not None and holder.car.best_lap < previous - 0.0005 and late_enough:
                out.append(self._fastest(field, holder))
                class_best = class_best or (field.me is not None and holder.car.idx == field.me.car.idx)
        personal = self._personal(field, skip=class_best)
        return out + personal

    def _fastest(self, field: Field, holder: Standing) -> Popup:
        mine = field.me is not None and holder.car.idx == field.me.car.idx
        time = lap_time_text(holder.car.best_lap)
        scope = f"Fastest {holder.driver.class_name} lap" if field.info.multiclass else "Fastest lap of the race"
        line = f"That's purple. {time}, fastest of the race." if mine else f"Purple for {holder.driver.surname}, {time}."
        return Popup(key=f"fastest:{holder.driver.class_id}", kind="fastest", priority=70 if mine else 50,
                     tag="FASTEST LAP", title=f"{holder.driver.short} · {time}", detail=scope, line=line,
                     created=field.frame.session_time)

    def _personal(self, field: Field, *, skip: bool) -> list[Popup]:
        me = field.me
        if me is None or me.car.best_lap <= 0:
            return []
        previous, self._mine = self._mine, me.car.best_lap
        improved = previous > 0 and me.car.best_lap < previous - 0.0005
        if skip or not improved or me.car.lap_completed < self.FROM_LAP or not field.racing:
            return []
        time = lap_time_text(me.car.best_lap)
        return [Popup(key="pb", kind="pb", priority=30, tag="PERSONAL BEST", title=f"{me.driver.short} · {time}",
                      detail=f"{previous - me.car.best_lap:.3f} s quicker", line=f"Personal best, {time}.",
                      created=field.frame.session_time, max_wait=10.0)]


class PitWatch:
    """Pit stops during the race: time stationary, time in the lane, and where the car rejoins."""

    STILL_PCT = 1e-5

    def __init__(self) -> None:
        self._entered: dict[int, float] = {}
        self._stopped: dict[int, float] = {}
        self._pct: dict[int, float] = {}
        self._tire_in: dict[int, int] = {}
        self._last_time = 0.0

    def update(self, field: Field) -> list[Popup]:
        """Follow every car on pit road; call the stop when it rejoins the track."""
        now = field.frame.session_time
        step, self._last_time = min(max(now - self._last_time, 0.0), 1.0), now
        if not field.racing:
            self._entered.clear()
            return []
        out: list[Popup] = []
        for group in field.classes.values():
            for row in group:
                popup = self._follow(field, row, step)
                if popup is not None:
                    out.append(popup)
        return out

    def _follow(self, field: Field, row: Standing, step: float) -> Popup | None:
        car, idx = row.car, row.car.idx
        if car.on_pit_road and car.in_world:
            if idx not in self._entered and car.lap_completed >= 1:
                self._entered[idx], self._stopped[idx] = field.frame.session_time, 0.0
                self._tire_in[idx] = car.tire
            elif idx in self._entered and abs(car.lap_pct - self._pct.get(idx, -1.0)) < self.STILL_PCT:
                self._stopped[idx] += step
            self._pct[idx] = car.lap_pct
            return None
        entered = self._entered.pop(idx, None)
        if entered is None or not car.in_world:
            return None
        return self._popup(field, row, (field.frame.session_time - entered, self._stopped.pop(idx, 0.0)))

    def _popup(self, field: Field, row: Standing, times: tuple[float, float]) -> Popup | None:
        """Only for the player, cars within 3 places, and the top 3: in a pit window every other car pits too (a
        popup every 9 s for ten minutes at Sebring, 11-29); the tower shows PIT for the rest."""
        lane, stopped = times
        mine = field.me is not None and row.car.idx == field.me.car.idx
        if not (mine or _near_me(field, row, 3) or row.pos <= 3):
            self._tire_in.pop(row.car.idx, None)
            return None
        how = f"stopped {stopped:.1f} s" if stopped >= 1.0 else f"{lane:.1f} s in the lane"
        wet = field.info.wet_tires
        was_wet, now_wet = self._tire_in.pop(row.car.idx, -1) in wet, row.car.tire in wet
        if wet and was_wet != now_wet:
            how += " · on wets" if now_wet else " · on slicks"
        return Popup(key=f"pit:{row.car.idx}", kind="pit",
                     priority=70 if mine else 45,
                     tag="PIT STOP", title=f"{row.driver.surname} pits", detail=f"Rejoins P{row.pos} · {how}",
                     line=f"{row.driver.surname} pits, out in P{row.pos}.", created=field.frame.session_time,
                     max_wait=20.0)


class FlagWatch:
    """Green, white, checkered, full-course yellow and local yellow, plus the player's own finish."""

    CLEAR_S = 3.0

    def __init__(self) -> None:
        self._latched: dict[str, float] = {}  # flag name -> last time it was seen on
        self._state = -1
        self._finish_lap: int | None = None
        self._finished = False

    def update(self, field: Field, grid: Mapping[int, int]) -> list[Popup]:
        """Edges of each flag (a flag counts as gone only after 3 s off); `grid` gives starting positions."""
        if not field.race:
            return []
        flags, previous = field.frame.flags, self._state
        self._state = field.frame.session_state
        out: list[Popup] = []
        if 0 <= previous < STATE_RACING <= self._state:
            out.append(_flag_popup(field, ("green", "GREEN FLAG", "Race start", "Green flag, race is on."), 80))
        if self._edge(field, "white", flags & FLAG_WHITE):
            out.append(_flag_popup(field, ("white", "FINAL LAP", "White flag", "White flag. Last lap."), 90))
        if self._edge(field, "caution", flags & (FLAG_CAUTION | FLAG_CAUTION_WAVING)):
            out.append(_flag_popup(field, ("caution", "FULL COURSE YELLOW", "Caution", "Full course yellow."), 80))
        yellow = self._edge(field, "yellow", flags & (FLAG_YELLOW | FLAG_YELLOW_WAVING))
        if yellow and "caution" not in self._latched and "checkered" not in self._latched:
            out.append(_flag_popup(field, ("yellow", "YELLOW FLAG", "Yellow ahead", "Yellow flag ahead."), 55))
        if self._edge(field, "checkered", flags & FLAG_CHECKERED):
            out.append(self._checkered(field))
        return out + self._finish(field, grid)

    def _edge(self, field: Field, name: str, bits: int) -> bool:
        """True on the frame a flag comes on after being off for CLEAR_S."""
        now = field.frame.session_time
        seen = self._latched.get(name)
        if bits:
            self._latched[name] = now
            return seen is None
        if seen is not None and now - seen >= self.CLEAR_S:
            del self._latched[name]
        return False

    def _checkered(self, field: Field) -> Popup:
        order = field.my_class()
        me = field.me
        self._finish_lap = None if me is None or me.pos == 1 else me.car.lap_completed
        winner = order[0].driver.surname if order else "Leader"
        return _flag_popup(field, ("checkered", "CHECKERED FLAG", f"{winner} wins", f"Checkered flag. {winner} wins."), 85)

    def _finish(self, field: Field, grid: Mapping[int, int]) -> list[Popup]:
        me = field.me
        if me is None or self._finished or "checkered" not in self._latched:
            return []
        if self._finish_lap is not None and me.car.lap_completed <= self._finish_lap:
            return []
        self._finished = True
        start = grid.get(me.car.idx)
        moved = "" if start is None else f"Started P{start} · {start - me.pos:+d}"
        return [Popup(key="finish", kind="finish", priority=100, tag="FINISH", title=f"P{me.pos} for {me.driver.short}",
                      detail=moved, line=f"Checkered. P{me.pos}.", created=field.frame.session_time, max_wait=30.0)]


def _flag_popup(field: Field, words: tuple[str, str, str, str], priority: int) -> Popup:
    """`words` is (kind, tag, title, spoken line)."""
    kind, tag, title, line = words
    detail = weather_text(field.frame.weather) if kind == "green" else ""
    return Popup(key=kind, kind=kind, priority=priority, tag=tag, title=title, detail=detail, line=line,
                 created=field.frame.session_time, max_wait=10.0)
