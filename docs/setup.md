# Setup: OBS and the Stream Deck button

## Once

1. In this folder: `uv sync` and `npm ci` (npm only matters for Check).
2. **OBS:** add a **Browser** source to the stream scene, above the StreamXR source.
   - Tick **Local file** and pick `overlay/index.html` in this folder.
   - Width **1920**, height **1080**. Leave the custom CSS as it is (it keeps the background transparent).
   - Untick "Shutdown source when not visible" so it stays connected between scene switches.
   The page reconnects by itself, so it can stay in the scene all the time: it shows nothing until the overlay
   is running, and hides itself within 3 seconds after it stops.
3. **Stream Deck:** add a **System › Open** action and point it at `scripts\overlay-toggle.cmd`. One press starts
   the overlay (live from iRacing); the next press stops it. No window stays open; the log is `logs\overlay.log`.

## Checking it without a race

- Open `overlay/index.html?demo=short&bg=1` in a browser: sample data, no Python needed (`demo=radio` for the
  radio popup style).
- Play a recorded race into OBS: `uv run broadcast replay ..\iracing-soma\recordings\20261019-175649 --speed 4`.
- Record a session for later: `uv run broadcast live --record recordings`.

## Options

- `--port 8765` on any command, and `?ws=ws://127.0.0.1:8765` on the page, if that port is taken.
- Screen-edge margins: `--safe-x` and `--safe-y` at the top of `overlay/overlay.css` (open item: how much of the
  StreamXR frame is safe).
