"""Lap times beside the tower: when they appear and their colour (Chris, 12-03)."""

from dataclasses import replace

import pytest

from broadcast.laps import SHOW_S, LapTime, LapWatch, _class_best
from broadcast.telemetry import FLAG_CAUTION, SURFACE_IN_PIT_STALL
from broadcast.tower import Highlights, build_tower
from tests.factory import CarSpec, car, field_of, make_info

RIVAL_BEST = 88.0


class Track:
    """Drives car 0 lap by lap past a rival whose best lap is RIVAL_BEST."""

    def __init__(self, *, race: bool = True) -> None:
        self.watch = LapWatch()
        self.now = 100.0
        self.race = race
        self.spec = car(1.1)
        self.look()

    def look(self, flags: int = 0) -> dict[int, LapTime]:
        info = make_info(2, race=self.race)
        rival = car(9.5, best=RIVAL_BEST)
        self.watch.update(field_of({0: self.spec, 1: rival}, info, SessionTime=self.now, SessionFlags=flags))
        return self.watch.recent(self.now)

    def middle(self, flags: int = 0, **changes: object) -> None:
        """Something happens part-way round the lap, then it's over."""
        normal = self.spec
        self.spec = replace_spec(normal, changes)
        self.look(flags)
        self.spec = normal
        self.look()

    def lap(self, seconds: float) -> str | None:
        """Finish a lap; the time arrives 1.5 s after the line. Returns its colour, None when nothing shows."""
        self.now += 90.0
        done = self.spec.lap_completed + 1
        self.spec = replace(self.spec, lap=done + 1, lap_completed=done)
        assert 0 not in self.look()
        self.now += 1.5
        self.spec = replace(self.spec, last=seconds)
        shown = self.look().get(0)
        return None if shown is None else shown.kind


def replace_spec(spec: CarSpec, changes: dict[str, object]) -> CarSpec:
    """The spec in the pits: the only changes these tests make."""
    pit, surface = changes.get("pit", spec.pit), changes.get("surface", spec.surface)
    assert isinstance(pit, bool)
    assert isinstance(surface, int)
    return replace(spec, pit=pit, surface=surface)


def test_colours_over_a_stint() -> None:
    track = Track()
    assert track.lap(95.0) == "plain"  # the standing start
    assert track.lap(91.0) == "plain"  # nothing in the stint to compare with
    assert track.lap(90.5) == "green"
    assert track.lap(90.8) == "yellow"
    assert track.lap(87.9) == "purple"
    assert track.lap(88.5) == "yellow"


def test_a_pit_stop_starts_a_new_stint() -> None:
    track = Track()
    for seconds in (95.0, 90.0, 90.1):
        track.lap(seconds)
    track.middle(pit=True, surface=SURFACE_IN_PIT_STALL)
    assert track.lap(120.0) == "plain"
    assert track.lap(92.0) == "plain"
    assert track.lap(91.5) == "green"  # slower than the first stint's best


def test_a_drive_through_keeps_the_stint() -> None:
    track = Track()
    for seconds in (95.0, 90.0):
        track.lap(seconds)
    track.middle(pit=True)
    assert track.lap(110.0) == "plain"
    assert track.lap(90.5) == "yellow"


def test_a_caution_lap_is_plain_and_not_the_best() -> None:
    track = Track()
    for seconds in (95.0, 90.0):
        track.lap(seconds)
    track.middle(flags=FLAG_CAUTION)
    assert track.lap(130.0) == "plain"
    assert track.lap(90.5) == "yellow"


def test_a_lap_that_does_not_count_shows_nothing() -> None:
    track = Track()
    track.lap(95.0)
    assert track.lap(-1.0) is None
    assert track.lap(91.0) == "plain"


def test_the_time_goes_away() -> None:
    track = Track()
    track.lap(95.0)
    assert 0 in track.watch.recent(track.now + SHOW_S)
    assert track.watch.recent(track.now + SHOW_S + 0.1) == {}


def test_a_time_with_no_finished_lap_shows_nothing() -> None:
    track = Track()
    track.spec = replace(track.spec, last=93.0)  # a reconnect: the old time comes back
    assert track.look() == {}


def test_the_tower_row_carries_the_lap() -> None:
    tower = build_tower(field_of({0: car(3.5), 1: car(3.4)}, make_info(2)), {},
                        Highlights(laps={1: LapTime(93.614, "purple")}))
    rows = tower["rows"]
    assert isinstance(rows, list)
    assert [r["lap"] for r in rows] == [None, {"text": "1:33.614", "kind": "purple"}]


def test_a_class_best_must_be_positive() -> None:
    with pytest.raises(ValueError, match="no cars"):
        _class_best(())
