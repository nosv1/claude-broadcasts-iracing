"""The popup queue and the detectors that feed it."""

import pytest

from broadcast.detectors import BattleWatch, ClosingWatch, FastestLapWatch, FlagWatch, PitWatch
from broadcast.popups import MAX_QUEUED, MIN_GAP_S, SHOW_S, Popup, PopupQueue
from broadcast.sectors import SectorBook
from broadcast.telemetry import FLAG_CAUTION, FLAG_CHECKERED, FLAG_WHITE, FLAG_YELLOW, STATE_RACING
from tests.factory import car, field_of, make_info


def popup(key: str, priority: int, created: float = 0.0, max_wait: float = 15.0) -> Popup:
    return Popup(key=key, kind="test", priority=priority, tag=key.upper(), title="t", detail="d", line="l",
                 created=created, max_wait=max_wait)


def test_queue_shows_highest_priority_then_waits_the_gap() -> None:
    queue = PopupQueue()
    queue.push(popup("low", 10))
    queue.push(popup("high", 90))
    first = queue.update(0.0)
    assert first is not None
    assert first["tag"] == "HIGH"
    end = SHOW_S["short"]
    assert queue.update(end - 0.1) == first
    assert queue.update(end + 0.1) is None  # the quiet gap
    second = queue.update(end + MIN_GAP_S + 0.1)
    assert second is not None
    assert second["tag"] == "LOW"
    assert second["id"] != first["id"]


def test_queue_drops_stale_and_duplicate_popups() -> None:
    queue = PopupQueue()
    queue.push(popup("old", 50, created=0.0, max_wait=5.0))
    assert queue.update(10.0) is None
    queue.push(popup("same", 50, created=10.0))
    queue.push(popup("same", 50, created=11.0))
    assert queue.update(12.0) is not None
    assert queue.update(12.0 + SHOW_S["short"] + MIN_GAP_S + 1) is None  # the duplicate was replaced, not added


def test_queue_is_capped() -> None:
    queue = PopupQueue()
    for i in range(MAX_QUEUED + 5):
        queue.push(popup(f"p{i}", i))
    shown = queue.update(0.0)
    assert shown is not None
    assert shown["tag"] == f"P{MAX_QUEUED + 4}"
    assert len(queue._waiting) == MAX_QUEUED - 1
    with pytest.raises(ValueError, match="non-negative"):
        queue.push(popup("bad", -1))


def test_battle_needs_two_laps_and_has_hysteresis() -> None:
    info = make_info(2)
    watch = BattleWatch(SectorBook())
    called = []
    # Car 1 sits 0.5 s behind car 0 (0.5 / 90 of a lap) for three laps.
    for step in range(31):
        lead = 2.0 + step * 0.1
        called += watch.update(field_of({0: car(lead), 1: car(lead - 0.5 / 90)}, info, SessionTime=float(step)))
    assert len(called) == 1
    assert called[0].kind == "battle"
    assert called[0].tag == "BATTLE FOR P1"
    assert watch.fights == frozenset({0, 1})
    # 1.2 s keeps the battle on; 1.4 s ends it.
    watch.update(field_of({0: car(6.0), 1: car(6.0 - 1.2 / 90)}, info, SessionTime=40.0))
    assert watch.fights == frozenset({0, 1})
    watch.update(field_of({0: car(6.1), 1: car(6.1 - 1.4 / 90)}, info, SessionTime=41.0))
    assert watch.fights == frozenset()


def test_battles_only_for_the_player_and_never_under_caution() -> None:
    info = make_info(3)
    others, caution = BattleWatch(SectorBook()), BattleWatch(SectorBook())
    found = []
    for step in range(31):
        lead = 2.0 + step * 0.1
        far = {0: car(lead - 0.3), 1: car(lead), 2: car(lead - 0.5 / 90)}
        found += others.update(field_of(far, info, SessionTime=float(step)))
        near = {0: car(lead), 1: car(lead - 0.5 / 90), 2: car(lead - 0.3)}
        found += caution.update(field_of(near, info, SessionTime=float(step), SessionFlags=FLAG_CAUTION))
    assert found == []
    assert others.fights == frozenset({1, 2})  # still marked on the tower
    assert caution.fights == frozenset()


