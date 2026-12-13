"""Driver marks (black, slowdown, meatball, tow), weather, the reconnect hold, dropouts, the grid, team names."""

from dataclasses import replace

import pytest

from broadcast.detectors import PitWatch
from broadcast.engine import OFFLINE, Engine
from broadcast.marks import MarkWatch, SwapWatch
from broadcast.run import HOLD_S, held
from broadcast.session import SessionInfo, parse_session_yaml, session_from_dict
from broadcast.telemetry import CAR_BLACK, CAR_FURLED, CAR_REPAIR, FLAG_BLUE, frame_from_vars
from broadcast.tower import Highlights, build_tower
from broadcast.weather import RainTrend, WeatherWatch, temperature, weather_text
from tests.factory import car, field_of, make_info, make_vars


def test_black_flag_on_the_player() -> None:
    info = make_info(2)
    watch = MarkWatch()
    field = field_of({0: car(3.5, flags=CAR_BLACK), 1: car(3.4)}, info)
    found = watch.update(field)
    assert [p.kind for p in found] == ["black"]
    assert found[0].priority == 85
    tower = build_tower(field, {}, Highlights(marks=watch.marks))
    rows = tower["rows"]
    assert isinstance(rows, list)
    assert rows[0]["gap"] == "BLACK"
    assert rows[0]["mark"] == "black"


def test_slowdown_needs_four_seconds_of_furled() -> None:
    info = make_info(2)
    watch = MarkWatch()
    kinds = []
    for t in range(6):
        kinds += [p.kind for p in watch.update(field_of({0: car(3.5, flags=CAR_FURLED), 1: car(3.4)}, info,
                                                        SessionTime=100.0 + t))]
    assert kinds == ["slow"]
    blink = MarkWatch()
    blink.update(field_of({0: car(3.5, flags=CAR_FURLED), 1: car(3.4)}, info, SessionTime=100.0))
    blink.update(field_of({0: car(3.5), 1: car(3.4)}, info, SessionTime=101.0))
    assert blink.marks == {}


def test_far_cars_get_a_mark_but_no_popup() -> None:
    info = make_info(12)
    watch = MarkWatch()
    cars = {i: car(5.0 - i * 0.05) for i in range(12)}
    cars[11] = car(5.0 - 11 * 0.05, flags=CAR_REPAIR)
    found = watch.update(field_of(cars, info))
    assert found == []
    assert watch.marks == {11: "REPAIR"}


def test_tow_is_a_jump_from_track_to_stall() -> None:
    info = make_info(2)
    watch = MarkWatch()
    watch.update(field_of({0: car(3.5), 1: car(3.4)}, info, SessionTime=100.0))
    found = watch.update(field_of({0: car(3.6), 1: car(3.4, surface=1, pit=True)}, info, SessionTime=101.5))
    assert [p.kind for p in found] == ["tow"]
    assert watch.marks == {1: "TOW"}
    # Driving down the pit lane into the stall is not a tow.
    lane = MarkWatch()
    lane.update(field_of({0: car(3.5), 1: car(3.4, surface=2, pit=True)}, info, SessionTime=100.0))
    lane.update(field_of({0: car(3.6), 1: car(3.4, surface=1, pit=True)}, info, SessionTime=101.0))
    assert lane.marks == {}


def test_player_tow_shows_the_countdown() -> None:
    info = make_info(2)
    watch = MarkWatch()
    field = field_of({0: car(3.5, surface=1, pit=True), 1: car(3.4)}, info, PlayerCarTowTime=45.0)
    found = watch.update(field)
    assert found[0].detail == "P1 · tow 0:45"
    rows = build_tower(field, {}, Highlights(marks=watch.marks))["rows"]
    assert isinstance(rows, list)
    assert rows[0]["gap"] == "TOW 0:45"


def test_rain_trend_needs_a_clear_change() -> None:
    trend = RainTrend()
    steady = [trend.update(10.0 * i, 0.52 - 0.0005 * i) for i in range(30)]
    assert set(steady) == {0}
    falling = [trend.update(300.0 + 10.0 * i, 0.50 - 0.01 * i) for i in range(19)]
    assert falling[-1] == -1
    assert [trend.update(490.0 + 10.0 * i, 0.32) for i in range(25)][-1] == 0
    assert trend.update(740.0, 0.45) == 1
    with pytest.raises(ValueError, match="backwards"):
        trend.update(700.0, 0.4)


def test_rain_trend_waits_for_a_minute_of_history() -> None:
    trend = RainTrend()
    assert [trend.update(10.0 * i, 0.1 * i) for i in range(6)] == [0] * 6
    assert trend.update(60.0, 0.6) == 1


def test_weather_text_shows_the_arrow() -> None:
    wet = frame_from_vars(make_vars({}, TrackWetness=6, Precipitation=0.524)).weather
    assert weather_text(wet, -1) == "Very Wet · Rain 52% ↓"
    with pytest.raises(ValueError, match="trend"):
        weather_text(wet, 2)


