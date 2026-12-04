"""One step per telemetry frame: order the field, run the detectors, pace popups, refresh the tower twice a second.

The output is the whole overlay state as one JSON-ready dict; the server sends it only when it changes.
"""

from dataclasses import replace
from typing import TYPE_CHECKING

from broadcast.detectors import BattleWatch, ClosingWatch, FastestLapWatch, FlagWatch, PitWatch
from broadcast.laps import LapWatch
from broadcast.marks import MarkWatch, SwapWatch
from broadcast.myrace import MyRaceWatch
from broadcast.popups import Popup, PopupQueue
from broadcast.sectors import SectorBook
from broadcast.standings import Field, build_field
from broadcast.telemetry import STATE_RACING, SURFACE_IN_PIT_STALL, Car
from broadcast.tower import Highlights, build_tower
from broadcast.trackmap import MapStore, MapWatch, flash_marks
from broadcast.trouble import TroubleWatch
from broadcast.weather import RainTrend, WeatherWatch

if TYPE_CHECKING:
    from broadcast.session import SessionInfo
    from broadcast.telemetry import Frame

type Json = dict[str, object]

PROTOCOL = 1
TOWER_EVERY_S = 0.5
DROPOUT_S = 5.0  # a car missing from the world for less than this is a network blip: keep its last place
FASTEST_LAP_FACTOR = 1.5  # a car can't gain distance faster than its class's estimated lap pace times this
JUMP_SLACK_LAPS = 0.02
OFFLINE: Json = {"v": PROTOCOL, "status": "offline", "tower": None, "popup": None, "map": None}


class Engine:
    """Overlay state for one session; it starts over when the session changes or time runs backwards (a seek)."""

    def __init__(self, maps: MapStore | None = None) -> None:
        self._map = MapWatch(maps)  # kept across sessions: practice learns the map the race shows
        self._session = -1
        self._reset(-1)

    def _reset(self, session_num: int) -> None:
        self._session = session_num
        self._last_time = 0.0
        self._sectors = SectorBook()
        self._battles = BattleWatch(self._sectors)
        self._catching = ClosingWatch(ahead=True)
        self._pressure = ClosingWatch(ahead=False)
        self._fastest = FastestLapWatch()
        self._laps = LapWatch()
        self._pits = PitWatch()
        self._flags = FlagWatch()
        self._marks = MarkWatch()
        self._swaps = SwapWatch()
        self._weather = WeatherWatch()
        self._rain = RainTrend()
        self._my_race = MyRaceWatch()
        self._trouble = TroubleWatch()
        self._queue = PopupQueue()
        self._grid: dict[int, int] = {}
        self._state = -1
        self._seen: dict[int, tuple[float, Car]] = {}  # CarIdx -> (time, the car as last seen in the world)
        self._held: dict[int, Car] = {}  # CarIdx -> the car before a tow teleported it to its stall
        self._tower: Json | None = None
        self._tower_at = -1e9

    def step(self, frame: Frame, info: SessionInfo) -> Json:
        """The overlay state after this frame."""
        if not info.drivers:
            raise ValueError("session info lists no drivers")
        if frame.session_num != self._session or frame.session_time < self._last_time - 1.0:
            self._reset(frame.session_num)
        self._last_time = frame.session_time
        field = build_field(self._steady(frame, info), info)
        self._take_grid(field, info)
        for popup in self._detect(field):
            self._queue.push(popup)
        popup_json = self._queue.update(frame.session_time)
        trend = self._rain.update(frame.session_time, frame.weather.precipitation)
        if frame.session_time - self._tower_at >= TOWER_EVERY_S and field.my_class():
            highlights = Highlights(fights=self._battles.fights, marks=self._marks.marks,
                                    swaps=self._swaps.recent(frame.session_time),
                                    laps=self._laps.recent(frame.session_time), rain_trend=trend,
                                    flag=self._flags.flag)
            self._tower = build_tower(field, self._grid, highlights)
            self._tower_at = frame.session_time
        return {"v": PROTOCOL, "status": "live", "tower": self._tower, "popup": popup_json,
                "map": self._map.update(field, flash_marks(self._marks.marks, self._trouble.update(field)))}

    def _detect(self, field: Field) -> list[Popup]:
        self._sectors.update(field)
        self._laps.update(field)
        found = self._battles.update(field)
        found += self._catching.update(field)
        found += self._pressure.update(field)
        found += self._fastest.update(field)
        found += self._pits.update(field)
        found += self._flags.update(field, self._grid)
        found += self._marks.update(field)
        found += self._swaps.update(field)
        found += self._weather.update(field)
        found += self._my_race.update(field, self._grid)
        return found

    def _steady(self, frame: Frame, info: SessionInfo) -> Frame:
        """Two fixes to where cars appear to be. A network blip: hold the car's last place, so it doesn't flash OUT
        and drop to the bottom. A tow: iRacing puts the car in its stall, which can be most of a lap further on, so
        it would leap up the order (Bahri to P1, Oulton 11-29); hold its distance from before the jump until it
        leaves the pits."""
        now = frame.session_time
        cars = list(frame.cars)
        for car in frame.cars:
            seen = self._seen.get(car.idx)
            if not car.in_world:
                if seen is not None and now - seen[0] < DROPOUT_S:
                    cars[car.idx] = seen[1]
                continue
            self._seen[car.idx] = (now, car)
            driver = info.drivers.get(car.idx)
            if seen is not None and driver is not None and _jumped(seen, car, now, driver.est_lap):
                self._held[car.idx] = self._held.get(car.idx, seen[1])
            before = self._held.get(car.idx)
            if before is None:
                continue
            if car.on_pit_road or car.surface == SURFACE_IN_PIT_STALL:
                cars[car.idx] = replace(car, lap=before.lap, lap_pct=before.lap_pct, est_time=before.est_time)
            else:
                del self._held[car.idx]
        return replace(frame, cars=tuple(cars))

    def _take_grid(self, field: Field, info: SessionInfo) -> None:
        """Starting positions: qualifying results when the session has them; else the order at a green flag this
        engine saw itself. Joining a race already running with no qualifying data leaves the grid empty (no arrows)."""
        previous, self._state = self._state, field.frame.session_state
        if self._grid or not field.race:
            return
        if info.grid:
            self._grid = dict(info.grid)
        elif 0 <= previous < STATE_RACING <= field.frame.session_state:
            self._grid = {s.car.idx: s.pos for group in field.classes.values() for s in group}


def _jumped(seen: tuple[float, Car], car: Car, now: float, lap_time: float) -> bool:
    """True when the car gained more distance since it was last seen than it could have by driving."""
    then, before = seen
    if before.progress < 0 or car.progress < 0 or lap_time <= 0:
        return False
    possible = max(now - then, 0.0) / lap_time * FASTEST_LAP_FACTOR + JUMP_SLACK_LAPS
    return car.progress - before.progress > possible
