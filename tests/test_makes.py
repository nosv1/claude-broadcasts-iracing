"""Maker logos on the tower (12-07): CarPath to logo name, and every name has its file and is allowed by the page."""

import re
from pathlib import Path

import pytest

from broadcast.makes import MAKES, car_make

OVERLAY = Path(__file__).resolve().parent.parent / "overlay"


@pytest.mark.parametrize(
    ("path", "make"),
    [("bmwm4gt3", "bmw"), ("amvantageevogt3", "astonmartin"), ("chevyvettez06rgt3", "chevrolet"),
     ("mercedesamgevogt3", "amg"), ("mx5 mx52016", "mazda"), ("porsche992rgt3", "porsche"),
     ("acuransxevo22gt3", "acura"), ("  FerRari296gt3 ", "ferrari"),
     ("formulair04", ""), ("raygr22", ""), ("dallarap217", ""), ("", "")],
)
def test_car_make(path: str, make: str) -> None:
    assert car_make(path) == make


def test_car_make_refuses_non_text() -> None:
    with pytest.raises(TypeError):
        car_make(3)  # type: ignore[arg-type]


def test_every_make_has_a_logo_file_and_the_page_allows_it() -> None:
    page = (OVERLAY / "overlay.js").read_text(encoding="utf-8")
    block = re.search(r"const MAKES = new Set\(\[(.*?)\]\)", page, re.S)
    assert block is not None
    allowed = set(re.findall(r'"([a-z]+)"', block.group(1)))
    assert allowed == set(MAKES)
    for make in MAKES:
        svg = (OVERLAY / "assets" / "makes" / f"{make}.svg").read_text(encoding="utf-8")
        assert re.search(r'<path fill="#[0-9a-f]{6}"', svg), f"{make}: no brand colour"  # black would vanish on the tower