def test_weather_text_and_units() -> None:
    dry = frame_from_vars(make_vars({})).weather
    assert weather_text(dry) == "Dry · Track 25°C"
    wet = frame_from_vars(make_vars({}, TrackWetness=4, Precipitation=0.3, WeatherDeclaredWet=True)).weather
    assert weather_text(wet) == "Wet · Rain 30%"
    assert temperature(25.0, metric=False) == "77°F"


def test_weather_popups() -> None:
    info = make_info(2)
    watch = WeatherWatch()
    cars = {0: car(3.5), 1: car(3.4)}
    tags = []
    steps = [(-10, 1, 0.0, False), (0, 1, 0.0, False), (1, 1, 0.2, False), (2, 1, 0.2, True), (3, 4, 0.2, True),
             (40, 4, 0.2, True)]
    for t, wetness, rain, declared in steps:
        found = watch.update(field_of(cars, info, SessionTime=100.0 + t, TrackWetness=wetness, Precipitation=rain,
                                      WeatherDeclaredWet=declared))
        tags += [p.tag for p in found]
    assert tags == ["RAIN", "WET RACE", "TRACK GETTING WETTER"]


def test_pit_stop_notes_a_change_to_wets() -> None:
    info = make_info(2)
    watch = PitWatch()
    frames = [car(3.4)] + [car(3.42, pit=True)] * 3 + [car(3.45, tire=1)]
    found = []
    for step, spec in enumerate(frames):
        found += watch.update(field_of({0: car(4.0), 1: spec}, info, SessionTime=100.0 + step))
    assert found[0].detail.endswith("· on wets")


def test_held_tower_while_iracing_is_away() -> None:
    state: dict[str, object] = {"v": 1, "status": "live", "tower": {"header": "Lap 9"}, "popup": {"id": 3}}
    kept = held(state, 30.0)
    assert kept["tower"] == {"header": "Reconnecting…"}
    assert kept["popup"] is None
    assert held(state, HOLD_S + 1) == OFFLINE
    assert held(OFFLINE, 1.0) == OFFLINE


def test_a_network_blip_keeps_the_car_in_place() -> None:
    engine = Engine()
    info = make_info(3)
    engine.step(frame_from_vars(make_vars({0: car(3.5), 1: car(3.4), 2: car(3.3)}, SessionTime=100.0)), info)
    state = engine.step(frame_from_vars(make_vars({0: car(3.55), 2: car(3.35)}, SessionTime=101.0)), info)
    tower = state["tower"]
    assert isinstance(tower, dict)
    rows = tower["rows"]
    assert isinstance(rows, list)
    assert [r["name"] for r in rows] == ["D. Name0", "D. Name1", "D. Name2"]
    assert rows[1]["gap"] != "OUT"


def test_grid_from_qualifying_and_none_when_joining_late() -> None:
    cars = {0: car(3.5), 1: car(3.4)}
    with_quali = Engine().step(frame_from_vars(make_vars(cars)), make_info(2, grid={0: 2, 1: 1}))
    tower = with_quali["tower"]
    assert isinstance(tower, dict)
    rows = tower["rows"]
    assert isinstance(rows, list)
    assert rows[0]["delta"] == 1
    late = Engine().step(frame_from_vars(make_vars(cars)), make_info(2))
    late_tower = late["tower"]
    assert isinstance(late_tower, dict)
    late_rows = late_tower["rows"]
    assert isinstance(late_rows, list)
    assert {r["delta"] for r in late_rows} == {0}


def test_endurance_clock_shows_hours() -> None:
    field = field_of({0: car(3.5), 1: car(3.4)}, make_info(2), SessionTimeRemain=19810.0)
    tower = build_tower(field, {}, Highlights())
    assert tower["header"] == "Lap 3 · 5:30:10"


TEAM_YAML = b"""WeekendInfo:
 TrackDisplayName: Spa
 TeamRacing: 1
SessionInfo:
 Sessions:
 - SessionNum: 0
   SessionType: Race
QualifyResultsInfo:
 Results:
 - Position: 0
   ClassPosition: 0
   CarIdx: 1
 - Position: 1
   ClassPosition: 1
   CarIdx: 0
DriverInfo:
 DriverCarIdx: 0
 DriverTires:
 - TireIndex: 0
   TireCompoundType: "Hard"
 - TireIndex: 1
   TireCompoundType: "Wet"
 Drivers:
 - CarIdx: 0
   UserName: Ann Driver
   TeamName: Mo v0 Racing
 - CarIdx: 1
   UserName: Bo Racer
   TeamName: Fast Lane
"""


def test_team_race_session_info() -> None:
    info = session_from_dict(parse_session_yaml(TEAM_YAML))
    assert info.team_race
    assert info.drivers[0].short == "Mo v0 Racing"
    assert info.grid == {1: 1, 0: 2}
    assert info.wet_tires == frozenset({1})


