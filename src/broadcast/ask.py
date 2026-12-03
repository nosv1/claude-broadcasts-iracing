"""The "record this race?" question the Stream Deck button asks as it starts the overlay (Chris, 12-02).

No answer in 20 s means yes: a recording can be deleted, but a missed race can't be recorded later.
"""

import shutil
import subprocess

ASK_S = 20
EXTRA_S = 15  # for PowerShell to start and close
NO = "7"  # what the Windows Yes/No box returns for No
_BOX = 4 + 32 + 4096 + 65536  # Yes/No buttons, question mark, always on top, take the focus


def answer_means_record(answer: str) -> bool:
    """Only a clear No means no."""
    return answer.strip() != NO


def ask_record() -> bool:
    """Show the question; True to record. Without Windows there is no box to show, so nothing is recorded."""
    program = shutil.which("powershell")
    if program is None:
        return False
    text = f"Record this race? (Recording starts by itself in {ASK_S} seconds.)"
    script = f"(New-Object -ComObject WScript.Shell).Popup('{text}', {ASK_S}, 'Mo v0 overlay', {_BOX})"
    try:
        done = subprocess.run([program, "-NoProfile", "-Command", script], capture_output=True, text=True,  # noqa: S603 (our own fixed command)
                              timeout=ASK_S + EXTRA_S, check=True)
    except (OSError, subprocess.SubprocessError) as err:
        print(f"The record question failed ({err}); recording anyway.")
        return True
    return answer_means_record(done.stdout)
