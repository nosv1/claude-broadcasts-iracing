"""One step per telemetry frame: order the field, run the detectors, pace popups, refresh the tower twice a second.

The output is the whole overlay state as one JSON-ready dict; the server sends it only when it changes.
"""

from typing import TYPE_CHECKING

from broadcast.detectors import BattleWatch, ClosingWatch, FastestLapWatch, FlagWatch, PitWatch
from broadcast.popups import Popup, PopupQueue
from broadcast.standings import Field, build_field
from broadcast.tower import build_tower

if TYPE_CHECKING:
    from broadcast.session import SessionInfo
    from broadcast.telemetry import Frame

type Json = dict[str, object]

PROTOCOL = 1
TOWER_EVERY_S = 0.5
OFFLINE: Json = {"v": PROTOCOL, "status": "offline", "tower": None, "popup": None}


class Engine:
    """Overlay state for one session; it starts over when the session changes or time runs backwards (a seek)."""

    def __init__(self) -> None:
        self._session = -1
        self._reset(-1)

    def _reset(self, session_num: int) -> None:
        self._session = session_num
        self._last_time = 0.0
        self._battles = BattleWatch()
        self._catching = ClosingWatch(ahead=True)
        self._pressure = ClosingWatch(ahead=False)
        self._fastest = FastestLapWatch()
        self._pits = PitWatch()
        self._flags = FlagWatch()
        self._queue = PopupQueue()
        self._grid: dict[int, int] = {}
        self._tower: Json | None = None
        self._tower_at = -1e9

    def step(self, frame: Frame, info: SessionInfo) -> Json:
        """The overlay state after this frame."""
        if not info.drivers:
            raise ValueError("session info lists no drivers")
        if frame.session_num != self._session or frame.session_time < self._last_time - 1.0:
            self._reset(frame.session_num)
        self._last_time = frame.session_time
        field = build_field(frame, info)
        if field.racing and not self._grid:
            self._grid = {s.car.idx: s.pos for group in field.classes.values() for s in group}
        for popup in self._detect(field):
            self._queue.push(popup)
        popup_json = self._queue.update(frame.session_time)
        if frame.session_time - self._tower_at >= TOWER_EVERY_S and field.my_class():
            self._tower = build_tower(field, self._grid, self._battles.fights)
            self._tower_at = frame.session_time
        return {"v": PROTOCOL, "status": "live", "tower": self._tower, "popup": popup_json}

    def _detect(self, field: Field) -> list[Popup]:
        found = self._battles.update(field)
        found += self._catching.update(field)
        found += self._pressure.update(field)
        found += self._fastest.update(field)
        found += self._pits.update(field)
        found += self._flags.update(field, self._grid)
        return found