def test_a_tow_does_not_jump_the_car_up_the_order() -> None:
    engine = Engine()
    info = make_info(3)
    engine.step(frame_from_vars(make_vars({0: car(4.5), 1: car(4.4), 2: car(4.3, surface=0)}, SessionTime=100.0)), info)
    # Car 2 was off track at 30% of lap 4, last; iRacing puts it in its stall at 99.9%, past the leader.
    towed = {0: car(4.51), 1: car(4.41), 2: car(4.999, surface=1, pit=True)}
    state = engine.step(frame_from_vars(make_vars(towed, SessionTime=101.0)), info)
    tower = state["tower"]
    assert isinstance(tower, dict)
    rows = tower["rows"]
    assert isinstance(rows, list)
    assert [r["name"] for r in rows] == ["D. Name0", "D. Name1", "D. Name2"]  # still last, not P1


def team_info(people: dict[int, str]) -> SessionInfo:
    """A two-car team race; `people` is who is driving each car."""
    base = make_info(2)
    drivers = {i: replace(d, short=f"Team {i}", surname=f"Team {i}", person=people[i]) for i, d in base.drivers.items()}
    return replace(base, team_race=True, drivers=drivers)


def test_driver_change_popup_and_row() -> None:
    watch = SwapWatch()
    cars = {0: car(3.5), 1: car(3.4)}
    assert watch.update(field_of(cars, team_info({0: "A. One", 1: "B. Two"}), SessionTime=100.0)) == []
    field = field_of(cars, team_info({0: "A. One", 1: "C. Three"}), SessionTime=101.0)
    found = watch.update(field)
    assert [p.tag for p in found] == ["DRIVER CHANGE"]
    assert found[0].detail == "P2 · B. Two hands over to C. Three"
    assert watch.recent(110.0) == frozenset({1})
    assert watch.recent(130.0) == frozenset()
    rows = build_tower(field, {}, Highlights(swaps=watch.recent(110.0)))["rows"]
    assert isinstance(rows, list)
    assert rows[1]["name"] == "C. Three"
    assert rows[1]["swap"] is True
    assert rows[0]["name"] == "Team 0"


def test_track_temperature_popup() -> None:
    info = make_info(2)
    watch = WeatherWatch()
    cars = {0: car(3.5), 1: car(3.4)}
    tags = []
    for t, temp in ((-10, 25.0), (0, 25.0), (1, 27.0), (2, 28.4), (3, 29.0)):
        found = watch.update(field_of(cars, info, SessionTime=100.0 + t, TrackTempCrew=temp))
        tags += [(p.title, p.detail) for p in found]
    assert tags == [("Track 28°C", "+3°C · Dry · Track 28°C")]


def test_weather_waits_out_the_placeholder_at_a_session_start() -> None:
    """Pocono 12-09: 32.6°C for the first 5 s of the race, then 20.6°C. No popup, and 20.6°C is the baseline."""
    info = make_info(2)
    watch = WeatherWatch()
    cars = {0: car(3.5), 1: car(3.4)}
    found = []
    for t, temp, wetness in ((0.1, 32.6, 0), (5.3, 20.6, 1), (10.2, 20.6, 1), (60.0, 22.2, 1), (90.0, 24.0, 1)):
        found += watch.update(field_of(cars, info, SessionTime=t, TrackTempCrew=temp, TrackWetness=wetness))
    assert [p.title for p in found] == ["Track 24°C"]


def test_team_race_names_alternate_with_drivers() -> None:
    cars = {0: car(3.5), 1: car(3.4)}
    info = team_info({0: "A. One", 1: "B. Two"})
    first = build_tower(field_of(cars, info, SessionTime=5.0), {}, Highlights())["rows"]
    later = build_tower(field_of(cars, info, SessionTime=25.0), {}, Highlights())["rows"]
    assert isinstance(first, list)
    assert isinstance(later, list)
    assert [r["name"] for r in first] == ["Team 0", "Team 1"]
    assert [r["name"] for r in later] == ["A. One", "B. Two"]


def test_a_car_being_lapped_is_blue_flagged_without_a_popup() -> None:
    info = make_info(3)
    watch = MarkWatch()
    # Car 0 leads by almost a lap and sits 0.5 s behind car 2 on track (0.5 s of a 90 s lap).
    cars = {0: car(5.495), 1: car(5.2), 2: car(4.5)}
    found = watch.update(field_of(cars, info))
    assert found == []
    assert watch.marks == {2: "BLUE"}
    rows = build_tower(field_of(cars, info), {}, Highlights(marks=watch.marks))["rows"]
    assert isinstance(rows, list)
    assert rows[2]["gap"] == "BLUE"


def test_the_players_own_blue_flag_comes_from_iracing() -> None:
    info = make_info(2)
    watch = MarkWatch()
    watch.update(field_of({0: car(3.0), 1: car(3.5)}, info, SessionFlags=FLAG_BLUE))
    assert watch.marks == {0: "BLUE"}


def test_tower_shows_the_track_flag() -> None:
    tower = build_tower(field_of({0: car(3.5), 1: car(3.4)}, make_info(2)), {}, Highlights(flag="caution"))
    assert tower["label"] == "CAUTION"
    assert tower["flag"] == "caution"
    plain = build_tower(field_of({0: car(3.5), 1: car(3.4)}, make_info(2)), {}, Highlights())
    assert plain["label"] == "INTERVAL"
    assert plain["flag"] is None
