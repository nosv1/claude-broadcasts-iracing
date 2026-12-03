"""The track map: learn a track's shape from one lap by the player, then place every car on it (Chris, 12-02).

iRacing gives each car's place around the lap but no coordinates. The player's speed and compass heading give the
shape: adding up each small move draws the lap, and the small error at the end is spread over the whole lap. A shape is
learned once per track and saved, so only the first lap at a new track has no map.
"""

import itertools
import json
import logging
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from broadcast.standings import Field, Standing
    from broadcast.telemetry import Frame

type Json = dict[str, object]
type Point = tuple[float, float]

logger = logging.getLogger(__name__)

POINTS = 240
SIZE = 1000.0  # the longer side of a saved shape
MAX_SAMPLES = 12_000  # 20 minutes at 10 a second
MAX_STEP = 0.02
MAX_GAP_S = 0.5
MIN_LENGTH_M = 200.0
MAX_CLOSE_ERROR = 0.05  # the lap must come back to its start within this share of its length
MAX_FILE_BYTES = 100_000
EVERY_S = 0.2
# Marks that flash a car's dot. Not blue: advisory, and it can last for minutes.
FLASHES = frozenset({"DQ", "TOW", "BLACK", "SLOW", "REPAIR", "YELLOW"})


def _close(samples: Sequence[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    """Spread the error between the lap's end and its start evenly along it."""
    _, end_x, end_y = samples[-1]
    return [(pct, x - end_x * pct, y - end_y * pct) for pct, x, y in samples]


def _resample(samples: Sequence[tuple[float, float, float]]) -> list[Point]:
    """POINTS points evenly spaced around the lap."""
    out: list[Point] = []
    index = 0
    for step in range(POINTS):
        pct = step / POINTS
        for _ in range(len(samples)):
            if index + 2 >= len(samples) or samples[index + 1][0] >= pct:
                break
            index += 1
        (p0, x0, y0), (p1, x1, y1) = samples[index], samples[index + 1]
        share = min(max((pct - p0) / (p1 - p0), 0.0), 1.0) if p1 > p0 else 0.0
        out.append((x0 + (x1 - x0) * share, y0 + (y1 - y0) * share))
    return out


def _fit(points: Sequence[Point]) -> tuple[Point, ...]:
    """Move and scale into a box whose longer side is SIZE, with north up (screen y grows downward)."""
    xs, ys = [p[0] for p in points], [-p[1] for p in points]
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    scale = SIZE / span
    return tuple((round((x - min(xs)) * scale, 1), round((y - min(ys)) * scale, 1))
                 for x, y in zip(xs, ys, strict=True))


def shape_of(samples: Sequence[tuple[float, float, float]]) -> tuple[Point, ...] | None:
    """The track's shape from one lap of (lap fraction, metres east, metres north), or None when it doesn't close."""
    if len(samples) < POINTS // 4:
        return None
    length = sum(math.dist(a[1:], b[1:]) for a, b in itertools.pairwise(samples))
    if length < MIN_LENGTH_M or math.hypot(samples[-1][1], samples[-1][2]) > length * MAX_CLOSE_ERROR:
        return None
    return _fit(_resample(_close(samples)))


def place(shape: Sequence[Point], pct: float) -> Point:
    """Where a car this far around the lap is."""
    if not shape or not 0 <= pct <= 1:
        raise ValueError(f"can't place a car at {pct} on {len(shape)} points")
    exact = pct * len(shape)
    index, share = int(exact) % len(shape), exact - int(exact)
    (x0, y0), (x1, y1) = shape[index], shape[(index + 1) % len(shape)]
    return round(x0 + (x1 - x0) * share, 1), round(y0 + (y1 - y0) * share, 1)


class MapStore:
    """Saved shapes: one file per track under `folder`."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def load(self, track_id: int) -> tuple[Point, ...] | None:
        """The saved shape, or None when there isn't a good one."""
        path = self._folder / f"{track_id}.json"
        try:
            if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
                return None
            raw = json.loads(path.read_text(encoding="utf-8"))
            points = tuple((float(x), float(y)) for x, y in raw)
        except (OSError, ValueError, TypeError) as err:
            logger.warning("can't read the track map %s: %s", path, err)
            return None
        good = len(points) == POINTS and all(math.isfinite(v) and 0 <= v <= SIZE for p in points for v in p)
        return points if good else None

    def save(self, track_id: int, shape: Sequence[Point]) -> None:
        """Keep the shape for next time."""
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            (self._folder / f"{track_id}.json").write_text(json.dumps(shape), encoding="utf-8")
        except OSError as err:
            logger.warning("can't save the track map: %s", err)


class MapWatch:
    """The map of the current track: saved, or learned from the player's first full lap outside the pits."""

    def __init__(self, store: MapStore | None) -> None:
        self._store = store
        self._track = 0
        self._shape: tuple[Point, ...] | None = None
        self._samples: list[tuple[float, float, float]] | None = None  # None: waiting for the start line
        self._last = (0.0, -1.0)  # (session time, lap fraction)
        self._drawn_at = -1e9
        self._json: Json | None = None

    @property
    def shape(self) -> tuple[Point, ...] | None:
        """The track's shape, once known."""
        return self._shape

    def update(self, field: Field, marks: Mapping[int, str]) -> Json | None:
        """The map to show now, or None while the shape isn't known. `marks`: CarIdx -> its mark (flash_marks)."""
        if field.info.track_id != self._track:
            self._track, self._samples, self._json = field.info.track_id, None, None
            known = self._store is not None and self._track > 0
            self._shape = self._store.load(self._track) if self._store is not None and known else None
        if self._shape is None:
            self._learn(field.frame)
        now = field.frame.session_time
        if self._shape is not None and not 0 <= now - self._drawn_at < EVERY_S:
            self._drawn_at, self._json = now, draw(field, self._shape, marks)
        return self._json

    def _learn(self, frame: Frame) -> None:
        car, motion = frame.car(frame.player_idx), frame.motion
        now, pct = frame.session_time, -1.0 if car is None else car.lap_pct
        (before, last), self._last = self._last, (now, pct)
        if car is None or motion is None or not car.in_world or car.on_pit_road or pct < 0 or last < 0:
            self._samples = None
            return
        step, gap = pct - last, now - before
        wrapped = step < -0.5
        step += 1.0 if wrapped else 0.0
        if not 0 <= step <= MAX_STEP or not 0 <= gap <= MAX_GAP_S:
            self._samples = None
            return
        if self._samples is not None and len(self._samples) < MAX_SAMPLES:
            _, x, y = self._samples[-1]
            east, north = motion.velocity()
            self._samples.append((1.0 if wrapped else pct, x + east * gap, y + north * gap))
        if wrapped:
            self._finish()

    def _finish(self) -> None:
        """The player crossed the line: use the lap if it closes, and start another."""
        shape = None if self._samples is None else shape_of(self._samples)
        self._samples = [(0.0, 0.0, 0.0)]
        if shape is None:
            return
        self._shape = shape
        logger.info("learned the track map")
        if self._store is not None and self._track > 0:
            self._store.save(self._track, shape)


def _kind(field: Field, row: Standing) -> str:
    if field.me is not None and row.car.idx == field.me.car.idx:
        return "me"
    if row.car.on_pit_road:
        return "pit"
    mine = field.me is None or row.driver.class_id == field.me.driver.class_id
    return "lead" if row.pos == 1 and mine else "car"


def flash_marks(marks: Mapping[int, str], trouble: frozenset[int]) -> dict[int, str]:
    """Each car's mark for the map: its driver mark, or YELLOW when it has none (or only blue) and is in trouble."""
    out = dict.fromkeys(trouble, "YELLOW")
    out.update({idx: mark for idx, mark in marks.items() if mark in FLASHES})
    return out


def draw(field: Field, shape: Sequence[Point], marks: Mapping[int, str]) -> Json:
    """The map as the page gets it. The player comes last, so it is drawn on top."""
    cars: list[Json] = []
    for group in field.classes.values():
        for row in group:
            if not row.car.in_world or not 0 <= row.car.lap_pct <= 1:
                continue
            x, y = place(shape, row.car.lap_pct)
            color = row.driver.class_color if field.info.multiclass else "#9a998f"
            # A car in the pits never flashes: it was distracting (Chris, 12-02).
            mark = None if row.car.on_pit_road else marks.get(row.car.idx)
            cars.append({"x": x, "y": y, "kind": _kind(field, row), "color": color,
                         "flash": None if mark is None else mark.lower()})
    order = {"pit": 0, "car": 1, "lead": 2, "me": 3}
    cars.sort(key=lambda c: order[str(c["kind"])])
    me = "" if field.me is None else field.me.driver.surname
    return {"path": [list(p) for p in shape], "cars": cars, "me": me}
