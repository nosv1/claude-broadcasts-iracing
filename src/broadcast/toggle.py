"""The Stream Deck button. It runs in a small console window: it stops the running overlay, or starts one in the
background, waits until that is confirmed, prints the result in words, and closes after a few seconds. A press has
to say what it did (Chris, 11-29: the sound cues weren't enough).
"""

import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidURI

from broadcast.ask import ask_record
from broadcast.server import HOST, request_stop

REPO = Path(__file__).resolve().parents[2]
LOG = REPO / "logs" / "overlay.log"
SHOW_S = 5.0
FAILED_SHOW_S = 20.0
STEP_S = 0.5
MAX_STEPS = 16  # 8 s to come up or go down
SETTLE_S = 2.5  # after the overlay is up, how long to wait for it to find iRacing before saying "waiting"


async def overlay_status(port: int) -> str | None:
    """"live" (showing iRacing), "offline" (running, no iRacing), or None (not running)."""
    try:
        async with connect(f"ws://{HOST}:{port}", open_timeout=1.0, close_timeout=1.0) as conn:
            message = await asyncio.wait_for(conn.recv(decode=True), 1.0)
    except (OSError, TimeoutError, InvalidHandshake, InvalidURI, ConnectionClosed):
        return None
    try:
        state = json.loads(message)
    except ValueError:
        return None
    status = state.get("status") if isinstance(state, dict) else None
    return status if status in {"live", "offline"} else None


def _start_in_background(port: int, record: Path | None) -> None:
    """Start `broadcast live` with no window, logging to logs/overlay.log; it outlives this window."""
    windowless = Path(sys.executable).with_name("pythonw.exe")
    program = windowless if windowless.is_file() else Path(sys.executable)
    command = [str(program), "-m", "broadcast", "live", "--port", str(port), "--log", str(LOG)]
    if record is not None:
        command += ["--record", str(record)]
    null = subprocess.DEVNULL
    # Its exit code isn't waited on (it runs for the whole stream); whether it came up is checked on its port instead.
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(command, cwd=REPO, creationflags=flags, stdin=null, stdout=null, stderr=null)  # noqa: S603 (our own fixed command)
    else:
        subprocess.Popen(command, cwd=REPO, start_new_session=True, stdin=null, stdout=null, stderr=null)  # noqa: S603 (same)


async def _wait_until_up(port: int) -> str | None:
    up_since: float | None = None
    for _ in range(MAX_STEPS):
        await asyncio.sleep(STEP_S)
        status = await overlay_status(port)
        if status == "live":
            return status
        if status == "offline":
            up_since = up_since if up_since is not None else time.monotonic()
            if time.monotonic() - up_since >= SETTLE_S:
                return status
    return None if up_since is None else "offline"


async def _wait_until_down(port: int) -> bool:
    for _ in range(MAX_STEPS):
        await asyncio.sleep(STEP_S)
        if await overlay_status(port) is None:
            return True
    return False


async def _show(headline: str, detail: str, seconds: float) -> None:
    print(f"\n  Mo v0 overlay: {headline}\n  {detail}\n\n  (this window closes in {seconds:.0f} s)", flush=True)
    await asyncio.sleep(seconds)


def _recording(record: Path | None) -> str:
    return "Not recording." if record is None else "Recording."


async def toggle(port: int, record: Path | None, ask: Path | None = None) -> int:
    """Stop the running overlay, or start one; show the outcome. Returns the exit code. `ask`: the folder to record
    under if the answer to the record question is yes."""
    if not 1024 <= port <= 65535:
        raise ValueError(f"port {port} is outside 1024..65535")
    if await request_stop(port):
        if await _wait_until_down(port):
            await _show("OFF", "The overlay stopped. OBS shows nothing from it now.", SHOW_S)
            return 0
        await _show("STILL RUNNING", f"It was asked to stop but hasn't. See {LOG}", FAILED_SHOW_S)
        return 1
    if record is None and ask is not None and await asyncio.to_thread(ask_record):
        record = ask
    if await overlay_status(port) is not None:  # a second press started it while the question was up
        await _show("ALREADY ON", "Another press started the overlay.", SHOW_S)
        return 0
    _start_in_background(port, record)
    status = await _wait_until_up(port)
    if status == "live":
        await _show("ON", f"iRacing connected: the overlay is showing in OBS. {_recording(record)}", SHOW_S)
    elif status == "offline":
        await _show("ON", "Waiting for iRacing: the overlay shows once you load into a session. "
                    f"{_recording(record)}", SHOW_S)
    else:
        await _show("FAILED", f"The overlay didn't start. See {LOG}", FAILED_SHOW_S)
        return 1
    return 0
