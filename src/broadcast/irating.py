"""iRating change estimate, from the community's reverse-engineered iRacing formula (an estimate, not iRacing's code).

Each pair of drivers gets an Elo-style chance that one finishes ahead of the other; a driver's expected score is the
sum of their chances against the field, and the change scales the gap between drivers actually beaten and that
expectation. Non-starters are ignored: everyone in the field counts as a starter.
"""

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

_SCALE = 1600 / math.log(2)
MAX_FIELD = 64


def _beat_chance(mine: float, theirs: float) -> float:
    """Chance a driver rated `mine` finishes ahead of one rated `theirs`."""
    a, b = math.exp(-mine / _SCALE), math.exp(-theirs / _SCALE)
    ahead = (1 - a) * b
    return ahead / ((1 - b) * a + ahead)


def _check_field(ratings: Sequence[int], me: int) -> None:
    if not 2 <= len(ratings) <= MAX_FIELD:
        raise ValueError(f"field of {len(ratings)} drivers is outside 2..{MAX_FIELD}")
    if not 0 <= me < len(ratings):
        raise ValueError(f"driver index {me} is outside the field")
    if min(ratings) <= 0:
        raise ValueError("iRatings must be positive")


def expected_score(ratings: Sequence[int], me: int) -> float:
    """How many drivers `ratings[me]` is expected to beat."""
    _check_field(ratings, me)
    return sum(_beat_chance(ratings[me], r) for i, r in enumerate(ratings) if i != me)


def change_at(ratings: Sequence[int], me: int, position: int) -> float:
    """Estimated iRating change for `ratings[me]` finishing at `position` (1-based) in this field."""
    field = len(ratings)
    if not 1 <= position <= field:
        raise ValueError(f"position {position} is outside 1..{field}")
    fudge = (field / 2 - position) / 100
    return (field - position - expected_score(ratings, me) - fudge) * 200 / field


def break_even_position(ratings: Sequence[int], me: int) -> int:
    """The worst finishing position that still gains iRating; 0 when even a win loses (it can't, in practice)."""
    _check_field(ratings, me)
    best = 0
    for position in range(1, len(ratings) + 1):
        if change_at(ratings, me, position) > 0:
            best = position
    return best
