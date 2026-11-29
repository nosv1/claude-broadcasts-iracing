"""The timing tower: the row rules Chris set on 11-29, the gap rows, the iRating line and the text."""

import pytest

from broadcast.irating import break_even_position, change_at, expected_score
from broadcast.standings import Gap, build_field, gap_between
from broadcast.telemetry import STATE_CHECKERED, frame_from_vars
from broadcast.tower import TOWER_ROWS, Highlights, build_tower, gap_text, lap_time_text, select_rows
from tests.factory import car, field_of, line_up, make_info, make_vars


def test_small_field_shows_everyone() -> None:
    assert select_rows(8, 5, 4) == list(range(8))


def test_inside_top_11_shows_p1_to_p11() -> None:
    assert select_rows(24, 10, 15) == list(range(11))
    assert select_rows(24, None, 0) == list(range(11))


def test_deep_in_field_shows_top3_ir_and_window() -> None:
    # P18 with the iRating line at P9: P1-3, P9, P15-21.
    assert select_rows(24, 17, 9) == [0, 1, 2, 8, 14, 15, 16, 17, 18, 19, 20]


def test_ir_inside_window_backfills_behind() -> None:
    # The iR car is already in the window, so the window grows behind the player to keep 11 rows.
    rows = select_rows(24, 17, 16)
    assert len(rows) == TOWER_ROWS
    assert rows[-1] == 21


def test_last_place_window_slides_ahead() -> None:
    rows = select_rows(24, 23, 9)
    assert rows == [0, 1, 2, 8, 17, 18, 19, 20, 21, 22, 23]


def test_select_rows_refuses_a_player_outside_the_field() -> None:
    with pytest.raises(ValueError, match="outside"):
        select_rows(10, 12, 0)


def test_text_formats() -> None:
    assert lap_time_text(93.614) == "1:33.614"
    assert lap_time_text(-1) == "—"
    assert gap_text(Gap(0, 0.44)) == "+0.4"
    assert gap_text(Gap(1, None)) == "+1 LAP"
    assert gap_text(Gap(3, None)) == "+3 LAPS"


def test_gap_between_uses_estimated_time_and_wraps_the_line() -> None:
    cars = frame_from_vars(make_vars({0: car(5.02), 1: car(4.98), 2: car(6.5), 3: car(4.9)})).cars
    gap = gap_between(cars[0], cars[1], 90.0)
    assert gap.laps == 0
    assert gap.seconds is not None
    assert abs(gap.seconds - 3.6) < 1e-6
    assert gap_between(cars[2], cars[3], 90.0) == Gap(1, None)
    with pytest.raises(ValueError, match="positive"):
        gap_between(cars[0], cars[1], 0.0)


def test_irating_estimate() -> None:
    even = [2000] * 24
    assert break_even_position(even, 0) == 12
    assert abs(expected_score(even, 0) - 11.5) < 1e-9
    assert change_at(even, 0, 1) > 0 > change_at(even, 0, 24)
    strong = [4000] + [1500] * 23
    assert break_even_position(strong, 0) < 6
    with pytest.raises(ValueError, match="outside"):
        change_at(even, 0, 25)


def test_tower_deep_in_field() -> None:
    info = make_info(24)
    cars = line_up(24, 0.01)
    cars = {i: cars[23 - i] for i in range(24)}  # the player (CarIdx 0) runs last
    tower = build_tower(field_of(cars, info), {}, Highlights())
    rows = tower["rows"]
    assert isinstance(rows, list)
    car_rows = [r for r in rows if r["kind"] == "car"]
    skips = [r for r in rows if r["kind"] == "gap"]
    assert len(car_rows) == TOWER_ROWS
    assert len(skips) == 2
    assert car_rows[0]["gap"] == "Leader"
    assert car_rows[-1]["me"] is True
    assert car_rows[-1]["pos"] == "24"
    assert sum(1 for r in car_rows if r["ir"]) == 1  # equal ratings: the line sits under P12
    assert skips[0]["text"] == "+8.1"  # P3 to P12 is nine gaps of 0.9 s
    assert tower["header"] == "Lap 3 · 10:00 left"
    assert tower["ir"] is not None


def test_tower_marks_pit_out_lapped_and_fights() -> None:
    info = make_info(4)
    cars = {0: car(3.5), 1: car(3.4, pit=True), 2: car(2.2), 3: car(3.3, surface=-1)}
    tower = build_tower(field_of(cars, info), {0: 2, 1: 1}, Highlights(fights=frozenset({0, 1})))
    rows = tower["rows"]
    assert isinstance(rows, list)
    by_name = {r["name"]: r for r in rows}
    assert by_name["D. Name1"]["gap"] == "PIT"
    assert by_name["D. Name1"]["fight"] is True
    assert by_name["D. Name2"]["gap"] == "+1 LAP"
    assert by_name["D. Name3"]["gap"] == "OUT"
    assert by_name["D. Name3"]["pos"] == "4"
    assert by_name["D. Name0"]["delta"] == 1  # started P2, now P1


def test_tower_outside_a_race_shows_best_laps() -> None:
    info = make_info(3, race=False)
    cars = {0: car(2.1, best=92.5, position=2), 1: car(1.5, best=91.25, position=1), 2: car(3.0, position=3)}
    tower = build_tower(field_of(cars, info), {}, Highlights())
    rows = tower["rows"]
    assert isinstance(rows, list)
    assert [r["gap"] for r in rows] == ["1:31.250", "+1.250", "—"]
    assert tower["label"] == "BEST LAP"
    assert str(tower["header"]).startswith("Practice")


def test_tower_multiclass_shows_other_leaders() -> None:
    info = make_info(4, classes={2: 2, 3: 2})
    cars = {0: car(3.5), 1: car(3.4), 2: car(3.6), 3: car(3.1)}
    tower = build_tower(field_of(cars, info), {}, Highlights())
    rows, classes = tower["rows"], tower["classes"]
    assert isinstance(rows, list)
    assert isinstance(classes, list)
    assert len(rows) == 2
    assert classes[0]["leader"] == "D. Name2"
    assert classes[0]["gap"] == "9.0 ahead"


def test_tower_after_the_flag_uses_official_order() -> None:
    info = make_info(2)
    values = make_vars({0: car(5.1, position=2), 1: car(5.0, position=1)}, SessionState=STATE_CHECKERED)
    tower = build_tower(build_field(frame_from_vars(values), info), {}, Highlights())
    rows = tower["rows"]
    assert isinstance(rows, list)
    assert rows[0]["name"] == "D. Name1"
    assert tower["header"] == "Finish"
