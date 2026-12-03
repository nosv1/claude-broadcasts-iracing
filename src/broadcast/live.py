"""Live telemetry from iRacing through pyirsdk, and an optional recorder that saves it for replay.

The recorder writes the same folder layout `replay` reads (and Soma's recorder writes): frames.txt with one JSON
object of irsdk variables per line, and yaml_history/ with the session info each time it changes.
"""

import json
import logging
import time
from typing import TYPE_CHECKING

import irsdk
import yaml

from broadcast.cues import CONNECTED, LOST, cue
from broadcast.session import SessionInfo, session_from_dict
from broadcast.telemetry import FRAME_VARS, Frame, frame_from_vars

if TYPE_CHECKING:
    from pathlib import Path

logger = logging.getLogger(__name__)

SECTIONS = ("WeekendInfo", "SessionInfo", "DriverInfo", "QualifyResultsInfo", "SplitTimeInfo")
CONNECT_EVERY_S = 5.0
MAX_RECORDED_FRAMES = 500_000  # about 14 hours at 10 a second
MAX_RECORDED_YAML = 5_000


class Recorder:
    """Writes frames and session info under `root/<start time>/`."""

    def __init__(self, root: Path) -> None:
        if root.exists() and not root.is_dir():
            raise ValueError(f"{root} is not a folder")
        self.folder = root / time.strftime("%Y%m%d-%H%M%S")
        (self.folder / "yaml_history").mkdir(parents=True, exist_ok=False)
        self._frames = (self.folder / "frames.txt").open("a", encoding="utf-8")
        self._frame_count = 0
        self._yaml_count = 0
        logger.info("recording to %s", self.folder)

    def frame(self, values: dict[str, object]) -> None:
        """Append one frame; stops quietly at the cap."""
        if self._frame_count >= MAX_RECORDED_FRAMES:
            return
        self._frame_count += 1
        self._frames.write(json.dumps(values, separators=(",", ":")) + "\n")
        if self._frame_count == MAX_RECORDED_FRAMES:
            logger.warning("recording reached %d frames; no more frames will be saved", MAX_RECORDED_FRAMES)

    def session(self, tick: int, sections: dict[str, object]) -> None:
        """Save the session info as it was at `tick`."""
        if tick < 0 or self._yaml_count >= MAX_RECORDED_YAML:
            return
        self._yaml_count += 1
        path = self.folder / "yaml_history" / f"{tick:07d}-{self._yaml_count:04d}.yaml"
        path.write_text(yaml.safe_dump(sections, allow_unicode=True), encoding="utf-8")

    def close(self) -> None:
        """Flush and close the frames file."""
        self._frames.close()


class LiveSource:
    """Polls iRacing's shared memory. `poll` returns None while iRacing isn't running or the data is bad."""

    def __init__(self, recorder: Recorder | None) -> None:
        self._ir = irsdk.IRSDK()
        self._recorder = recorder
        self._connected = False
        self._next_connect = 0.0
        self._info: SessionInfo | None = None
        self._info_update = -1
        self._last_error = ""

    def poll(self) -> tuple[Frame, SessionInfo] | None:
        """The latest frame and session info, or None."""
        try:
            sample = self._read()
        except ValueError as err:
            self._report(f"bad telemetry: {err}")
            return None
        except Exception as err:  # noqa: BLE001 (any irsdk failure means the same thing: drop the connection, retry)
            self._report(f"iRacing read failed: {err!r}")
            self._disconnect()
            return None
        if sample is not None:
            self._last_error = ""
        return sample

    def _report(self, message: str) -> None:
        if message != self._last_error:
            logger.warning("%s", message)
        self._last_error = message

    def _connect(self) -> bool:
        ir = self._ir
        if self._connected and not (ir.is_initialized and ir.is_connected):
            logger.info("iRacing disconnected")
            cue(LOST)
            self._disconnect()
        if not self._connected and time.monotonic() >= self._next_connect:
            self._next_connect = time.monotonic() + CONNECT_EVERY_S
            self._connected = bool(ir.startup()) and bool(ir.is_connected)
            if self._connected:
                logger.info("iRacing connected")
                cue(CONNECTED)
        return self._connected

    def _disconnect(self) -> None:
        self._connected = False
        self._info = None
        self._info_update = -1
        self._ir.shutdown()

    def _read(self) -> tuple[Frame, SessionInfo] | None:
        if not self._connect():
            return None
        ir = self._ir
        ir.freeze_var_buffer_latest()
        values: dict[str, object] = {name: ir[name] for name in FRAME_VARS}
        update = ir.session_info_update
        if update != self._info_update or self._info is None:
            sections: dict[str, object] = {name: ir[name] for name in SECTIONS}
            self._info = session_from_dict(sections)
            self._info_update = update
            if self._recorder is not None:
                tick = values.get("SessionTick")
                self._recorder.session(tick if isinstance(tick, int) else -1, sections)
        ir.unfreeze_var_buffer_latest()
        frame = frame_from_vars(values)
        if self._recorder is not None:
            self._recorder.frame(values)
        return frame, self._info

    def close(self) -> None:
        """Release iRacing's shared memory and close any recording."""
        self._ir.shutdown()
        if self._recorder is not None:
            self._recorder.close()
