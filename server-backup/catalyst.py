#!/usr/bin/env python3
"""
Catalyst extraction: why did this heavyweight move?

A driver row is a ticker, a percentage, and an explanation. The percentage is
already on the row, so the explanation is the entire payload. The old rule —
newest headline whose ticker leads the array — returns circular titles that
restate the move ("Nvidia Stock Soars After Q2 Earnings") and misses the
article that actually explains it.

Verified against the live NVDA feed for 2026-08-27: the best description on
the whole feed sat under the least useful title, a GlobeNewswire release
called "NVIDIA Announces Upcoming Event for Financial Community" whose body
carried the record Q2 revenue, the Data Center number, and the AWS expansion.

So: score on explanatory content, read from `description`, use recency only as
a tiebreak. The article that broke the story is usually older than the
commentary reacting to it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

# Verbs that restate the price move instead of explaining it.
CIRCULAR_TITLE = re.compile(
    r"\b(soar|surg|jump|spike|rally|rallie|plunge|tumbl|sink|slid|slip|crash|pop|climb|drop)\w*\b"
    r"|\bstock (is )?(up|down)\b"
    r"|\bwhy .{0,30}\b(is|are) (up|down)\b"
    r"|\bshould you buy\b"
    r"|\bis .{0,20} still a buy\b",
    re.I,
)

# Concrete figures: the signal that a description explains rather than describes.
HAS_FIGURES = re.compile(r"\$\s?\d|\d+(\.\d+)?\s?(%|percent|billion|million|bn\b|B\b|M\b)", re.I)

EARNINGS_KEYWORD = re.compile(
    r"earnings|guidance|quarterly|results|revenue|Q[1-4]\s*(FY)?\s*20\d\d|outlook|forecast", re.I
)

# Primary sources carry the actual numbers.
PRIMARY_PUBLISHERS = re.compile(r"globenewswire|business ?wire|pr ?newswire|accesswire", re.I)

# What the company DID. This is what a reader needs to understand a move.
COMPANY_ACTION = re.compile(
    r"\breported\b|\brevenue of\b|\bin revenue\b|\bEPS\b|earnings per share|"
    r"\bguidance\b|\bguided\b|\bbeat(ing)?\b|\bannounced\b|\bpartnership\b|"
    r"\bacquisition\b|\bacquire[sd]?\b|\bmargins?\b",
    re.I,
)

# What analysts THINK. Opinion about a stock is not a catalyst for it.
# Without this, four Salesforce candidates tied on score for the 8/27 session
# and the recency tiebreak handed the slot to a brokerage-rating piece over
# three articles that explained the 22.6% move.
ANALYST_OPINION = re.compile(
    r"brokerage recommendation|average brokerage|analysts? maintain|price target|"
    r"Zacks Rank|strong buy rating|rating it a|analyst ratings?|consensus rating",
    re.I,
)

MIN_CATALYST_SCORE = 4

# Roundups and listicles tag a dozen tickers and are about none of them.
MAX_TICKERS_FOR_RELEVANCE = 3

# "Highlights: Micron, Nvidia and Alphabet" names everybody and explains nobody.
# A comma list of three names is the same shape. A single company in the title is not.
_NAME_ROUNDUP_LIST = re.compile(
    r"[A-Z][A-Za-z0-9.&'-]{1,}(?:\s+[A-Z][A-Za-z0-9.&'-]{1,})?"
    r"\s*,\s*[A-Z][A-Za-z0-9.&'-]{1,}(?:\s+[A-Z][A-Za-z0-9.&'-]{1,})?"
    r"(?:\s*,\s*(?:and\s+)?[A-Z]|\s+and\s+[A-Z])"
)


def is_name_roundup(title: str) -> bool:
    """A headline that lists several companies is not the reason one of them moved."""
    text = title or ""
    if re.search(r"\bhighlights?\b", text, re.I):
        return True
    return bool(_NAME_ROUNDUP_LIST.search(text))


@dataclass
class CatalystCandidate:
    title: str
    description: Optional[str]
    publisher: str
    article_url: str
    tickers: List[str] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)
    published_utc: str = ""


@dataclass
class Catalyst:
    text: str
    url: str
    is_earnings: bool
    score: int
    title: str


def _name_tokens(ticker: str, company_name: Optional[str]) -> List[str]:
    """Words that identify the company in prose, for relevance checking."""
    tokens = [ticker.lower()]
    for raw in re.split(r"[\s,]+", (company_name or "").lower()):
        word = re.sub(r"[^a-z0-9]", "", raw)
        if len(word) < 3:
            continue
        if word in {"inc", "corp", "corporation", "company", "co", "ltd", "plc",
                    "holdings", "group", "the", "and", "class", "com"}:
            continue
        tokens.append(word)
    return tokens


def is_about_company(c: CatalystCandidate, ticker: str, company_name: Optional[str] = None) -> bool:
    """
    Relevance gate, applied before scoring.

    Polygon tags a ticker on any article that mentions it, so a press release
    about the commercial-vehicle market lists NVDA first and would otherwise
    score 10 on figures, primary publisher, and ticker position — outscoring
    the actual earnings release. Verified on the live 8/27 feed. The company
    has to be named in the title, or the article has to be narrow enough that
    the tag means something.
    """
    if is_name_roundup(c.title or ""):
        return False

    tokens = _name_tokens(ticker, company_name)
    title = (c.title or "").lower()
    if any(re.search(rf"\b{re.escape(tok)}\b", title) for tok in tokens):
        return True

    # A newswire release not naming the company in its title is somebody
    # else's announcement that merely mentions it. Observed live on both
    # sides: a commercial-vehicle market report tagged NVDA first, and a
    # training-certification release tagged MSFT first. Both would otherwise
    # score 10+ on figures, primary publisher, and ticker position, and both
    # would have rendered as the reason a mega-cap moved.
    if PRIMARY_PUBLISHERS.search(c.publisher or ""):
        return False

    # Otherwise trust the tag only on a tightly-scoped article.
    return (
        bool(c.tickers)
        and c.tickers[0].upper() == ticker.upper()
        and len(c.tickers) <= MAX_TICKERS_FOR_RELEVANCE
    )


def score_catalyst(c: CatalystCandidate, ticker: str) -> int:
    """How well does this article EXPLAIN the move? Recency is not a factor."""
    score = 0
    desc = c.description or ""

    if HAS_FIGURES.search(desc):
        score += 4                                   # the single strongest signal
    if len(desc) >= 80:
        score += 2                                   # substantive, not a stub
    if any(EARNINGS_KEYWORD.search(k) for k in c.keywords):
        score += 3
    if c.tickers and c.tickers[0].upper() == ticker.upper():
        score += 2
    if PRIMARY_PUBLISHERS.search(c.publisher or ""):
        score += 2
    if COMPANY_ACTION.search(desc):
        score += 2

    if ANALYST_OPINION.search(desc):
        score -= 3                                   # opinion, not catalyst
    if len(c.tickers) > 6:
        score -= 4                                   # roundup / listicle
    if CIRCULAR_TITLE.search(c.title or "") and not desc:
        score -= 5                                   # nothing but the move
    if not desc:
        score -= 3                                   # title-only is a last resort

    return score


def build_catalyst_text(c: CatalystCandidate, max_len: int = 160) -> str:
    """
    Prefer the description's leading sentences; fall back to the title only
    when there is no usable description.
    """
    source = c.description if (c.description and len(c.description) >= 40) else (c.title or "")
    source = source.strip()

    # Split on sentence ends only where a new sentence actually begins. A bare
    # `[^.!?]+[.!?]+` breaks inside decimals, which truncated a real Salesforce
    # description at "...recommendation (ABR) of 1.69 for Salesforce with 66."
    sentences = [s for s in re.split(r"(?<=[.!?])\s+(?=[\"'(]?[A-Z])", source) if s.strip()]

    out = ""
    for sentence in sentences:
        candidate = f"{out} {sentence}".strip() if out else sentence.strip()
        if len(candidate) > max_len:
            break
        out = candidate

    if not out:
        out = source[:max_len].strip()
        cut = out.rfind(" ")
        if cut > 40:
            out = out[:cut]
        out = out.rstrip(".,;:") + "…"
    return out


def pick_catalyst(
    candidates: List[CatalystCandidate],
    ticker: str,
    company_name: Optional[str] = None,
    min_score: int = MIN_CATALYST_SCORE,
) -> Optional[Catalyst]:
    scored = []
    for c in candidates:
        if not is_about_company(c, ticker, company_name):
            continue
        score = score_catalyst(c, ticker)
        if score >= min_score:
            scored.append((score, c))

    if not scored:
        return None

    def _published(c: CatalystCandidate) -> float:
        try:
            return datetime.fromisoformat((c.published_utc or "").replace("Z", "+00:00")).timestamp()
        except ValueError:
            return 0.0

    scored.sort(key=lambda pair: (pair[0], _published(pair[1])), reverse=True)
    best_score, best = scored[0]
    return Catalyst(
        text=build_catalyst_text(best),
        url=best.article_url,
        is_earnings=any(EARNINGS_KEYWORD.search(k) for k in best.keywords),
        score=best_score,
        title=best.title,
    )


def candidate_from_polygon(article: Dict[str, Any]) -> CatalystCandidate:
    return CatalystCandidate(
        title=str(article.get("title") or article.get("headline") or ""),
        description=article.get("description"),
        publisher=str((article.get("publisher") or {}).get("name") or ""),
        article_url=str(article.get("article_url") or article.get("url") or ""),
        tickers=[str(t).upper() for t in (article.get("tickers") or [])],
        keywords=[str(k) for k in (article.get("keywords") or [])],
        published_utc=str(article.get("published_utc") or ""),
    )


def fetch_catalyst(
    ticker: str,
    company_name: Optional[str] = None,
    hours: int = 36,
    limit: int = 50,
) -> Optional[Catalyst]:
    """
    Fetch and pick. `limit` is deliberately large: verified on the live NVDA
    feed, the 8/27 earnings articles sat at positions 13-34 behind a wall of
    same-day listicles, so a limit of 10 would have excluded every article
    that explains the move. Scoring cannot choose what was never fetched.

    36 hours matters too — NVDA reported Wednesday after the close, so by the
    Friday send the release is over a day old and still the only explanation.
    """
    from datetime import timedelta, timezone

    from market_internals import PolygonError, _polygon_get

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        data = _polygon_get(
            "/v2/reference/news",
            params={
                "ticker": ticker,
                "published_utc.gte": since,
                "order": "desc",
                "sort": "published_utc",
                "limit": limit,
            },
        )
    except PolygonError as exc:
        if "429" in str(exc):
            raise
        return None

    candidates = [candidate_from_polygon(a) for a in (data.get("results") or [])]
    return pick_catalyst(candidates, ticker, company_name)


def choose_mover_catalyst(
    ticker: str,
    company: str,
    move_pct: float,
    *,
    premarket: bool = False,
    build_time=None,
    session=None,
    top25=None,
):
    """The event the feed agrees on, published before the move ended.

    Index drivers and notable movers both call this. The per-article score
    only chooses which article represents the winning event.
    """
    from catalyst_cluster import explain_mover

    return explain_mover(
        ticker,
        company or ticker,
        move_pct,
        premarket=premarket,
        build_time=build_time,
        session=session,
        top25=top25,
    )
