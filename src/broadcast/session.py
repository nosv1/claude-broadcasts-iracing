"""The session info iRacing publishes as YAML: track, drivers, classes, and the sessions in the event.

Live reads get the sections already parsed by pyirsdk; recordings hold iRacing's raw YAML, which can be cp1252 with
unquoted names (a name like `Bob: The Builder` breaks a YAML parser), so `parse_session_yaml` repairs that first.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

import yaml

from broadcast.makes import car_make
from broadcast.telemetry import BadDataError

MAX_SESSION_INFO_BYTES = 4 * 1024 * 1024
DEFAULT_LAP_SECONDS = 90.0
THIRDS = (0.0, 1 / 3, 2 / 3)  # sector starts when iRacing lists none
MAX_SECTORS = 8
MIN_SECTOR = 0.03  # a fraction of the lap; must be longer than a car moves between two frames

# Free-text fields iRacing writes unquoted; quoting them keeps a stray colon or `#` from breaking the parse.
_FREE_TEXT = re.compile(r"^(?P<key>\s*(?:DriverSetupName|UserName|TeamName|AbbrevName|Initials): )(?P<value>.+)$", re.M)


@dataclass(frozen=True, slots=True)
class Driver:
    """One car's driver. `short` is the tower name ("N. Osbaldeston"); `surname` is for popups: the tower name without the initial."""

    idx: int
    short: str
    surname: str
    class_id: int
    class_name: str
    class_color: str
    irating: int
    est_lap: float
    person: str = ""  # the human at the wheel ("N. Osbaldeston"); differs from `short` in team races
    make: str = ""  # the maker's logo file ("bmw"), "" when there's no logo for it (makes.py)


@dataclass(frozen=True, slots=True)
class SessionInfo:
    """What the overlay needs from the session YAML. `laps` is None for a timed session."""

    track: str
    player_idx: int
    drivers: Mapping[int, Driver]
    types: Mapping[int, str]
    laps: Mapping[int, int | None]
    grid: Mapping[int, int]  # CarIdx -> starting position in class (from qualifying); empty when there was none
    wet_tires: frozenset[int]  # tire compound indexes that are wets (from the player's car)
    team_race: bool
    sectors: tuple[float, ...] = THIRDS  # where each sector starts, as a fraction of the lap; the first is 0
    track_id: int = 0  # iRacing's number for the track and layout; 0 when unknown

    def is_race(self, session_num: int) -> bool:
        """True when this session number is a race."""
        return self.types.get(session_num, "") == "Race"

    @property
    def multiclass(self) -> bool:
        """True when the field has more than one car class."""
        return len({d.class_id for d in self.drivers.values()}) > 1


def _quote(match: re.Match[str]) -> str:
    value = match.group("value").strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return match.group(0)
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'{match.group("key")}"{escaped}"'


def parse_session_yaml(raw: bytes) -> dict[str, object]:
    """Parse iRacing's raw session YAML. Raises BadDataError when it is too big or isn't a YAML mapping."""
    if len(raw) > MAX_SESSION_INFO_BYTES:
        raise BadDataError(f"session info is {len(raw)} bytes, over the {MAX_SESSION_INFO_BYTES} cap")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    try:
        data = yaml.safe_load(_FREE_TEXT.sub(_quote, text.rstrip("\x00")))
    except yaml.YAMLError as err:
        raise BadDataError(f"session info is not valid YAML: {err}") from err
    if not isinstance(data, dict):
        raise BadDataError("session info is not a YAML mapping")
    return {str(k): v for k, v in data.items()}


def _section(data: Mapping[str, object], name: str) -> Mapping[str, object]:
    section = data.get(name)
    if not isinstance(section, Mapping):
        raise BadDataError(f"session info has no {name} section")
    return section


def _int_field(entry: Mapping[str, object], name: str, default: int) -> int:
    value = entry.get(name, default)
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _names(user_name: str) -> tuple[str, str]:
    """("N. Osbaldeston", "Osbaldeston"): the tower name, and the same name without the initial for popups ("Ryan I",
    not "I"). Digits iRacing adds to tell twins apart ("Smith55") are dropped."""
    parts = [p.rstrip("0123456789") for p in user_name.split()]
    parts = [p for p in parts if p]
    if not parts:
        return "Driver", "Driver"
    if len(parts) == 1:
        return parts[0], parts[0]
    rest = " ".join(parts[1:])
    return f"{parts[0][0]}. {rest}", rest


def _color(raw: object) -> str:
    """CarClassColor: YAML reads 0xffda59 as an integer; a quoted one stays text."""
    if isinstance(raw, int) and not isinstance(raw, bool) and 0 <= raw <= 0xFFFFFF:
        return f"#{raw:06x}"
    text = str(raw)
    if re.fullmatch(r"0x[0-9a-fA-F]{1,6}", text):
        return "#" + text[2:].rjust(6, "0").lower()
    return "#ffffff"


