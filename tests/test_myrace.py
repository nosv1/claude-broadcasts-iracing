"""The popups about the player's own race."""

from dataclasses import replace
from typing import TYPE_CHECKING

from broadcast.myrace import MyRaceWatch, PaceBook, ir_text, projected_position
from broadcast.telemetry import FLAG_CAUTION
from tests.factory import CarSpec, car, field_of, make_info

if TYPE_CHECKING:
    from broadcast.popups import Popup
    from broadcast.session import SessionInfo
    from broadcast.standings import Field

TOTAL_LAPS = 12


def lap_info(count: int) -> SessionInfo:
    return replace(make_info(count), laps={0: TOTAL_LAPS})


def timed(progress: float, last: float, *, pit: bool = False) -> CarSpec:
    return replace(car(progress, pit=pit), last=last)


def two_cars(lap: int, *, pit: bool = False, flags: int = 0) -> Field:
    """The player 3 s (a thirtieth of a lap) behind car 1 and a second a lap quicker; lap times vary a little."""
    wiggle = lap * 0.001
    cars = {0: timed(lap + 0.1, 89.0 + wiggle, pit=pit), 1: timed(lap + 0.1 + 3 / 90, 90.0 + wiggle)}
    return field_of(cars, lap_info(2), SessionTime=lap * 90.0, SessionFlags=flags)


def test_pace_needs_four_clean_laps() -> None:
    book = PaceBook()
    for lap in range(2, 5):
        book.update(two_cars(lap))
    assert book.pace(0) is None
    book.update(two_cars(5))
    pace = book.pace(0)
    assert pace is not None
    assert 89.0 < pace < 89.1


def test_caution_and_pit_laps_do_not_count() -> None:
    book = PaceBook()
    for lap in range(2, 7):
        book.update(two_cars(lap))
    book.update(two_cars(7, flags=FLAG_CAUTION))
    assert book.pace(0) is None  # everything before the caution is gone
    for lap in range(8, 12):
        book.update(two_cars(lap, pit=lap == 9))
    assert book.pace(0) is None


def test_projection_passes_a_slower_car_and_ignores_noise() -> None:
    book = PaceBook()
    for lap in range(2, 7):
        book.update(two_cars(lap))
    field = two_cars(6)
    me = field.me
    assert me is not None
    assert me.pos == 2
    assert projected_position(field.my_class(), me, 90.0 * 6, book) == 1  # 6 s gained, 3 s needed
    assert projected_position(field.my_class(), me, 90.0, book) == 2  # one lap is not enough
    assert ir_text(field, 1).startswith("iRating +")


def popups(watch: MyRaceWatch, laps: range, grid: dict[int, int]) -> list[Popup]:
    found: list[Popup] = []
    for lap in laps:
        found += watch.update(two_cars(lap), grid)
    return found


def test_my_race_popups_over_a_race() -> None:
    found = popups(MyRaceWatch(), range(1, TOTAL_LAPS + 1), {0: 2, 1: 1})
    kinds = [p.kind for p in found]
    assert kinds[0] == "lap_one"
    assert found[0].title == "Still P2"
    assert kinds.count("recap") == 1  # the place never changed, so one is enough
    projected = [p for p in found if p.kind == "projected"]
    assert projected[0].title == "On pace for P1"
    assert "Now P2" in projected[0].detail


def test_joining_mid_race_skips_the_lap_one_popup() -> None:
    found = popups(MyRaceWatch(), range(4, 6), {0: 2, 1: 1})
    assert "lap_one" not in [p.kind for p in found]
