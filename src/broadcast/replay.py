"""Read a recorded session: frames.txt (one JSON object of irsdk variables per line) plus yaml_history/ (the session
info each time it changed, files named `<SessionTick>-<anything>.yaml`). Soma's recorder and `broadcast live
--record` both write this layout.
"""

import bisect
import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, BinaryIO

from broadcast.session import SessionInfo, parse_session_yaml, session_from_dict
from broadcast.telemetry import Frame, frame_from_vars

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

logger = logging.getLogger(__name__)

MAX_LINE_BYTES = 1_000_000
MAX_YAML_FILES = 20_000
MAX_FRAMES = 2_000_000  # about 55 hours at 10 a second
MAX_BAD_LINES_LOGGED = 5


@dataclass(frozen=True, slots=True)
class Sample:
    """One recorded frame with the session info in force at its tick."""

    frame: Frame
    info: SessionInfo


def _yaml_files(folder: Path) -> list[tuple[int, Path]]:
    found: list[tuple[int, Path]] = []
    for path in sorted(folder.glob("*.yaml"))[:MAX_YAML_FILES]:
        prefix = path.name.split("-", 1)[0]
        if prefix.isdigit():
            found.append((int(prefix), path))
    found.sort(key=lambda item: item[0])
    return found


def _lines(stream: BinaryIO) -> Iterator[bytes]:
    """Lines up to MAX_LINE_BYTES; a longer line is skipped whole."""
    for _ in range(MAX_FRAMES):
        line = stream.readline(MAX_LINE_BYTES)
        if not line:
            return
        if line.endswith(b"\n") or len(line) < MAX_LINE_BYTES:
            yield line
            continue
        logger.warning("skipped a frame line over %d bytes", MAX_LINE_BYTES)
        for _rest in range(MAX_FRAMES):
            more = stream.readline(MAX_LINE_BYTES)
            if not more or more.endswith(b"\n"):
                break


class Recording:
    """A recording folder. Iterate `samples()` for its frames in order."""

    def __init__(self, folder: Path) -> None:
        self.frames_path = folder / "frames.txt"
        if not self.frames_path.is_file():
            raise ValueError(f"{folder} has no frames.txt")
        self._yaml = _yaml_files(folder / "yaml_history")
        if not self._yaml:
            raise ValueError(f"{folder} has no session info in yaml_history/")
        self._ticks = [tick for tick, _ in self._yaml]
        self._loaded = -1
        self._info: SessionInfo | None = None
        self._bad_lines = 0

    def _info_at(self, tick: int) -> SessionInfo | None:
        index = max(bisect.bisect_right(self._ticks, tick) - 1, 0)
        if index != self._loaded:
            self._loaded = index
            path = self._yaml[index][1]
            try:
                self._info = session_from_dict(parse_session_yaml(path.read_bytes()))
            except ValueError as err:
                logger.warning("kept the previous session info; %s: %s", path.name, err)
        return self._info

    def _frame(self, line: bytes) -> Frame | None:
        try:
            values = json.loads(line)
            return frame_from_vars(values)
        except ValueError as err:
            self._bad_lines += 1
            if self._bad_lines <= MAX_BAD_LINES_LOGGED:
                logger.warning("skipped a bad frame: %s", err)
            return None

    def samples(self) -> Iterator[Sample]:
        """Every frame that parses, paired with its session info."""
        with self.frames_path.open("rb") as stream:
            for line in _lines(stream):
                frame = self._frame(line)
                if frame is None:
                    continue
                info = self._info_at(frame.tick)
                if info is not None:
                    yield Sample(frame=frame, info=info)

    def race_session(self) -> int | None:
        """The race's session number, from the newest session info (early ones may list only practice)."""
        path = self._yaml[-1][1]
        try:
            info = session_from_dict(parse_session_yaml(path.read_bytes()))
        except ValueError as err:
            logger.warning("can't read %s: %s", path.name, err)
            return None
        return next((num for num, kind in info.types.items() if kind == "Race"), None)
