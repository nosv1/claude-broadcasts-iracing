"""The two ways to run the overlay: live from iRacing, or a recording played back at any speed."""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from broadcast.engine import OFFLINE, Engine

if TYPE_CHECKING:
    from broadcast.live import LiveSource
    from broadcast.replay import Recording, Sample
    from broadcast.server import Hub
    from broadcast.session import SessionInfo
    from broadcast.telemetry import Frame
    from broadcast.trackmap import MapStore

type Json = dict[str, object]

logger = logging.getLogger(__name__)

POLL_S = 0.1
IDLE_POLL_S = 1.0
HOLD_S = 120.0  # how long the last tower stays up while iRacing is away (a PC <-> VR switch restarts the sim)
MAX_LIVE_POLLS = 10 * 60 * 60 * 48  # 48 hours at 10 a second; a stream never runs that long
MAX_REPLAY_STEP_S = 1.0
YIELD_EVERY = 200


class SafeEngine:
    """The engine, made safe for a live stream: in live mode any failure logs once and shows nothing rather than
    stopping the reader (CLAUDE.md, rule 5). Replays run strict so bugs surface while building."""

    def __init__(self, *, strict: bool, maps: MapStore | None = None) -> None:
        self._engine = Engine(maps)
        self._strict = strict
        self._failing = False

    def step(self, frame: Frame, info: SessionInfo) -> Json:
        """The overlay state for this frame, or the offline state when the step fails in live mode."""
        if self._strict:
            return self._engine.step(frame, info)
        try:
            state = self._engine.step(frame, info)
        except Exception:  # live: any failure means the same thing, hide the overlay and keep reading
            if not self._failing:
                logger.exception("overlay step failed; showing nothing until it recovers")
            self._failing = True
            return OFFLINE
        self._failing = False
        return state


@dataclass(frozen=True, slots=True)
class ReplayOptions:
    """`speed` 0 plays as fast as possible; `session` None plays the race, -1 every session; `show` prints popups."""

    speed: float = 1.0
    session: int | None = None
    from_lap: int = 0
    show: bool = False
    maps: MapStore | None = None


class PopupPrinter:
    """Prints each new popup with its session time: a quick way to check the detectors against a recording."""

    def __init__(self) -> None:
        self._last_id: object = None

    def show(self, frame: Frame, state: Json) -> None:
        """Print the popup in `state` if it is a new one."""
        popup = state.get("popup")
        if not isinstance(popup, dict) or popup.get("id") == self._last_id:
            return
        self._last_id = popup.get("id")
        minutes, seconds = divmod(int(frame.session_time), 60)
        print(f"{minutes:3d}:{seconds:02d}  {popup.get('tag')}: {popup.get('title')} | {popup.get('detail')}")


def _leader_lap(sample: Sample) -> int:
    laps = [c.lap for c in sample.frame.cars if c.idx in sample.info.drivers]
    return max(laps, default=0)


def _wait(previous: float | None, now: float, speed: float) -> float:
    if previous is None or speed <= 0:
        return 0.0
    return min(max(now - previous, 0.0), MAX_REPLAY_STEP_S) / speed


async def play(recording: Recording, options: ReplayOptions, hub: Hub | None) -> int:
    """Play the recording into `hub` (and/or print its popups). Returns the number of frames shown."""
    if options.speed < 0 or options.from_lap < 0:
        raise ValueError("speed and from_lap must be non-negative")
    session = recording.race_session() if options.session is None else options.session
    engine = SafeEngine(strict=True, maps=options.maps)
    printer = PopupPrinter() if options.show else None
    previous: float | None = None
    shown = 0
    for read, sample in enumerate(recording.samples()):
        if read % YIELD_EVERY == 0:
            await asyncio.sleep(0)  # skipping ahead runs flat out; let the websocket serve pages meanwhile
        if hub is not None and hub.stop_requested:
            break
        if session is not None and session >= 0 and sample.frame.session_num != session:
            continue
        state = engine.step(sample.frame, sample.info)
        if _leader_lap(sample) < options.from_lap:
            continue
        shown += 1
        if hub is not None:
            hub.publish(state)
        if printer is not None:
            printer.show(sample.frame, state)
        delay = _wait(previous, sample.frame.session_time, options.speed)
        previous = sample.frame.session_time
        if delay > 0:
            await asyncio.sleep(delay)
    return shown


def held(state: Json, away_s: float) -> Json:
    """While iRacing is away: the last tower with "Reconnecting" in its header and no popup, for up to HOLD_S;
    then the offline state (the page shows the bug alone)."""
    tower = state.get("tower")
    if away_s > HOLD_S or state.get("status") != "live" or not isinstance(tower, dict):
        return OFFLINE
    return {**state, "tower": {**tower, "header": "Reconnecting…"}, "popup": None}


async def run_live(source: LiveSource, hub: Hub, maps: MapStore | None = None) -> None:
    """Poll iRacing ten times a second and publish the overlay state until a stop is requested."""
    engine = SafeEngine(strict=False, maps=maps)
    last: Json = OFFLINE
    lost_at: float | None = None
    for _ in range(MAX_LIVE_POLLS):
        if hub.stop_requested:
            break
        sample = source.poll()
        if sample is not None:
            last, lost_at = engine.step(*sample), None
            hub.publish(last)
        else:
            lost_at = time.monotonic() if lost_at is None else lost_at
            hub.publish(held(last, time.monotonic() - lost_at))
        await asyncio.sleep(POLL_S if sample is not None else IDLE_POLL_S)
