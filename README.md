# claude-broadcasts-iracing

The stream overlay for Mo v0's iRacing broadcasts: Python reads iRacing telemetry and sends it over a local websocket
to a plain HTML page that OBS shows as a transparent 1920×1080 browser source. A timing tower (top left), popups
for battles, catching, pit stops, fastest laps and flags (lower left), and the channel bug (top right).

```
uv sync && npm ci                                   # once
uv run broadcast live                               # from iRacing
uv run broadcast replay <recording> --speed 4       # a recorded session, four times real speed
uv run python tools/check.py                        # lint, types, tests
```

OBS and Stream Deck setup: [docs/setup.md](docs/setup.md). Plans and decisions: [docs/ideas.md](docs/ideas.md).
