"""Sector times and the battle popup's comparison."""

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from broadcast.popups import SECTORS_SHOW_S, Popup
from broadcast.sectors import SectorBook, compare
from broadcast.session import THIRDS, parse_session_yaml, session_from_dict
from tests.factory import car, field_of, make_info
from tests.test_telemetry_session import RAW_YAML

if TYPE_CHECKING:
    from broadcast.standings import Field

STEP_S = 0.5


def field_at(now: float, *, pit: bool = False) -> Field:
    """Car 0 laps in 90 s and car 1 in 90.9 s, both at an even speed."""
    cars = {0: car(1.9 + now / 90, pit=pit), 1: car(1.9 + now / 90.9)}
    return field_of(cars, make_info(2), SessionTime=100.0 + now)


def run(book: SectorBook, seconds: float, pit_at: float = -1.0) -> Field:
    field = field_at(0.0)
    for step in range(int(seconds / STEP_S)):
        now = step * STEP_S
        field = field_at(now, pit=now == pit_at)
        book.update(field)
    return field


def test_sector_times_are_interpolated() -> None:
    book = SectorBook()
    run(book, 300.0)
    laps = book.laps(0)
    assert [lap.lap for lap in laps] == [2, 3, 4]
    for lap in laps:
        assert lap.times == pytest.approx((30.0, 30.0, 30.0), abs=0.01)
    assert sum(book.laps(1)[0].times) == pytest.approx(90.9, abs=0.01)


def test_a_lap_with_a_pit_visit_does_not_count() -> None:
    book = SectorBook()
    run(book, 300.0, pit_at=150.0)  # on lap 3
    assert [lap.lap for lap in book.laps(0)] == [2, 4]


def test_a_position_jump_spoils_the_lap() -> None:
    book = SectorBook()
    for step in range(600):
        now = step * STEP_S
        if not 140.0 <= now < 144.0:  # a 4 s network gap on lap 3
            book.update(field_at(now))
    assert [lap.lap for lap in book.laps(0)] == [2, 4]


def test_compare_marks_the_faster_car() -> None:
    book = SectorBook()
    field = run(book, 300.0)
    me, rival = field.me, field.my_class()[1]
    assert me is not None
    table = compare(book, me, rival)
    assert table is not None
    assert table["columns"] == ["S1", "S2", "S3", "LAP"]
    rows = table["rows"]
    assert isinstance(rows, list)
    assert rows[0]["lap"] == "Lap 2"
    assert rows[0]["cells"][0] == {"who": "me", "text": "0.30"}
    assert rows[0]["cells"][3] == {"who": "me", "text": "0.90"}
    assert compare(SectorBook(), me, rival) is None
    with pytest.raises(ValueError, match="two different cars"):
        compare(book, me, me)


def test_sector_starts_come_from_the_session_or_fall_back_to_thirds() -> None:
    plain = session_from_dict(parse_session_yaml(RAW_YAML.encode("cp1252")))
    assert plain.sectors == THIRDS
    extra = "SplitTimeInfo:\n Sectors:\n - SectorStartPct: 0.0\n - SectorStartPct: {}\n"
    good = parse_session_yaml((RAW_YAML + extra.format("0.4")).encode("cp1252"))
    assert session_from_dict(good).sectors == (0.0, 0.4)
    bad = parse_session_yaml((RAW_YAML + extra.format("0.001")).encode("cp1252"))
    assert session_from_dict(bad).sectors == THIRDS


def test_a_popup_with_a_table_stays_longer() -> None:
    plain = Popup(key="k", kind="battle", priority=1, tag="t", title="t", detail="d", line="l", created=0.0)
    assert replace(plain, sectors={"rows": []}).seconds == SECTORS_SHOW_S > plain.seconds
