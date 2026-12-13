"""Read a recorded session: frames (one JSON object of irsdk variables per line) plus the session info each time it
changed (YAML files named `<SessionTick>-<anything>.yaml`).

Two layouts, read the same way:
- raw: `frames.txt` + `yaml_history/`, what `broadcast live --record` writes and Soma writes while recording;
- archived: `frames.txt.gz` + `yaml_history.tar.gz`, what Soma keeps once a recording is finished (since 12-13, in
  `OneDrive/Soma shares/<kind>/<series>/<start time>/`). A gzip stream can't seek, so the YAML archive is read front
  to back, one file at a time, never all in memory.
"""

import bisect
import gzip
import json
import logging
import tarfile
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from broadcast.session import MAX_SESSION_INFO_BYTES, SessionInfo, parse_session_yaml, session_from_dict
from broadcast.telemetry import BadDataError, Frame, frame_from_vars

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

logger = logging.getLogger(__name__)

MAX_LINE_BYTES = 1_000_000
MAX_YAML_FILES = 20_000
MAX_ARCHIVE_MEMBERS = MAX_YAML_FILES + 10  # the YAML files plus index.json and a little room
MAX_FRAMES = 2_000_000  # about 55 hours at 10 a second
MAX_BAD_LINES_LOGGED = 5

FRAMES_RAW = "frames.txt"
FRAMES_ARCHIVED = "frames.txt.gz"
YAML_FOLDER = "yaml_history"
YAML_ARCHIVE = "yaml_history.tar.gz"


@dataclass(frozen=True, slots=True)
class Sample:
    """One recorded frame with the session info in force at its tick."""

    frame: Frame
    info: SessionInfo


class _LineStream(Protocol):
    def readline(self, size: int = -1, /) -> bytes: ...


def _tick_of(name: str) -> int | None:
    """The SessionTick a YAML file took effect, from its name; None for anything that isn't a session info file."""
    base = name.rsplit("/", 1)[-1]
    if not base.endswith(".yaml"):
        return None
    prefix = base.split("-", 1)[0]
    return int(prefix) if prefix.isdigit() else None


class _FolderYaml:
    """yaml_history/ as plain files."""

    def __init__(self, folder: Path) -> None:
        found: list[tuple[int, Path]] = []
        for path in sorted(folder.glob("*.yaml"))[:MAX_YAML_FILES]:
            tick = _tick_of(path.name)
            if tick is not None:
                found.append((tick, path))
        found.sort(key=lambda item: item[0])
        self.ticks = [tick for tick, _ in found]
        self._paths = [path for _, path in found]

    def name(self, index: int) -> str:
        return self._paths[index].name

    def read(self, index: int) -> bytes:
        return self._paths[index].read_bytes()

    def close(self) -> None:
        """Nothing stays open between reads."""


class _ArchiveYaml:
    """yaml_history.tar.gz, read front to back. Frames come in tick order, so each file asked for is at or after the
    last one; asking for an earlier one starts the archive again from the top."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._names: list[str] = []
        self.ticks: list[int] = []
        with tarfile.open(path, "r|gz") as archive:
            for _ in range(MAX_ARCHIVE_MEMBERS):
                member = archive.next()
                if member is None:
                    break
                self._add(member)
        self._archive: tarfile.TarFile | None = None
        self._read = 0  # YAML files passed in the open archive

    def _add(self, member: tarfile.TarInfo) -> None:
        tick = _tick_of(member.name)
        if tick is None or not member.isfile():
            return
        if self.ticks and tick < self.ticks[-1]:
            raise BadDataError(f"{self._path.name}: {member.name} is out of tick order")
        self.ticks.append(tick)
        self._names.append(member.name)

    def name(self, index: int) -> str:
        return self._names[index]

    def read(self, index: int) -> bytes:
        if not 0 <= index < len(self._names):
            raise ValueError(f"no YAML file {index} in {self._path.name}")
        if self._archive is None or self._read > index:
            self.close()
            self._archive = tarfile.open(self._path, "r|gz")  # noqa: SIM115 (open across reads; close() shuts it)
        for _ in range(MAX_ARCHIVE_MEMBERS):
            member = self._archive.next()
            if member is None:
                break
            if _tick_of(member.name) is None or not member.isfile():
                continue
            self._read += 1
            if self._read - 1 == index:
                return self._content(member)
        raise BadDataError(f"{self._path.name} ended before {self._names[index]}")

    def _content(self, member: tarfile.TarInfo) -> bytes:
        if member.size > MAX_SESSION_INFO_BYTES:
            raise BadDataError(f"{member.name} is {member.size} bytes, over the {MAX_SESSION_INFO_BYTES} cap")
        if self._archive is None:
            raise ValueError("the YAML archive is not open")
        stream = self._archive.extractfile(member)
        if stream is None:
            raise BadDataError(f"{member.name} has no content")
        return stream.read()

    def close(self) -> None:
        if self._archive is not None:
            self._archive.close()
        self._archive = None
        self._read = 0


def _lines(stream: _LineStream) -> Iterator[bytes]:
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


def _frames_path(folder: Path) -> Path:
    for name in (FRAMES_RAW, FRAMES_ARCHIVED):
        if (folder / name).is_file():
            return folder / name
    raise ValueError(f"{folder} has no {FRAMES_RAW} or {FRAMES_ARCHIVED}")


def _yaml_source(folder: Path) -> _FolderYaml | _ArchiveYaml:
    if (folder / YAML_FOLDER).is_dir():
        return _FolderYaml(folder / YAML_FOLDER)
    if (folder / YAML_ARCHIVE).is_file():
        return _ArchiveYaml(folder / YAML_ARCHIVE)
    raise ValueError(f"{folder} has no {YAML_FOLDER}/ or {YAML_ARCHIVE}")


class Recording:
    """A recording folder, raw or archived. Iterate `samples()` for its frames in order."""

    def __init__(self, folder: Path) -> None:
        self.frames_path = _frames_path(folder)
        self._yaml = _yaml_source(folder)
        if not self._yaml.ticks:
            raise ValueError(f"{folder} has no session info in {YAML_FOLDER}")
        self._loaded = -1
        self._info: SessionInfo | None = None
        self._bad_lines = 0

    def _info_at(self, tick: int) -> SessionInfo | None:
        index = max(bisect.bisect_right(self._yaml.ticks, tick) - 1, 0)
        if index != self._loaded:
            self._loaded = index
            try:
                self._info = session_from_dict(parse_session_yaml(self._yaml.read(index)))
            except ValueError as err:
                logger.warning("kept the previous session info; %s: %s", self._yaml.name(index), err)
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
        self._loaded = -1
        opener = gzip.open if self.frames_path.name == FRAMES_ARCHIVED else open
        try:
            with opener(self.frames_path, "rb") as stream:
                for line in _lines(stream):
                    frame = self._frame(line)
                    if frame is None:
                        continue
                    info = self._info_at(frame.tick)
                    if info is not None:
                        yield Sample(frame=frame, info=info)
        finally:
            self._yaml.close()

    def race_session(self) -> int | None:
        """The race's session number, from the newest session info (early ones may list only practice)."""
        last = len(self._yaml.ticks) - 1
        try:
            info = session_from_dict(parse_session_yaml(self._yaml.read(last)))
        except ValueError as err:
            logger.warning("can't read %s: %s", self._yaml.name(last), err)
            return None
        finally:
            self._yaml.close()
        return next((num for num, kind in info.types.items() if kind == "Race"), None)