def _driver(entry: Mapping[str, object], *, team_race: bool) -> Driver | None:
    """One entry; in team races the name is the team's (drivers change every stint)."""
    if _int_field(entry, "CarIsPaceCar", 0) == 1 or _int_field(entry, "IsSpectator", 0) == 1:
        return None
    idx = _int_field(entry, "CarIdx", -1)
    if not 0 <= idx < 64:
        return None
    team = str(entry.get("TeamName") or "").strip()
    person, person_surname = _names(str(entry.get("UserName", "")))
    short, surname = (team, team) if team_race and team else (person, person_surname)
    est = entry.get("CarClassEstLapTime")
    return Driver(
        idx=idx,
        short=short,
        surname=surname,
        class_id=_int_field(entry, "CarClassID", 0),
        class_name=str(entry.get("CarClassShortName") or entry.get("CarScreenNameShort") or ""),
        class_color=_color(entry.get("CarClassColor", "")),
        irating=max(_int_field(entry, "IRating", 0), 1),
        est_lap=float(est) if isinstance(est, int | float) and est > 0 else DEFAULT_LAP_SECONDS,
        person=person,
        make=car_make(str(entry.get("CarPath") or "")),
    )


def _sessions(data: Mapping[str, object]) -> tuple[dict[int, str], dict[int, int | None]]:
    sessions = _section(data, "SessionInfo").get("Sessions")
    if not isinstance(sessions, list):
        raise BadDataError("session info has no Sessions list")
    types: dict[int, str] = {}
    laps: dict[int, int | None] = {}
    for entry in sessions[:16]:
        if not isinstance(entry, Mapping):
            continue
        num = _int_field(entry, "SessionNum", -1)
        types[num] = str(entry.get("SessionType", ""))
        count = entry.get("SessionLaps")
        laps[num] = count if isinstance(count, int) and count > 0 else None
    return types, laps


def _grid(data: Mapping[str, object]) -> dict[int, int]:
    """Starting positions in class from QualifyResultsInfo (0-based there); empty when the event had no qualifying."""
    section = data.get("QualifyResultsInfo")
    results = section.get("Results") if isinstance(section, Mapping) else None
    if not isinstance(results, list):
        return {}
    grid: dict[int, int] = {}
    for entry in results[:64]:
        if isinstance(entry, Mapping):
            idx = _int_field(entry, "CarIdx", -1)
            pos = _int_field(entry, "ClassPosition", _int_field(entry, "Position", -1))
            if 0 <= idx < 64 and pos >= 0:
                grid[idx] = pos + 1
    return grid


def _wet_tires(driver_info: Mapping[str, object]) -> frozenset[int]:
    tires = driver_info.get("DriverTires")
    if not isinstance(tires, list):
        return frozenset()
    return frozenset(
        _int_field(t, "TireIndex", -1)
        for t in tires[:16]
        if isinstance(t, Mapping) and "wet" in str(t.get("TireCompoundType", "")).lower()
    )


def _sectors(data: Mapping[str, object]) -> tuple[float, ...]:
    """Sector starts from SplitTimeInfo; thirds when they're missing, too many, or not evenly usable."""
    section = data.get("SplitTimeInfo")
    entries = section.get("Sectors") if isinstance(section, Mapping) else None
    if not isinstance(entries, list) or not 2 <= len(entries) <= MAX_SECTORS:
        return THIRDS
    raw = [e.get("SectorStartPct") if isinstance(e, Mapping) else None for e in entries]
    starts = [float(v) for v in raw if isinstance(v, int | float) and not isinstance(v, bool)]
    if len(starts) != len(entries) or starts[0] != 0.0:
        return THIRDS
    ends = [*starts[1:], 1.0]
    if any(end - start < MIN_SECTOR for start, end in zip(starts, ends, strict=True)):
        return THIRDS
    return tuple(starts)


def session_from_dict(data: Mapping[str, object]) -> SessionInfo:
    """Build SessionInfo from parsed YAML (or pyirsdk's sections). Raises BadDataError when a section is missing."""
    driver_info = _section(data, "DriverInfo")
    entries = driver_info.get("Drivers")
    if not isinstance(entries, list):
        raise BadDataError("session info has no Drivers list")
    weekend = _section(data, "WeekendInfo")
    team_race = _int_field(weekend, "TeamRacing", 0) == 1
    found = (_driver(e, team_race=team_race) for e in entries[:64] if isinstance(e, Mapping))
    drivers = {d.idx: d for d in found if d is not None}
    types, laps = _sessions(data)
    return SessionInfo(
        track=str(weekend.get("TrackDisplayName", "")),
        player_idx=_int_field(driver_info, "DriverCarIdx", -1),
        drivers=drivers,
        types=types,
        laps=laps,
        grid=_grid(data),
        wet_tires=_wet_tires(driver_info),
        team_race=team_race,
        sectors=_sectors(data),
        track_id=_int_field(weekend, "TrackID", 0),
    )
