# claude-broadcasts-iracing

A stream overlay for Chris's iRacing broadcasts: Python reads iRacing telemetry and sends it over a
websocket to a plain HTML page shown as an OBS browser source (1920×1080, transparent) on top of the
SteadyXR feed, streamed to YouTube.

## Read first

**Before anything else this session, fetch and read Chris's profile:**
https://raw.githubusercontent.com/nosv1/nosv1/main/PROFILE.md

It says who he is and how to work with him. It applies here unless this file says otherwise. If the
fetch fails, say so; don't proceed as a generic assistant.

**Before writing any code, fetch and read the coding standard:**
https://raw.githubusercontent.com/nosv1/nosv1/main/CODING.md

Then read this repo's [docs/notes.md](docs/notes.md) (session notes; update at sign-off, commit as
Claude) and [docs/ideas.md](docs/ideas.md) (the brainstorm; nothing is decided until Chris picks it).

## This project

- **Mode:** "just build it" (his call, 2026-11-29). Claude writes the code; Chris steers the design.
- **Fair game for me:** all of it: telemetry reader, websocket server, overlay page, OBS setup notes.
- **Boundary with Soma:** this repo has its own small telemetry reader (Claude's).
  [iracing-soma](https://github.com/nosv1/iracing-soma) stays Chris's. If Soma posts its calls to the
  overlay, that one call on the Soma side is his to write. Neither repo depends on the other.
- **Run it:** setup once with `uv sync` and `npm ci`. Then `uv run broadcast live` (from iRacing),
  `uv run broadcast replay <recording folder> [--speed 4] [--from-lap 8]`, or `uv run broadcast replay <folder>
  --speed 0 --print --no-server` to list the popups a race would show. Soma's recordings
  play as they are: raw while Soma writes them, and archived once finished (`frames.txt.gz` +
  `yaml_history.tar.gz` in `~/OneDrive/Soma shares/<kind>/<series>/<start time>/`, since 12-13). Stream Deck and OBS setup: [docs/setup.md](docs/setup.md).
  To view the page without Python, open `overlay/index.html?demo=short&bg=1` in a browser.

## Coding standard

[CODING.md](https://github.com/nosv1/nosv1/blob/main/CODING.md) in the hub, at its strictest settings,
from the first commit. Every code change, without being reminded: read it first; run **Check** before
every commit (don't push and let CI find it); in the reply, say which rules the change touched and that
Check passed; new and changed code meets every rule in full. Baselines only shrink.

- **Check:** `uv run python tools/check.py` (Ruff, mypy strict, pytest, ESLint `--max-warnings 0`, `tsc`
  strict). CI runs the same file on every push. No baselines: the repo started under the standard.
- **Rule 5 failures here:** the overlay must never break the stream. Telemetry or socket failures log and
  fall back to a safe state (hide the widget, show last known value); they don't crash the reader. In code:
  telemetry and session data that fail their checks raise `BadDataError` (a `ValueError`); live mode logs it and
  shows nothing (`SafeEngine`), replays run strict so bugs surface. The page drops a malformed message and hides
  itself 3 s after the socket drops.

## Git

- Commits authored as Claude (`--author="Claude <noreply@anthropic.com>"`), explicit paths only, never
  `git add -A` or `git add .`.
- Code and notes push straight to `main` (his call, 2026-11-29). Pull before starting: other sessions
  (phone, cloud) work in this repo too.
