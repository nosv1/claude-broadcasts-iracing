"""Frames and session info: what is accepted, what is refused."""

import pytest

from broadcast.session import parse_session_yaml, session_from_dict
from broadcast.telemetry import BadDataError, frame_from_vars
from tests.factory import car, make_vars

RAW_YAML = """\
WeekendInfo:
 TrackDisplayName: Oulton Park Circuit
SessionInfo:
 Sessions:
 - SessionNum: 0
   SessionLaps: unlimited
   SessionType: Practice
 - SessionNum: 2
   SessionLaps: 15
   SessionType: Race
DriverInfo:
 DriverCarIdx: 1
 Drivers:
 - CarIdx: 0
   UserName: Pace Car
   CarIsPaceCar: 1
 - CarIdx: 1
   UserName: Tom Smith55
   CarClassID: 3188
   CarClassShortName: FIA F4
   CarPath: bmwm4gt3
   CarClassColor: 0xffda59
   CarClassEstLapTime: 91.9921
   IRating: 2150
 - CarIdx: 2
   UserName: Bob: The Builder #1
   CarClassID: 3188
   IRating: 1350
 - CarIdx: 3
   UserName: Raj Rajani II
   CarClassID: 3188
 - CarIdx: 4
   UserName: Watcher
   IsSpectator: 1
 - CarIdx: 5
   UserName: Jo\xe3o Cast\xe3o
   CarClassID: 3188
"""


def test_frame_reads_cars() -> None:
    frame = frame_from_vars(make_vars({3: car(2.25, best=91.5)}))
    one = frame.cars[3]
    assert one.in_world
    assert one.lap == 2
    assert abs(one.progress - 2.25) < 1e-9
    assert one.best_lap == 91.5
    assert frame.cars[4].progress == -1.0


@pytest.mark.parametrize(
    ("name", "value"),
    [("SessionTime", "soon"), ("SessionNum", True), ("CarIdxLap", [0] * 10), ("CarIdxOnPitRoad", [1] * 64),
     ("SessionTime", -5.0)],
)
def test_frame_refuses_bad_values(name: str, value: object) -> None:
    with pytest.raises(BadDataError):
        frame_from_vars(make_vars({}, **{name: value}))


def test_frame_refuses_missing_values() -> None:
    values = make_vars({})
    del values["CarIdxEstTime"]
    with pytest.raises(BadDataError):
        frame_from_vars(values)


def test_raw_iracing_yaml_parses() -> None:
    info = session_from_dict(parse_session_yaml(RAW_YAML.encode("cp1252")))
    assert info.track == "Oulton Park Circuit"
    assert info.player_idx == 1
    assert sorted(info.drivers) == [1, 2, 3, 5]  # pace car and spectator left out
    assert info.types == {0: "Practice", 2: "Race"}
    assert info.laps == {0: None, 2: 15}
    assert info.is_race(2)
    assert not info.is_race(0)
    assert not info.multiclass


def test_driver_names_and_class() -> None:
    info = session_from_dict(parse_session_yaml(RAW_YAML.encode("cp1252")))
    tom, bob, raj, joao = (info.drivers[i] for i in (1, 2, 3, 5))
    assert (tom.short, tom.surname) == ("T. Smith", "Smith")  # iRacing's twin digits dropped
    assert bob.short == "B. The Builder #"
    assert (raj.short, raj.surname) == ("R. Rajani II", "Rajani II")  # popups use the tower name ("I" alone, 12-02)
    assert joao.surname == "Castão"
    assert tom.class_color == "#ffda59"
    assert tom.class_name == "FIA F4"
    assert tom.irating == 2150
    assert abs(tom.est_lap - 91.9921) < 1e-9
    assert bob.est_lap == 90.0
    assert (tom.make, bob.make) == ("bmw", "")  # Bob has no CarPath: no logo


@pytest.mark.parametrize("raw", [b"- just\n- a list\n", b"key: [unclosed\n", b"x" * (5 * 1024 * 1024)])
def test_bad_yaml_is_refused(raw: bytes) -> None:
    with pytest.raises(ValueError, match=r"."):
        parse_session_yaml(raw)


def test_missing_sections_are_refused() -> None:
    with pytest.raises(BadDataError):
        session_from_dict({"WeekendInfo": {}, "SessionInfo": {"Sessions": []}})