def test_catching_needs_two_laps_of_closing() -> None:
    info = make_info(2)
    watch = ClosingWatch(ahead=True)
    called = []
    # The player (CarIdx 0) is behind car 1 by 3.0, 2.6, 2.2 s at the line on laps 3-5.
    for lap, gap in ((3, 3.0), (4, 2.6), (5, 2.2)):
        me = car(lap + 0.001)
        ahead = car(lap + 0.001 + gap / 90)
        called += watch.update(field_of({0: me, 1: ahead}, info, SessionTime=lap * 90.0))
    assert len(called) == 1
    assert called[0].kind == "catching"
    assert called[0].title == "P1 Name1"
    assert "0.4 s/lap" in called[0].detail


def test_pit_stop_reports_stationary_time() -> None:
    info = make_info(2)
    watch = PitWatch()
    frames = [car(3.4)] + [car(3.42, pit=True)] * 6 + [car(3.45)]
    called = []
    for step, spec in enumerate(frames):
        called += watch.update(field_of({0: car(4.0), 1: spec}, info, SessionTime=100.0 + step))
    assert len(called) == 1
    assert called[0].title == "Name1 pits"
    assert "stopped 5.0 s" in called[0].detail
    assert "P2" in called[0].detail


def test_flags_show_on_the_tower_without_popups() -> None:
    info = make_info(2)
    watch = FlagWatch()
    shown, found = [], []
    for step, flags in enumerate([0, FLAG_WHITE, 0, FLAG_WHITE, FLAG_YELLOW, 0, 0, 0, 0, 0]):
        found += watch.update(field_of({0: car(3.5), 1: car(3.4)}, info, SessionTime=float(step),
                                       SessionFlags=flags), {})
        shown.append(watch.flag)
    assert found == []
    # White outranks yellow; a flag lasts until it has been off for 3 s.
    assert shown == [None, "white", "white", "white", "white", "white", "yellow", None, None, None]


def test_green_then_checkered_and_the_finish_popup() -> None:
    info = make_info(2)
    watch = FlagWatch()
    cars = {0: car(3.5), 1: car(3.4)}
    found = watch.update(field_of(cars, info, SessionState=STATE_RACING - 1), {})
    shown = []
    found += watch.update(field_of(cars, info, SessionTime=101.0), {})
    shown.append(watch.flag)
    found += watch.update(field_of(cars, info, SessionTime=120.0), {})
    shown.append(watch.flag)
    found += watch.update(field_of(cars, info, SessionTime=900.0, SessionFlags=FLAG_CHECKERED), {0: 2})
    shown.append(watch.flag)
    assert shown == ["green", None, "checkered"]  # green shows for 10 s
    assert [p.kind for p in found] == ["finish"]  # the player led, so finished with the flag
    assert found[0].title == "P1 for D. Name0"
    assert found[0].detail == "Started P2 · +1"


def test_fastest_lap_waits_for_lap_three() -> None:
    info = make_info(2)
    watch = FastestLapWatch()
    assert watch.update(field_of({0: car(2.5, best=92.0), 1: car(2.4, best=93.0)}, info)) == []
    assert watch.update(field_of({0: car(2.6, best=91.0), 1: car(2.5, best=93.0)}, info)) == []  # lap 2: too early
    found = watch.update(field_of({0: car(4.1, best=90.5), 1: car(4.0, best=93.0)}, info))
    assert [p.kind for p in found] == ["fastest"]
    assert found[0].priority == 70


def test_far_cars_pit_without_a_popup() -> None:
    info = make_info(12)
    watch = PitWatch()
    found = []
    for step, pit in enumerate((False, True, True, False)):
        cars = {i: car(5.0 - i * 0.05) for i in range(12)}
        cars[11] = car(5.0 - 11 * 0.05 + step * 0.001, pit=pit)
        found += watch.update(field_of(cars, info, SessionTime=100.0 + step))
    assert found == []  # P12, far from the player (P1) and outside the top 3
