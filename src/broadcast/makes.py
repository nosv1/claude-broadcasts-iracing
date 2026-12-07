"""Which maker built a car, from iRacing's CarPath ("bmwm4gt3" -> "bmw"), for the logo on its tower row (his ask,
12-07). The answer names a file in overlay/assets/makes/; a car with no logo there gets "" and its row shows none."""

from __future__ import annotations

# CarPath starts -> logo file. Longer, more exact starts first; "am" alone would be too loose, so Aston Martin is
# "amvantage" (the only one iRacing has) or the full name. Mercedes has no star in Simple Icons; its AMG mark fits
# the AMG cars iRacing has.
_PREFIXES: tuple[tuple[str, str], ...] = (
    ("acura", "acura"),
    ("amvantage", "astonmartin"),
    ("astonmartin", "astonmartin"),
    ("audi", "audi"),
    ("bmw", "bmw"),
    ("cadillac", "cadillac"),
    ("chevrolet", "chevrolet"),
    ("chevy", "chevrolet"),
    ("ferrari", "ferrari"),
    ("ford", "ford"),
    ("honda", "honda"),
    ("hyundai", "hyundai"),
    ("kia", "kia"),
    ("lamborghini", "lamborghini"),
    ("mazda", "mazda"),
    ("mclaren", "mclaren"),
    ("mercedes", "amg"),
    ("mx5", "mazda"),
    ("nissan", "nissan"),
    ("porsche", "porsche"),
    ("renault", "renault"),
    ("subaru", "subaru"),
    ("toyota", "toyota"),
    ("volkswagen", "volkswagen"),
    ("vw", "volkswagen"),
)
MAKES: frozenset[str] = frozenset(make for _, make in _PREFIXES)
_MAX_PATH = 80


def car_make(car_path: str) -> str:
    """The logo name for a CarPath, or "" when it isn't a maker we have a logo for (Dallara, Ray, Formula iR)."""
    if not isinstance(car_path, str):
        raise TypeError("car_make: CarPath must be text")
    path = car_path.strip().lower()[:_MAX_PATH]
    for prefix, make in _PREFIXES:
        if path.startswith(prefix):
            return make
    return ""
