"""Learning a track's shape, saving it, and placing cars; and the record question."""

import math
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from broadcast.ask import NO, answer_means_record
from broadcast.telemetry import frame_from_vars
from broadcast.trackmap import POINTS, SIZE, MapStore, MapWatch, draw, flash_marks, place, shape_of
from broadcast.trouble import TroubleWatch
from tests.factory import car, field_of, make_info, make_vars

if TYPE_CHECKING:
    from pathlib import Path

    from broadcast.standings import Field

LAP_S = 60.0
SPEED = 2 * math.pi * 300 / LAP_S  # a 300 m circle, driven clockwise


def circle(now: float, *, pit: bool = False) -> Field:
    progress = 1.9 + now / LAP_S
    info = replace(make_info(2), track_id=7)
    return field_of({0: car(progress, pit=pit), 1: car(progress - 0.25)}, info, SessionTime=100.0 + now,
                    YawNorth=2 * math.pi * progress, VelocityX=SPEED, VelocityY=0.0)


def drive(watch: MapWatch, seconds: float, pit_at: float = -1.0) -> None:
    for step in range(int(seconds * 10)):
        watch.update(circle(step / 10, pit=abs(step / 10 - pit_at) < 0.05), {})


def test_one_lap_teaches_the_shape() -> None:
    watch = MapWatch(None)
    drive(watch, 60.0)
    early = watch.shape
    assert early is None  # the first full lap isn't done yet
    drive(watch, 75.0)
    shape = watch.shape
    assert shape is not None
    assert len(shape) == POINTS
    for x, y in shape:  # a circle of radius SIZE / 2
        assert math.hypot(x - SIZE / 2, y - SIZE / 2) == pytest.approx(SIZE / 2, rel=0.03)


def test_a_lap_through_the_pits_teaches_nothing() -> None:
    watch = MapWatch(None)
    drive(watch, 68.0, pit_at=40.0)
    assert watch.shape is None


def test_shapes_that_do_not_close_are_refused() -> None:
    straight = [(i / 100, float(i * 10), 0.0) for i in range(101)]
    assert shape_of(straight) is None
    assert shape_of(straight[:5]) is None


def test_a_saved_shape_is_used_at_once_and_a_bad_file_is_ignored(tmp_path: Path) -> None:
    store = MapStore(tmp_path / "tracks")
    assert store.load(7) is None
    drive(MapWatch(store), 75.0)
    watch = MapWatch(store)
    drawn = watch.update(circle(0.0), {1: "REPAIR"})
    assert drawn is not None
    cars = drawn["cars"]
    assert isinstance(cars, list)
    assert [c["kind"] for c in cars] == ["car", "me"] or [c["kind"] for c in cars] == ["lead", "me"]
    assert [c["flash"] for c in cars] == ["repair", None]
    (tmp_path / "tracks" / "7.json").write_text("[[1, 2]]", encoding="utf-8")
    assert store.load(7) is None
    (tmp_path / "tracks" / "7.json").write_text("{", encoding="utf-8")
    assert store.load(7) is None


def test_place_follows_the_shape() -> None:
    square = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))
    assert place(square, 0.125) == (5.0, 0.0)
    assert place(square, 1.0) == (0.0, 0.0)
    with pytest.raises(ValueError, match="can't place"):
        place(square, -0.1)


def test_old_recordings_have_no_motion() -> None:
    assert frame_from_vars(make_vars({0: car(1.5)})).motion is None


def test_only_a_clear_no_skips_recording() -> None:
    assert not answer_means_record(f"{NO}\r\n")
    assert answer_means_record("6\r\n")
    assert answer_means_record("-1\r\n")  # nobody answered


def test_a_car_in_the_pits_never_flashes() -> None:
    square = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))
    cars = draw(circle(0.0, pit=True), square, {0: "BLACK", 1: "BLACK"})["cars"]
    assert isinstance(cars, list)
    assert [c["flash"] for c in cars] == ["black", None]  # the player, in the pits, is drawn last


def test_flash_marks_put_flags_over_yellow_and_skip_blue() -> None:
    assert flash_marks({1: "BLACK", 2: "BLUE", 3: "BLUE"}, frozenset({1, 2})) == {1: "BLACK", 2: "YELLOW"}


def trouble_at(watch: TroubleWatch, spots: list[float]) -> list[frozenset[int]]:
    """Car 1 at each spot, half a second apart; car 0 drives normally (a 90 s lap)."""
    found = []
    for step, spot in enumerate(spots):
        cars = {0: car(2.0 + step * 0.5 / 90), 1: car(spot)}
        found.append(watch.update(field_of(cars, make_info(2), SessionTime=100.0 + step * 0.5)))
    return found


def test_a_car_that_stops_is_in_trouble_until_it_gets_going() -> None:
    moving = [2.5 + step * 0.5 / 90 for step in range(4)]
    stopped = [moving[-1]] * 6
    again = [moving[-1] + step * 0.5 / 90 for step in range(1, 3)]
    found = trouble_at(TroubleWatch(), moving + stopped + again)
    assert found[3] == frozenset()
    assert found[9] == frozenset({1})
    assert found[-1] == frozenset()


def test_a_car_waiting_on_the_grid_is_not_in_trouble() -> None:
    assert trouble_at(TroubleWatch(), [1.9] * 10)[-1] == frozenset()
