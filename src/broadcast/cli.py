"""Command line: `broadcast replay <folder>`, `broadcast live`, `broadcast toggle` (the Stream Deck button)."""

import argparse
import asyncio
import errno
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING

from broadcast.cues import FAILED, STARTED, STOPPED, cue
from broadcast.engine import OFFLINE
from broadcast.live import LiveSource, Recorder
from broadcast.replay import Recording
from broadcast.run import ReplayOptions, play, run_live
from broadcast.server import DEFAULT_PORT, Hub
from broadcast.toggle import REPO, toggle
from broadcast.trackmap import MapStore

if TYPE_CHECKING:
    from collections.abc import Sequence

logger = logging.getLogger("broadcast")

LOG_BYTES = 1_000_000
MAPS = REPO / "tracks"
LOG_BACKUPS = 2
GOODBYE_S = 0.3
PORT_IN_USE_WINDOWS = 10048  # WSAEADDRINUSE: Windows reports this, not errno.EADDRINUSE


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--port", type=int, default=DEFAULT_PORT, help="websocket port (default 8765)")
    common.add_argument("--log", type=Path, help="log to this file (rotated at 1 MB) instead of the terminal")
    parser = argparse.ArgumentParser(prog="broadcast", description="iRacing stream overlay")
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("replay", parents=[common], help="play a recording into the overlay")
    replay.add_argument("folder", type=Path, help="a recording folder (frames.txt + yaml_history/)")
    replay.add_argument("--speed", type=float, default=1.0, help="1 is real time; 0 is as fast as possible")
    replay.add_argument("--session", type=int, help="session number to play (default: the race; -1: all)")
    replay.add_argument("--from-lap", type=int, default=0, help="skip ahead to this lap")
    replay.add_argument("--print", action="store_true", dest="show", help="print popups as they show")
    replay.add_argument("--no-server", action="store_true", help="don't serve the overlay (use with --print)")
    for name, text in (("live", "run live from iRacing"), ("toggle", "stop the running overlay, or start it live")):
        command = commands.add_parser(name, parents=[common], help=text)
        command.add_argument("--record", type=Path, help="also record the session under this folder")
        if name == "toggle":
            command.add_argument("--ask-record", type=Path, help="ask first whether to record under this folder")
    return parser


def _setup_logging(path: Path | None) -> None:
    if path is None:
        handler: logging.Handler = logging.StreamHandler(sys.stderr)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=LOG_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    # The Stream Deck key checks the port once a second; per-connection lines from the library would flood the log.
    logging.getLogger("websockets.server").setLevel(logging.WARNING)


async def _replay(args: argparse.Namespace) -> int:
    recording = Recording(args.folder)
    options = ReplayOptions(speed=args.speed, session=args.session, from_lap=args.from_lap, show=args.show,
                            maps=MapStore(MAPS))
    if args.no_server:
        shown = await play(recording, options, None)
        logger.info("played %d frames", shown)
        return 0
    hub = Hub()
    async with hub.serving(args.port):
        shown = await play(recording, options, hub)
        hub.publish(OFFLINE)
        await asyncio.sleep(GOODBYE_S)
    logger.info("played %d frames", shown)
    return 0


async def _live(args: argparse.Namespace) -> int:
    recorder = Recorder(args.record) if args.record is not None else None
    source = LiveSource(recorder)
    hub = Hub()
    try:
        async with hub.serving(args.port):
            cue(STARTED)
            await run_live(source, hub, MapStore(MAPS))
            hub.publish(OFFLINE)
            await asyncio.sleep(GOODBYE_S)
    finally:
        source.close()
    logger.info("overlay stopped")
    cue(STOPPED, wait=True)
    return 0


async def _run(args: argparse.Namespace) -> int:
    if args.command == "replay":
        return await _replay(args)
    if args.command == "live":
        return await _live(args)
    if args.command == "toggle":
        return await toggle(args.port, args.record, args.ask_record)
    raise ValueError(f"unknown command {args.command!r}")


def _explain(err: Exception, port: int) -> str:
    """The error in words; a busy port almost always means the overlay is already running."""
    if isinstance(err, OSError) and err.errno in {errno.EADDRINUSE, PORT_IN_USE_WINDOWS}:
        return (f"port {port} is taken, so the overlay is probably already running (the Stream Deck key, or another "
                "terminal). Stop it with the key or `uv run broadcast toggle`, then try again.")
    return str(err)


def main(argv: Sequence[str] | None = None) -> int:
    """Run a command; returns the process exit code."""
    args = _parser().parse_args(argv)
    _setup_logging(args.log)
    try:
        return asyncio.run(_run(args))
    except KeyboardInterrupt:  # Ctrl+C is how a terminal run ends
        logger.info("stopped")
        return 0
    except (OSError, ValueError) as err:
        logger.error("%s", _explain(err, args.port))  # noqa: TRY400 (a one-line reason; no traceback needed)
        if args.command != "replay":
            cue(FAILED, wait=True)  # the Stream Deck press didn't take: say so in the headset
        return 1
