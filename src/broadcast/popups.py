"""Popups and the queue that paces them: one on screen at a time, highest priority first, a quiet gap between
them, and anything that waited too long dropped (old news is worse than none).

All times are session seconds, so a sped-up replay paces popups the same way a live race does.
"""

from dataclasses import dataclass

type Json = dict[str, object]

MAX_QUEUED = 8
MIN_GAP_S = 3.0
SHOW_S = {"short": 6.0, "radio": 8.0}
SECTORS_SHOW_S = 12.0  # a sector table takes longer to read

# Which popups use the long radio style. Empty until Soma posts its own calls (Chris, 11-29): a "SOMA" line that
# nobody hears on the stream audio would confuse viewers. Open item: which moments get radio once Soma is wired.
RADIO_KINDS: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Popup:
    """One popup. `key` identifies the moment so the same one isn't queued twice; `line` is the spoken form."""

    key: str
    kind: str
    priority: int
    tag: str
    title: str
    detail: str
    line: str
    created: float
    max_wait: float = 15.0
    sectors: Json | None = None  # the battle popup's sector table (sectors.compare)

    @property
    def seconds(self) -> float:
        """How long it stays on screen."""
        return SHOW_S[self.style] if self.sectors is None else SECTORS_SHOW_S

    @property
    def style(self) -> str:
        """"radio" or "short"."""
        return "radio" if self.kind in RADIO_KINDS else "short"

    def to_json(self, serial: int) -> Json:
        """The popup as the overlay page receives it; `serial` tells the page it is a new one."""
        return {"id": serial, "kind": self.kind, "style": self.style, "tag": self.tag, "title": self.title,
                "detail": self.detail, "line": self.line, "sectors": self.sectors}


class PopupQueue:
    """Waiting popups and the one on screen."""

    def __init__(self) -> None:
        self._waiting: list[Popup] = []
        self._showing: Popup | None = None
        self._until = 0.0
        self._next_allowed = 0.0
        self._serial = 0

    def push(self, popup: Popup) -> None:
        """Queue a popup; a repeat of a queued key replaces it. When full, the lowest priority waiting one goes."""
        if popup.priority < 0:
            raise ValueError(f"priority must be non-negative, got {popup.priority}")
        if self._showing is not None and self._showing.key == popup.key:
            return
        self._waiting = [p for p in self._waiting if p.key != popup.key]
        self._waiting.append(popup)
        if len(self._waiting) > MAX_QUEUED:
            lowest = min(self._waiting, key=lambda p: (p.priority, -p.created))
            self._waiting.remove(lowest)

    def update(self, now: float) -> Json | None:
        """The popup to show at `now`, or None for none."""
        if now < 0:
            raise ValueError(f"time must be non-negative, got {now}")
        if self._showing is not None and now >= self._until:
            self._showing = None
            self._next_allowed = self._until + MIN_GAP_S
        if self._showing is None and now >= self._next_allowed:
            self._start_next(now)
        if self._showing is None:
            return None
        return self._showing.to_json(self._serial)

    def _start_next(self, now: float) -> None:
        self._waiting = [p for p in self._waiting if now - p.created <= p.max_wait]
        if not self._waiting:
            return
        best = max(self._waiting, key=lambda p: (p.priority, -p.created))
        self._waiting.remove(best)
        self._showing = best
        self._until = now + best.seconds
        self._serial += 1
