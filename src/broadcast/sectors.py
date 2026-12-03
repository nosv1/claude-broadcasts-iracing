"""Sector times for every car, and the battle popup's comparison of two cars over their last few laps (Chris, 12-02).

iRacing gives lap times for other cars but not sector times. These are worked out from each car's position around the
lap: the moment it crossed a sector line is interpolated between two telemetry frames.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from broadcast.standings import Field, Standing
    from broadcast.telemetry import Car

type Json = dict[str, object]

LAPS_KEPT = 4
FROM_LAP = 2  # lap 1 starts from the grid, so its times can't be compared
LAPS_SHOWN = 3
# A bigger jump than this between frames is a network gap or a tow: that lap's times can't be trusted.
MAX_STEP = 0.02
# Smaller differences than this are inside the measuring error: call it even.
EVEN_S = 0.02


@dataclass(slots=True)
class _Track:
    """One car's lap in progress. `times` holds its finished sectors; `since` is when the current sector began."""

    time: float
    pct: float
    since: float | None = None
    times: list[float] | None = None
    clean: bool = False
    lap: int = -1


@dataclass(frozen=True, slots=True)
class LapSectors:
    """One finished lap: its sector times, in order."""

    lap: int
    times: tuple[float, ...]


class SectorBook:
    """Each car's last few clean laps by sector. Laps touched by the pits, a caution or a position jump don't count."""

    def __init__(self) -> None:
        self._tracks: dict[int, _Track] = {}
        self._laps: dict[int, list[LapSectors]] = {}
        self._starts: tuple[float, ...] = ()

    def laps(self, idx: int) -> tuple[LapSectors, ...]:
        """The car's recent clean laps, oldest first."""
        return tuple(self._laps.get(idx, ()))

    def update(self, field: Field) -> None:
        """Follow every car through its sectors."""
        if field.info.sectors != self._starts:
            self._starts = field.info.sectors
            self._tracks.clear()
            self._laps.clear()
        for car in (s.car for group in field.classes.values() for s in group):
            if not car.in_world or not 0 <= car.lap_pct <= 1:
                self._tracks.pop(car.idx, None)
                continue
            usable = field.racing and not field.caution and not car.on_pit_road
            self._follow(car, field.frame.session_time, usable=usable)

    def _follow(self, car: Car, now: float, *, usable: bool) -> None:
        track = self._tracks.get(car.idx)
        if track is None:
            self._tracks[car.idx] = _Track(time=now, pct=car.lap_pct)
            return
        step = car.lap_pct - track.pct
        wrapped = step < -0.5
        step += 1.0 if wrapped else 0.0
        if not usable or not 0 <= step <= MAX_STEP:
            track.clean = False
        if 0 < step <= MAX_STEP and now > track.time:
            self._cross(car, track, (now, step))
        track.time, track.pct = now, car.lap_pct

    def _cross(self, car: Car, track: _Track, moved: tuple[float, float]) -> None:
        """Close the sector if the car passed a line during this step (steps are shorter than any sector)."""
        now, step = moved
        for number, start in enumerate(self._starts):
            past = (track.pct + step) - (start if start > track.pct else start + 1.0)
            if past < 0:
                continue
            at = now - (now - track.time) * past / step
            if track.since is not None and track.times is not None:
                track.times.append(at - track.since)
            track.since = at
            if number == 0:
                self._finish(car.idx, track)
            elif number == 1:
                track.lap = car.lap
            return

    def _finish(self, idx: int, track: _Track) -> None:
        whole = track.times is not None and len(track.times) == len(self._starts)
        if track.clean and whole and track.times is not None and track.lap >= FROM_LAP:
            done = LapSectors(lap=track.lap, times=tuple(track.times))
            self._laps[idx] = [*self._laps.get(idx, []), done][-LAPS_KEPT:]
        track.times, track.clean = [], True


def _cell(mine: float, theirs: float) -> Json:
    gap = theirs - mine
    if abs(gap) < EVEN_S:
        return {"who": "even", "text": "="}
    return {"who": "me" if gap > 0 else "rival", "text": f"{abs(gap):.2f}"}


def compare(book: SectorBook, me: Standing, rival: Standing) -> Json | None:
    """Who was faster, where, and by how much, for the last laps both cars ran clean; None when there are none."""
    if me.car.idx == rival.car.idx:
        raise ValueError("a battle needs two different cars")
    theirs = {lap.lap: lap.times for lap in book.laps(rival.car.idx)}
    both = [(lap, theirs[lap.lap]) for lap in book.laps(me.car.idx) if lap.lap in theirs]
    if not both:
        return None
    rows: list[Json] = []
    for lap, other in both[-LAPS_SHOWN:]:
        cells = [_cell(a, b) for a, b in zip(lap.times, other, strict=True)]
        rows.append({"lap": f"Lap {lap.lap}", "cells": [*cells, _cell(sum(lap.times), sum(other))]})
    columns = [f"S{n}" for n in range(1, len(both[0][1]) + 1)]
    return {"me": me.driver.surname, "rival": rival.driver.surname, "columns": [*columns, "LAP"], "rows": rows}
