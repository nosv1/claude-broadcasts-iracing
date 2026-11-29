"""Synthetic telemetry for tests: irsdk-style variable dicts and SessionInfo, without iRacing."""

from dataclasses import dataclass

from broadcast.session import Driver, SessionInfo
from broadcast.standings import Field, build_field
from broadcast.telemetry import MAX_CARS, STATE_RACING, frame_from_vars

LAP_S = 90.0


@dataclass(frozen=True)
class CarSpec:
    """One car's irsdk values; the defaults are a car on track at the start of lap 1."""

    lap: int = 1
    lap_completed: int = 0
    pct: float = 0.0
    est: float = 0.0
    position: int = 0
    pit: bool = False
    surface: int = 3
    best: float = -1.0
    last: float = -1.0
    flags: int = 0
    tire: int = 0


def car(progress: float, *, pit: bool = False, best: float = -1.0, position: int = 0, surface: int = 3,
        flags: int = 0, tire: int = 0) -> CarSpec:
    """A car on track `progress` laps in (3.25 is lap 3, a quarter of the way round)."""
    lap = int(progress)
    pct = round(progress - lap, 6)
    return CarSpec(lap=lap, lap_completed=lap - 1, pct=pct, est=pct * LAP_S, position=position, pit=pit,
                   surface=surface, best=best, flags=flags, tire=tire)


def make_vars(cars: dict[int, CarSpec], **session: object) -> dict[str, object]:
    """irsdk variables for one frame. Cars not listed are not in the world."""
    absent = CarSpec(lap=-1, lap_completed=-1, pct=-1.0, surface=-1)
    specs = [cars.get(i, absent) for i in range(MAX_CARS)]
    values: dict[str, object] = {
        "SessionTick": 1, "SessionTime": 100.0, "SessionNum": 0, "SessionState": STATE_RACING, "SessionFlags": 0,
        "SessionTimeRemain": 600.0, "PlayerCarIdx": 0,
        "CarIdxLap": [s.lap for s in specs], "CarIdxLapCompleted": [s.lap_completed for s in specs],
        "CarIdxLapDistPct": [s.pct for s in specs], "CarIdxPosition": [s.position for s in specs],
        "CarIdxEstTime": [s.est for s in specs], "CarIdxOnPitRoad": [s.pit for s in specs],
        "CarIdxTrackSurface": [s.surface for s in specs], "CarIdxBestLapTime": [s.best for s in specs],
        "CarIdxLastLapTime": [s.last for s in specs],
        "CarIdxSessionFlags": [s.flags for s in specs], "CarIdxTireCompound": [s.tire for s in specs],
        "PlayerCarTowTime": 0.0, "TrackWetness": 1, "Precipitation": 0.0, "WeatherDeclaredWet": False,
        "AirTemp": 20.0, "TrackTempCrew": 25.0, "DisplayUnits": 1,
    }
    values.update(session)
    return values


def make_info(count: int, *, race: bool = True, classes: dict[int, int] | None = None,
              ratings: list[int] | None = None, grid: dict[int, int] | None = None) -> SessionInfo:
    """`count` drivers, CarIdx 0..count-1 (the player is 0); `classes` maps CarIdx to class id (default 1)."""
    class_of = classes or {}
    rating = ratings or [2000] * count
    drivers = {
        i: Driver(idx=i, short=f"D. Name{i}", surname=f"Name{i}", class_id=class_of.get(i, 1),
                  class_name=f"C{class_of.get(i, 1)}", class_color="#ffffff", irating=rating[i], est_lap=LAP_S)
        for i in range(count)
    }
    return SessionInfo(track="Test Park", player_idx=0, drivers=drivers, types={0: "Race" if race else "Practice"},
                       laps={0: None}, grid=grid or {}, wet_tires=frozenset({1}), team_race=False)


def field_of(cars: dict[int, CarSpec], info: SessionInfo, **session: object) -> Field:
    """The Field for one synthetic frame."""
    return build_field(frame_from_vars(make_vars(cars, **session)), info)


def line_up(count: int, spacing: float, leader: float = 3.5) -> dict[int, CarSpec]:
    """`count` cars in CarIdx order, `spacing` laps apart, the leader `leader` laps in."""
    return {i: car(leader - i * spacing) for i in range(count)}
