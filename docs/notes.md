# Session notes

Newest first. Update at sign-off, commit as Claude.

## 2026-11-29 (desktop, first build)

- **Built the overlay end to end:** Python package `broadcast` (telemetry checks, session YAML, standings, tower,
  popup detectors + queue, websocket hub, live reader + recorder, replay), the OBS page (`overlay/`), Check
  (`tools/check.py`: Ruff, mypy strict, 43 tests, ESLint, tsc strict) and CI. Zero findings, no baselines.
- **Replay uses Soma's recordings as they are** (same irsdk-variable layout). Oulton (24 F4s, 15 min) plays in
  ~30 s at `--speed 0`; popups matched the race. **Live mode tested against iRacing** (Sebring practice) and the
  Stream Deck toggle started and stopped it.
- Bugs real data caught: class colors (YAML reads 0xffda59 as an int), early session YAML lists only practice,
  iRacing's twin-name digits ("Smith55"), Playfair's old-style numerals ("Mo vo").
- Decisions: fonts, tower rows, radio popups wait for Soma, one-button toggle (see [ideas.md](ideas.md)).
- **Open:** real brand hex values + full-size logo (Chris); StreamXR safe edges; a test recording for the serif
  under YouTube compression; which popups go radio once Soma posts; the grid for a live race joined mid-way uses
  positions at the moment the overlay saw green (not the official grid); delete the merged phone branch?
- **Next:** set up the OBS source and Stream Deck button (docs/setup.md), run it in a race, then tune popup
  thresholds and frequency from what shows on stream.

## 2026-11-29

- Repo started from a mobile session: [ideas.md](ideas.md) brainstorm (standings tower, popups, setup) and
  [mockups/broadcast-looks.html](mockups/broadcast-looks.html) (six branding looks; leaning "Mo v0 Radio").
- Cloned to `C:\Users\chris\claude-broadcasts-iracing` on the desktop; CLAUDE.md and these notes added.
- **Next:** the mobile session's handoff.
