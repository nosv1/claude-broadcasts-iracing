"""Recordings, the engine end to end, and the websocket hub."""

import asyncio
import gzip
import io
import json
import socket
import tarfile
from typing import TYPE_CHECKING

import pytest
from websockets.asyncio.client import connect

from broadcast.cues import STARTED, cue
from broadcast.engine import Engine
from broadcast.replay import Recording
from broadcast.run import ReplayOptions, play
from broadcast.server import Hub, request_stop
from broadcast.telemetry import frame_from_vars
from tests.factory import car, make_info, make_vars

if TYPE_CHECKING:
    from pathlib import Path

YAML = b"""WeekendInfo:
 TrackDisplayName: Test Park
SessionInfo:
 Sessions:
 - SessionNum: 0
   SessionType: Race
   SessionLaps: unlimited
DriverInfo:
 DriverCarIdx: 0
 Drivers:
 - CarIdx: 0
   UserName: Ann Driver
 - CarIdx: 1
   UserName: Bo Racer
"""


def write_recording(folder: Path) -> Path:
    (folder / "yaml_history").mkdir(parents=True)
    (folder / "yaml_history" / "0000001-a.yaml").write_bytes(YAML)
    lines = [json.dumps(make_vars({0: car(1.5), 1: car(1.4)}, SessionTime=t)) for t in (10.0, 10.1)]
    (folder / "frames.txt").write_text(lines[0] + "\nnot json\n" + lines[1] + "\n", encoding="utf-8")
    return folder


def test_recording_skips_bad_lines(tmp_path: Path) -> None:
    recording = Recording(write_recording(tmp_path / "rec"))
    samples = list(recording.samples())
    assert [s.frame.session_time for s in samples] == [10.0, 10.1]
    assert samples[0].info.drivers[1].short == "B. Racer"
    assert recording.race_session() == 0


def write_archived(folder: Path) -> Path:
    """The same recording the way Soma archives it: frames.txt.gz and yaml_history.tar.gz with index.json first."""
    raw = write_recording(folder / "raw")
    (folder / "frames.txt.gz").write_bytes(gzip.compress((raw / "frames.txt").read_bytes()))
    later = YAML.replace(b"Test Park", b"Later Park")
    files = [("index.json", b'{"1": "0000001-a.yaml"}'), ("0000001-a.yaml", YAML), ("0000005-b.yaml", later)]
    with tarfile.open(folder / "yaml_history.tar.gz", "w:gz") as archive:
        for name, data in files:
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    return folder


def test_archived_recording_plays_like_a_raw_one(tmp_path: Path) -> None:
    recording = Recording(write_archived(tmp_path / "rec"))
    assert recording.race_session() == 0
    samples = list(recording.samples())
    assert [s.frame.session_time for s in samples] == [10.0, 10.1]
    assert samples[0].info.drivers[1].short == "B. Racer"
    assert list(recording.samples())[1].frame.session_time == 10.1


def test_archived_yaml_out_of_tick_order_is_refused(tmp_path: Path) -> None:
    folder = write_archived(tmp_path / "rec")
    with tarfile.open(folder / "yaml_history.tar.gz", "w:gz") as archive:
        for name in ("0000009-a.yaml", "0000002-b.yaml"):
            entry = tarfile.TarInfo(name)
            entry.size = len(YAML)
            archive.addfile(entry, io.BytesIO(YAML))
    with pytest.raises(ValueError, match="out of tick order"):
        Recording(folder)


def test_recording_needs_frames_and_yaml(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"frames\.txt"):
        Recording(tmp_path)


def test_play_runs_fast_without_a_server(tmp_path: Path) -> None:
    recording = Recording(write_recording(tmp_path / "rec"))
    assert asyncio.run(play(recording, ReplayOptions(speed=0), None)) == 2


def test_engine_state_and_session_reset() -> None:
    engine = Engine()
    info = make_info(3)
    state = engine.step(frame_from_vars(make_vars({0: car(2.5), 1: car(2.4), 2: car(2.3)})), info)
    assert state["status"] == "live"
    assert isinstance(state["tower"], dict)
    later = engine.step(frame_from_vars(make_vars({0: car(2.5)}, SessionNum=1, SessionTime=5.0)), info)
    assert later["popup"] is None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


async def hub_round_trip(port: int) -> tuple[str, bool, bool]:
    hub = Hub()
    async with hub.serving(port), connect(f"ws://127.0.0.1:{port}", open_timeout=2) as page:
        first = await asyncio.wait_for(page.recv(decode=True), 2)
        hub.publish({"v": 1, "status": "live", "tower": None, "popup": None})
        second = await asyncio.wait_for(page.recv(decode=True), 2)
        stopped = await request_stop(port)
        await asyncio.sleep(0.2)
    return f"{first}|{second}", stopped, hub.stop_requested


def test_hub_sends_state_and_accepts_stop() -> None:
    texts, stopped, requested = asyncio.run(hub_round_trip(free_port()))
    assert '"status":"offline"' in texts.split("|")[0]
    assert '"status":"live"' in texts.split("|")[1]
    assert stopped
    assert requested


def test_stop_with_nothing_running_returns_false() -> None:
    assert asyncio.run(request_stop(free_port())) is False


def test_hub_refuses_a_non_state() -> None:
    with pytest.raises(ValueError, match="overlay state"):
        Hub().publish({"hello": "world"})


def test_cue_refuses_bad_notes() -> None:
    cue(STARTED, wait=True)  # plays on Windows, silent elsewhere; either way it returns
    with pytest.raises(ValueError, match="notes"):
        cue(())
    with pytest.raises(ValueError, match="range"):
        cue(((20, 100),))


def test_busy_port_is_explained() -> None:
    from broadcast.cli import _explain  # noqa: PLC0415 (one private helper, tested on its own)

    assert "already running" in _explain(OSError(10048, "in use"), 8765)
    assert _explain(ValueError("bad folder"), 8765) == "bad folder"


def test_toggle_status_when_nothing_runs() -> None:
    from broadcast.toggle import overlay_status, toggle  # noqa: PLC0415 (kept beside the toggle tests)

    assert asyncio.run(overlay_status(free_port())) is None
    with pytest.raises(ValueError, match="outside"):
        asyncio.run(toggle(80, None))
