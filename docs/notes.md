# Session notes

Newest first. Update at sign-off, commit as Claude.

## 2026-12-13 (project thread, afternoon)

- **Replay reads Soma's archived recordings** (his ask: "ensure testing is still possible"). Since 12-13 Soma moves each
  finished recording to `OneDrive/Soma shares/<kind>/<series>/<start time>/` as `frames.txt.gz` + `yaml_history.tar.gz`
  and deletes the raw copy, so `../iracing-soma/recordings` is empty. `Recording` now takes either layout; the YAML
  archive is read front to back (a gzip stream can't seek), one file at a time.
- Checked: this repo's 12-09 recording archived by hand replays with the same 108 popup lines as the raw one; Soma's
  Pocono 12-09 archive (77k frames) plays in about 2 min at `--speed 0` (P20 to P11).
- **Weather waits 10 s into a session** (his OK; "this was a problem with DRE too"): iRacing reports placeholder
  weather at a session start (Pocono: track 32.6°C for 5 s, then 20.6°C), which made a "Track 69°F, -22°F" popup at
  0:06. Now the first 10 s the watch sees are ignored; Pocono's replay lost that one popup and nothing else.
- **Soma feed to the overlay** (calls + race state): proposed, his to decide later. He isn't sure he wants the overlay
  to need Soma running, so any feed stays optional with the overlay's own reader as the fallback. The CLAUDE.md
  boundary line (Soma side is his to write) predates Soma's 12-08 "Claude builds" switch.

## 2026-12-07 (desktop, afternoon)

- **Maker logos on the tower** (his ask): a column between position and name. CarPath -> logo in `makes.py` (prefixes;
  Aston Martin is "amvantage", Mercedes uses the AMG mark since Simple Icons has no star). 21 SVGs from Simple Icons
  16.40.0 (CC0) in `overlay/assets/makes/`; a car with no logo (Dallara, Ray, Formula iR) gets an empty cell.
- One colour like the rest of the tower: grey on dark rows (`filter: invert(.78)`), black on his silver row. An `<img>`,
  not a CSS mask: the mask was refused for the page opened as a local file (how OBS opens it), seen in the render.
- The 12-05 recording: all 39 cars got a logo. Seen only in the demo render, not live in OBS.
- **Brand colours tried, then dropped (his call: "ditch the colors, icons look good"):** the tower draws every logo
  grey again (`filter: brightness(0) invert(.78)`, so the fills in the SVGs don't matter); the McLaren speedmark stays.
  What was tried: the fill is written into each SVG. Simple Icons' hex, lightened (same hue) until
  3:1 against the tower's lighter band #303023; black brands (Acura, AMG, Cadillac, Kia, Mazda) are silver #c9c8c0.
  McLaren is the speedmark alone (his ask: the wordmark is long), cut from the wordmark's first shape, papaya #ff8000
  (Claude's call). His silver row draws them black. Colours were set by a one-off script, not kept; the test checks
  every SVG has a fill.
- Still small: AMG and Aston Martin (wide marks). Not raised yet.

## 2026-12-03 (desktop, night)

- **Lap times beside the tower** (`laps.py`, his idea): when a car finishes a lap, its time shows for 8 s to the right
  of its row. Purple = fastest of anyone in the class this session; green = the driver's best of the stint; yellow =
  slower than that; grey = nothing fair to compare with (lap 1, pit and caution laps, the first full lap of a stint).
  A stint ends when the car stops in its stall, so a drive-through doesn't end it. Claude's calls: the 8 s, the grey,
  purple per class, and showing it in practice and qualifying too.
- iRacing posts a lap time 1 to 2 s after the line, and -1 for a lap it doesn't time (nothing shows then).
- Checked on tonight's recording (`recordings/20261203-194552`, race): 372 of 389 laps shown; 16 of the others were -1
  and one finished as the recording ended. Up to 10 show at once in the whole field.
- The footer dropped "Declared Wet" (too long for the tower); its popup stays.
- **No forecast for apps:** no forecast field in the telemetry or session info we record, and a forum answer says iRacing
  doesn't publish it to apps (undated; a web data API may have a rough one, not checked). It only shows in the sim.
- **Rain % and arrow in the footer** (his OK): "Very Wet · Rain 52% ↓". The arrow compares now with 3 minutes ago (on
  at a 5-point change, off under 3). Tonight: down 18.6-21.6 min, up 22.2-26.8 min, nothing during the steady rain.
- **Wet-tyre W in its own column** at the right of the name (his call): the interval column has a least width and
  LEADER is smaller so the Ws line up; the position column and column gaps gave up the space, so names keep theirs.
- **Signed off 12-03:** he watched the replay (lap times, footer); W column and rain arrow seen only in renders.
- **Next:** he looks at it live; is 8 s right, and should the grey ones show at all?

## 2026-12-02 (desktop, night)

- **Popup names match the tower** ("Ryan I", not "I"): everything after the first initial.
- **Battle popups only for Chris's own fights** (his call: it's a stream of his race). The tower still marks every
  fight. Battles, catching and pressure are off under caution: the pace car bunches the field (seen at Miami).
- **New popups about Chris's race** (`myrace.py`): after lap 1, the race so far (every 6 min, only if his place
  changed), and the projected finish (last 15 min, from each car's recent lap times; ignores pit stops to come).
- **Battle popup has an F1-style sector table** (`sectors.py`): his car vs the rival, last 3 clean laps, each cell in
  the faster car's colour (silver = Chris, dark red = rival), on screen 12 s. Sector times come from each car's track
  position; lap totals match iRacing's lap times to about 0.001 s (typical). Lap 1, pit laps and cautions don't count.
- **Track map under the LIVE card** (`trackmap.py`, his pick). The shape is learned from Chris's first full lap outside
  the pits (heading + speed), saved in `tracks/<TrackID>.json` (gitignored), redrawn 5 times a second. Four tracks
  learned from Soma's recordings look right. The 11-29 Sebring recording can't teach one (no heading or speed in it).
- **Map look (his picks):** no panel behind it (an exception to "no transparency"), pit cars are plain
  dark dots that never flash (rings with a key were tried and dropped), his dot is silver (a red ring was out of theme), the leader
  is purple (gold looked like the yellow flash).
  Dots flash for black, meatball, slowdown, tow and DQ; yellow means stopped or crawling on track (`trouble.py`:
  iRacing doesn't say who caused a yellow). Blue doesn't flash (Claude's call: it can last minutes).
- The tower's iR tag now reads "iR +/−". The title's grey-to-white gradient stays.
- **The Stream Deck button asks whether to record** as it starts the overlay (his idea: decide on the day). No answer
  in 20 s means record (Claude's call). Tonight's Miami race was not recorded: the button never passed `--record`.
- Untested on an oval: none of the recordings has been checked for a full-course caution.
- **Signed off 12-02:** he watched the Oulton replay and the map looks good.
- **Next:** press the real Stream Deck key once (question, then recording) before a stream; run the map live; a real oval
  caution. His key is still the plain Open action; swapping it for **Mo v0 > Overlay on/off** gives the logo and LIVE/OFF.
- **Ideas:** he may want his Stream Deck redesigned later. On lap 1-2 nearly every tower position is red (everyone is in
  a fight), so the red says little then: ask him about it.

## 2026-11-29 (desktop, night)

- **No transparency anywhere** (every panel, line, tint solid); rounded corners on tower, popup and LIVE card, with
  the top strip painted into the tower's background so the corners clip it.
- **Track flags change the tower, no popups:** a strip in the flag's colour (checker for checkered) and the label
  names it; caution = yellow strip + a yellow CAUTION chip (a full yellow header felt wrong). FINISH popup stays.
- **Blue flags:** iRacing sets them for the player only (Sebring data), so others' are inferred (a car a lap+ ahead
  or of a faster class within 1.5 s behind on track) and shown as BLUE in the tower only. Advisory in GT, so a car
  can stay BLUE for minutes (Lee at Oulton).
- Team races: tower names alternate, team 20 s then driver 10 s.
- **Process slip:** pushed d239ded with Check failing (output filtered, exit code lost); fixed in cb89bac. Commits
  are now gated on Check's exit code.

## 2026-11-29 (desktop, evening)

- **First real race recorded:** Sebring GT3 team event (solo), ~80 min, 260 MB at `recordings/20261129-110051`
  (gitignored; retired early, office too hot). Replay showed a PIT STOP popup every 9 s through the pit window: pit
  popups now only for Chris, cars within 3, and the top 3 (5 instead of ~35 in that window, ~1 popup a minute overall).
- Driver-change popup + 20 s blue row with the new driver; track-temp popup (3°C step).
- Look: tower and LIVE card solid (YouTube smears see-through panels); rows baseline-aligned (Playfair sat low);
  caps for labels/status words, title case for header and weather; no "left" in the header; hollow outlined numbers
  tried and dropped; wetness in plain words (Dry, Damp, Wet, Very Wet, Soaked); popup titles one line.
- **Preview without iRacing:** `uv run python tools/preview.py <out.html>` builds a one-file page; published as the
  "Mo v0 Overlay Preview" artifact (https://claude.ai/artifact/M669yiMx1gKejVGXSP2LyD).
- **Team races:** names alternate, team for 20 s then the driver in the car for 10 s (his call); popups keep team names.

## 2026-11-29 (desktop, afternoon)

- Driver marks (black, slowdown, meatball, tow, DQ), wet-tyre badge, weather footer and popups, endurance handling
  (reconnect hold, qualifying grid, hour clock, team names): see ideas.md "Decided (11-29, later)". 60 tests.
- Real data caught two bugs: network blips made cars flash OUT and drop to the bottom (now held for 5 s); a tow put
  Bahri at P1 because his stall is past the line (now his pre-tow distance is kept while in the pits).

## 2026-11-29 (desktop, later)

- **Logo + real colors:** the bug uses `mo silver on gradient.png`; panels and silver take its sampled colors
  (#0f0f0b / #303023 band, #acacac to #f0f0f0 silver). Brand hex values: done.
- **"Is it on?" signals:** a Stream Deck plugin key (LIVE / OFF from a port probe once a second; installed as a
  junction into Stream Deck's Plugins), a small console window per press (ON · iRacing connected / waiting, OFF,
  FAILED), and sound cues (Chris didn't hear them; the window is the one he asked for).
- **Mirror:** Oculus Mirror never attaches ("waiting for VR session") on his Link setup, though iRacing renders
  through the Oculus SDK and nothing runs elevated; Meta's logs have no mirror lines at all. Dropped. **SteadyXR**
  (the phone notes said "StreamXR") does the centering and stabilizing; its 4K output is more than its ~1900 px
  source needs (suggested 1080p to save GPU).
- **Rule from Chris: never screenshot his desktop** (I did once while debugging the mirror; deleted it; saved to
  memory). Headless renders of the overlay page are fine.
- **Waiting state:** while the overlay runs with no iRacing data (sim loading, menus) the page shows the Mo v0 bug
  alone with a grey dot; red dot + tower once data flows; nothing at all when the overlay is off.
- **iRacing window:** my "bigger window" idea (2560x1440 in rendererDX11Oculus.ini) threw off SteadyXR's framing;
  reverted to maximized 1902x991 (backup: `rendererDX11Oculus.ini.bak-before-revert`). Don't suggest it again.
- **Open:** a YouTube test stream (Private) for the serif under compression; which popups go radio once Soma posts;
  tune popup thresholds after a real race on stream.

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
