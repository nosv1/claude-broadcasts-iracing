# Ideas

Brainstorm for the stream overlay, 2026-11-29. Nothing is decided until Chris picks it. Mode: **just build it**
(Claude writes the code; Chris steers the design).

## Setup

- **Feed:** iRacing's sim output → SteadyXR → OBS. Quest 3 audio goes to OBS too.
- **Stream:** 1920×1080 at 60 fps, to YouTube.
- **Overlay:** an OBS browser source, 1920×1080, transparent, on top of the SteadyXR feed. Only viewers see it.
- **SteadyXR (settled 11-29):** captures iRacing's window (one eye), stabilizes it, and Chris frames/centers it in its
  crop guide; it outputs a 16:9 frame, so the overlay's margins (`--safe-x/--safe-y`) stand as they are.

## Plan

Python reads iRacing telemetry → websocket → a plain HTML page in OBS. Under
[CODING.md](https://github.com/nosv1/nosv1/blob/main/CODING.md) from the first commit.

**Boundary with Soma:** this repo has its own small telemetry reader (Claude's). Soma stays Chris's. Later, Soma
can post its calls to the overlay with one small call Chris writes on the Soma side, so neither repo depends on
the other. Soma's spoken calls already reach the stream through the Quest audio; a popup can match each call.

## Standings: TV-style timing tower

- Position, name, interval to the car ahead (or gap to the leader), pit stop count.
- Chris's row highlighted; arrows for positions gained or lost.
- Optional: iRating per driver, and a live iRating change estimate for Chris.
- Multiclass: class color and position in class.

## Popups (lower third, one at a time)

- **Catching:** "Chris catching P6 Smith, 0.4 s/lap, about 3 laps to close."
- **Under pressure:** the car behind is closing.
- **Battle:** any pair within 1 s for 2+ laps, anywhere on the field. "Fight for P4: Smith vs Jones, 0.3 s."
- **Position change:** "+2 on lap 1, P9 → P7"; an end-of-lap-1 recap, grid vs now.
- **Pit stops:** "Jones pits, rejoins P11 (stopped 32.4 s)."
- **Fastest lap / personal best:** purple flash.
- **Flags:** yellow ahead, white flag / final lap, checkered with finish and iRating change.
- **Off-track or slow car ahead** (telemetry reports track surface per car).

## Backlog

- **Soma debug screen (his, 12-30, by voice while driving):** the overlay becomes a live debug view of Soma, for
  watching the stream back. Rip out the overlay's own numbers; the screen shows Soma's (Soma serves pages at
  localhost:5317 while it runs). The UI stays. Add a corner, always on, with Soma's predictions: predicted pit
  stops, race outlook numbers. Open: does this retire the "strategy off by default" rule below (opponents watch
  the stream)? Does the overlay still run without Soma?
  **12-30, later (his):** strategy stays off the stream after all; watching a race back is now Soma's own pit wall page (its
  backlog, App: "Pit wall for watching a race back"), his video beside it. What stays here, for later: the overlay on Soma's
  numbers instead of its own, the look kept for now, live numbers rather than static popups.
- **Popups feel live (his, 12-30):** like F1's graphics. A battle popup shows the live delta ticking, not one
  number; a lap time popup runs the live lap clock with it. Moving, not static. Weigh against "no constant
  animations" below (a ticking number is cheap; check GPU in VR).

## Ground rules

- A popup queue with priorities and a minimum time between popups. Never spammy.
- Hysteresis on every threshold (no battle flicker at 0.99 / 1.01 s).
- Graphics stay at the edges; the center of the VR view is the action.
- Light on the GPU: VR, encoding and the browser source share one card. No constant animations; redraw only
  when the data changes.
- **Fuel/strategy off by default:** opponents can watch the stream.

## Dev loop

The cloud can't run iRacing. Build against a recorded session played back into the overlay; test live on the PC.

## Branding (11-29)

Mockups: [mockups/broadcast-looks.html](mockups/broadcast-looks.html) (open in a browser; the published copy is a private
Claude artifact). Six looks: Mo v0, Mo v0 Radio, Pit Wall, Soma Radio, Livery, Night Stint.

- **Leaning: Mo v0 Radio.** Chris's channel brand (Mo v0, @MoShotsYT): the M/c monogram, silver on olive charcoal,
  a high-contrast serif (Bodoni Moda) for positions and titles, Manrope for numbers and words. Popups in the Soma
  Radio format: SOMA + waveform, the spoken line, the moment named underneath. He also liked plain Soma Radio.
- **Colors are eyeballed** from a screenshot (panel ≈ #28281f → #141410, silver ≈ #f6f5f0 → #9e9d95). Real hex
  values, the gradient, and a full-size logo file are his to send.
- **Risks:** thin serif strokes may blur under YouTube 1080p compression (test-record); radio lines are long, so
  maybe only big moments (catching, fastest lap, final lap) get radio popups and the rest stay short.

## Decided (11-29, desktop session)

- **Fonts:** Playfair Display (titles, positions) + Manrope (text, numbers). Claude's pick from Chris's two
  ([mockups/font-options.html](mockups/font-options.html)): keeps a serif tie to the banner, sturdier hairlines than
  Bodoni. Fallback if it smears on a test recording: Archivo Expanded + Archivo.
- **Tower rows (Chris):** 11 rows of his class. Top 3, the car in the iRating break-even position, 3 ahead of him,
  him, 3 behind. Inside the top 11 it is simply P1-P11; 11 or fewer cars shows everyone. Skipped positions get a
  gap row with the time across the skip (MotoGP style). A thin **iR** divider sits under the break-even position.
  Interval = gap to the car directly ahead on track. Multiclass: his class as above; each other class shows its
  leader and that leader's gap to him. The iRating estimate is the community's reverse-engineered formula.
- **Radio popups wait for Soma:** Soma's calls won't reach the overlay for a while, and a "SOMA" line nobody hears on
  the stream audio would confuse viewers. The overlay's own popups use the short style; the radio style is built
  and switches on per popup kind (`RADIO_KINDS` in `popups.py`) once Soma posts its calls.
- **One button:** a Stream Deck "Open" action on `scripts/overlay-toggle.cmd` starts the overlay live, or stops it
  if it is running. The OBS source stays in the scene and shows nothing while it is off.
- **Code goes straight to main** (CLAUDE.md, 11-29); the phone session's branch was already in main.

## Decided (11-29, later)

- **Driver marks** in the tower's gap column: BLACK, SLOW (a furled black flag held 4 s or more: the slowdown being
  served; shorter is a warning), REPAIR (meatball), TOW, DQ. Popups for these only for Chris, cars within 3 places of
  him, and the top 3. From the Oulton data: black and meatball last until a pit stop, slowdowns clear on track.
- **Tows:** Chris's from iRacing's tow timer (shown as TOW 0:45); other cars' from a jump off track or from the track
  straight into their pit stall. A towed car keeps its pre-tow place in the order until it leaves the pits.
- **Wet tyres:** a blue W beside the name; pit popups say "on wets" / "on slicks" when that changes.
- **Weather:** the footer replaces the track name ("Dry · Track 22°C", or "Wet · Rain"; plain words Dry, Damp, Wet, Very Wet, Soaked);
  popups for rain starting/stopping, a wet race declared, and the track two steps wetter or drier for 30 s.
- **Endurance:** the last tower holds for 2 min with "Reconnecting…" while the sim restarts (PC <-> VR); the grid
  comes from qualifying results, so joining late still shows positions gained; clocks show hours; team races show
  team names. With the sim closed there is no data at all: spectate in the sim (any mode) to keep the overlay fed.
