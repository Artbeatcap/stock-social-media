"""One number parser for the weekly feed and the draft.

The feed string and the model draft are tokenized by the same rules, so a
figure the writer can see is the same value the check later looks up.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional


# A claim matches a feed value of the same unit when they agree to the
# precision the claim actually shows: half a unit in the last shown digit.
# $728 (no decimal places) matches 728.32. $730 does not.
# 1.8% (one decimal place) matches 1.83%.
SHOWN_PRECISION_HALF = 0.5

# Same unit required. A percent never matches a price, a price never matches
# a usd_amount, and a count never matches either.
SAME_UNIT_REQUIRED = True

# The feed prints signed percents ("-1.95%") and the prose usually puts the
# direction in the verb ("fell 1.95%"). Match on magnitude. The tolerance
# above is the only slack; a minus sign is not extra room.
MATCH_ON_MAGNITUDE = True

# A percent that shows up only inside a mover headline is allowed when it
# also matches that mover's own percent on the feed line. A headline that
# says 40% does not license 40% when the mover line says +4.50%.
HEADLINE_PERCENTS_NEED_MOVER_PCT = True

# Non-data tokens. The digits inside these phrases are not claims.
# Nothing else is skipped.
_SKIP_PATTERNS = (
    re.compile(r"S&P\s+500", re.I),
    re.compile(r"Nasdaq\s+100", re.I),
    re.compile(r"Russell\s+2000", re.I),
    re.compile(r"Dow\s+30", re.I),
    re.compile(r"(?<![0-9])2-year\b", re.I),
    re.compile(r"(?<![0-9])10-year\b", re.I),
    re.compile(r"(?<![0-9])30-year\b", re.I),
    re.compile(r"Q[1-4](?!\d)", re.I),
    re.compile(r"50\s*DMA\b", re.I),
    re.compile(r"50-day\b", re.I),
    re.compile(r"200-day\b", re.I),
)
_YEAR_MIN = 1990
_YEAR_MAX = 2039

_SCALE = {
    "k": 1_000.0,
    "thousand": 1_000.0,
    "m": 1_000_000.0,
    "million": 1_000_000.0,
    "b": 1_000_000_000.0,
    "billion": 1_000_000_000.0,
    "t": 1_000_000_000_000.0,
    "trillion": 1_000_000_000_000.0,
}

# The decimal alternative consumes a dot only when digits follow it, so a
# sentence-ending period stays outside the token. "%" is not followed by a
# word boundary: a boundary there rejects "2.5%" before a space, comma, or
# end of text. The word "percent" does keep a boundary, so "percentage" is
# not a unit.
_SIGN = r"[+\-" + "\u2212" + r"]"
_TOKEN = re.compile(
    r"(?<![0-9.,])"
    r"(?P<sign>" + _SIGN + r")?"
    r"(?P<dollar>\$)?"
    r"(?P<body>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+)"
    r"(?:"
    r"\s*(?P<percent>%)"
    r"|\s*(?P<percent_word>percent)\b"
    r"|\s*(?P<bps>basis\s+points|bps)\b"
    r"|\s*(?P<points>points|pts)\b"
    r"|\s*(?P<scale>thousand|million|billion|trillion)\b"
    r"|(?P<suffix>[KMBT])(?![A-Za-z])"
    r")?",
    re.IGNORECASE,
)

_HEADLINE_LINE = re.compile(r"^[ \t]*headlines:.*$", re.M | re.I)
_MOVER_LINE = re.compile(
    r"^[ \t]*\$[A-Z]{1,6}:\s*(" + _SIGN + r"?\d+(?:,\d{3})*(?:\.\d+)?%)",
    re.M,
)


@dataclass(frozen=True)
class NumberClaim:
    start: int
    end: int
    raw: str
    value: float
    unit: str
    precision: int


def _precision(body: str) -> int:
    if "." not in body:
        return 0
    return len(body.split(".", 1)[1])


def _unit_and_scale(match: re.Match) -> tuple:
    scale_name = (match.group("scale") or match.group("suffix") or "").lower()
    scale = _SCALE.get(scale_name, 1.0)
    dollar = bool(match.group("dollar"))
    if match.group("percent") or match.group("percent_word"):
        return "percent", 1.0
    if match.group("bps"):
        return "bps", 1.0
    if match.group("points"):
        return "points", 1.0
    if dollar and scale != 1.0:
        return "usd_amount", scale
    if dollar:
        return "price", 1.0
    return "count", scale


def parse_numbers(text: str) -> List[NumberClaim]:
    """Every number in text, with its span, value, unit, and shown precision."""
    if not text:
        return []
    found: List[NumberClaim] = []
    for match in _TOKEN.finditer(text):
        body = match.group("body")
        unit, scale = _unit_and_scale(match)
        value = float(body.replace(",", "")) * scale
        sign = match.group("sign") or ""
        if sign in ("-", "\u2212"):
            value = -value
        found.append(
            NumberClaim(
                start=match.start(),
                end=match.end(),
                raw=text[match.start():match.end()],
                value=value,
                unit=unit,
                precision=_precision(body),
            )
        )
    return found


def agrees(claim_value: float, precision: int, feed_value: float) -> bool:
    """True when the values agree to the claim's shown precision."""
    tolerance = SHOWN_PRECISION_HALF * (10 ** (-precision))
    if MATCH_ON_MAGNITUDE:
        return abs(abs(claim_value) - abs(feed_value)) <= tolerance + 1e-9
    return abs(claim_value - feed_value) <= tolerance + 1e-9


def is_non_data(text: str, claim: NumberClaim) -> bool:
    """Index names, Treasury tenors, quarters, moving-average labels, years."""
    for pattern in _SKIP_PATTERNS:
        for match in pattern.finditer(text):
            if match.start() <= claim.start < match.end():
                return True
    if claim.unit == "count" and claim.precision == 0 and "$" not in claim.raw:
        digits = claim.raw.lstrip("+-−").replace(",", "")
        if re.fullmatch(r"\d{4}", digits):
            year = int(digits)
            if _YEAR_MIN <= year <= _YEAR_MAX:
                return True
    return False


def _mover_percent_before(feed: str, pos: int) -> Optional[float]:
    prior = list(_MOVER_LINE.finditer(feed[:pos]))
    if not prior:
        return None
    parsed = parse_numbers(prior[-1].group(1))
    for claim in parsed:
        if claim.unit == "percent":
            return claim.value
    return None


def allowed_from_feed(feed: str) -> List[NumberClaim]:
    """Numbers the writer is allowed to copy, taken from the feed text."""
    if not HEADLINE_PERCENTS_NEED_MOVER_PCT:
        return parse_numbers(feed)
    headlines = [(m.start(), m.end()) for m in _HEADLINE_LINE.finditer(feed or "")]
    kept: List[NumberClaim] = []
    for claim in parse_numbers(feed):
        in_headline = any(start <= claim.start < end for start, end in headlines)
        if in_headline and claim.unit == "percent":
            mover_pct = _mover_percent_before(feed, claim.start)
            if mover_pct is None or not agrees(claim.value, claim.precision, mover_pct):
                continue
        kept.append(claim)
    return kept


def matches_allowed(claim: NumberClaim, allowed: List[NumberClaim]) -> bool:
    if not SAME_UNIT_REQUIRED:
        return any(agrees(claim.value, claim.precision, item.value) for item in allowed)
    return any(
        item.unit == claim.unit and agrees(claim.value, claim.precision, item.value)
        for item in allowed
    )
