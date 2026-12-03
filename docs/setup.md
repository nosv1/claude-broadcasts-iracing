# Setup: OBS and the Stream Deck button

## Once

1. In this folder: `uv sync` and `npm ci` (npm only matters for Check).
2. **OBS:** add a **Browser** source to the stream scene, above the SteadyXR source.
   - Tick **Local file** and pick `overlay/index.html` in this folder.
   - Width **1920**, height **1080**. Leave the custom CSS as it is (it keeps the background transparent).
   - Untick "Shutdown source when not visible" so it stays connected between scene switches.
   The page reconnects by itself, so it can stay in the scene all the time: it shows nothing until the overlay
   is running, and hides itself within 3 seconds after it stops.
3. **Stream Deck key:** run `scripts\install-streamdeck-plugin.cmd` once (it links the plugin from this repo into
   Stream Deck and restarts Stream Deck), then drag **Mo v0 › Overlay on/off** onto a key. A press starts the overlay
   live from iRacing, or stops it if it's running. Starting asks whether to record; with no answer in 20 s it records
   (under `recordings/`). The key shows **LIVE** (logo lit, red tag) while the overlay is
   running and **OFF** (dimmed) when it isn't, checked once a second, so it stays right however the overlay was
   started. The log is `logs\overlay.log`. Without the plugin, a plain **System › Open** action on
   `scripts\overlay-toggle.cmd` does the same press, with no light.
4. **Sound cues** (heard in the headset over Link): rising two notes when the overlay starts, a double blip when it
   finds iRacing, a lower double blip if it loses iRacing, falling two notes when it stops, one low tone if a
   start failed.

## Checking it without a race

- Open `overlay/index.html?demo=short&bg=1` in a browser: sample data, no Python needed (`demo=radio` for the
  radio popup style).
- Play a recorded race into OBS: `uv run broadcast replay ..\iracing-soma\recordings\20261019-175649 --speed 4`.
- Record a session for later: `uv run broadcast live --record recordings`.

## Options

- `--port 8765` on any command, and `?ws=ws://127.0.0.1:8765` on the page, if that port is taken.
- Screen-edge margins: `--safe-x` and `--safe-y` at the top of `overlay/overlay.css`. SteadyXR outputs a framed 16:9
  image, so the defaults are fine.
