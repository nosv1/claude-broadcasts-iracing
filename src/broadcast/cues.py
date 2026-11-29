"""Sound cues for the Stream Deck button, heard in the headset: the overlay started, found iRacing, lost it, stopped,
or failed to start. Short tone patterns through Windows' default audio device (where Link sends the headset's
audio); silent on other systems. Each plays on its own thread so the telemetry loop never waits on a beep.
"""

import logging
import sys
import threading
import time

logger = logging.getLogger(__name__)

type Notes = tuple[tuple[int, int], ...]  # (frequency in Hz, or 0 for a rest; milliseconds)

STARTED: Notes = ((660, 90), (880, 140))
CONNECTED: Notes = ((880, 70), (0, 50), (880, 70))
LOST: Notes = ((660, 70), (0, 50), (660, 70))
STOPPED: Notes = ((880, 90), (520, 180))
FAILED: Notes = ((330, 250),)
MAX_NOTES = 8


def _play(notes: Notes) -> None:
    # Inside a platform block (not after an early return) so mypy on Linux, as in CI, skips it without complaint.
    if sys.platform == "win32":
        import winsound  # noqa: PLC0415 (Windows-only module, imported only on Windows)

        try:
            for freq, ms in notes[:MAX_NOTES]:
                if freq == 0:
                    time.sleep(ms / 1000)
                else:
                    winsound.Beep(freq, ms)
        except RuntimeError as err:  # no sound device: the cue is a nicety, the overlay carries on
            logger.warning("sound cue failed: %s", err)


def cue(notes: Notes, *, wait: bool = False) -> None:
    """Play `notes` on a thread; `wait` holds the caller until it ends (for a cue just before the process exits)."""
    if not notes or len(notes) > MAX_NOTES:
        raise ValueError(f"a cue has 1..{MAX_NOTES} notes, got {len(notes)}")
    if any(not (freq == 0 or 37 <= freq <= 32767) or ms <= 0 for freq, ms in notes):
        raise ValueError(f"notes out of range: {notes}")
    player = threading.Thread(target=_play, args=(notes,), daemon=True, name="cue")
    player.start()
    if wait:
        player.join(timeout=sum(ms for _, ms in notes) / 1000 + 1.0)
