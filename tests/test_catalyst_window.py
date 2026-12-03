"""Catalyst windows for session moves and premarket gaps. No live API calls."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server-backup"))

import catalyst_cluster as cc  # noqa: E402

NY = cc.NY
FIXTURES = ROOT / "tests" / "fixtures"
NEWS_PATH = FIXTURES / "catalyst_news_dec2.json"
BARS_PATH = FIXTURES / "catalyst_bars.json"

DEC2 = datetime(2026, 12, 2, 7, 31, tzinfo=NY)
NOV27 = datetime(2026, 11, 27, 7, 30, tzinfo=NY)


def _bars():
    raw = json.loads(BARS_PATH.read_text(encoding="utf-8"))
    out = {}
    for ticker, rows in raw.items():
        out[ticker] = [
            {
                "date": datetime.fromtimestamp(row["t"] / 1000, timezone.utc).date().isoformat(),
                "close": row["c"],
            }
            for row in rows
        ]
    return out


def _close(bars, ticker, day):
    for row in bars[ticker]:
        if row["date"] == day:
            return row["close"]
    raise AssertionError(f"{ticker} has no bar on {day}")


def _news():
    return json.loads(NEWS_PATH.read_text(encoding="utf-8"))


def _articles_for(payload):
    return [cc.article_from_polygon(row) for row in payload["results"]]


def _install(payloads):
    by_ticker = {}
    for payload in payloads.values():
        by_ticker.setdefault(payload["ticker"], []).extend(_articles_for(payload))

    def load(ticker, start, end):
        rows = [
            article for article in by_ticker.get(ticker or "", [])
            if article is not None and start < article.published <= end
        ]
        return rows, {"pages": 1, "seen": len(rows), "cached": True, "params": {}}

    cc.NEWS_LOADER = load
    cc._FETCH_CACHE.clear()


def _row(ticker, pct, kind, session, company):
    return {
        "ticker": ticker,
        "pct": f"{pct:+.2f}%",
        "move_kind": kind,
        "move_session": session,
        "companyName": company,
        "window": "premarket" if kind == "premarket_gap" else "prior_session",
        "top25": False,
    }


def setup_module(_module):
    """Recorded timing only. GTLB's release was after the close; no Finnhub call."""
    def timing(ticker, _published):
        return "after the close" if str(ticker).upper() == "GTLB" else ""

    cc._calendar_timing = timing


def _dec2_rows():
    return [
        _row("GTLB", 25.60, "premarket_gap", "2026-12-02", "GitLab"),
        _row("CBRS", 17.29, "session", "2026-12-01", "Cerebras"),
        _row("BE", 18.09, "session", "2026-12-01", "Bloom Energy"),
        _row("FWRD", 18.10, "session", "2026-12-01", "Forward Air"),
        _row("FRVO", 17.70, "session", "2026-12-01", "Fervo Energy"),
        _row("NRGV", 17.27, "session", "2026-12-01", "Energy Vault"),
    ]


def _line(text, ticker):
    for row in text.splitlines():
        if row.startswith(ticker + " "):
            return row
    raise AssertionError(f"{ticker} missing from\n{text}")


def test_recorded_bars_match_the_stated_moves():
    bars = _bars()
    assert round((_close(bars, "CBRS", "2026-12-01") / _close(bars, "CBRS", "2026-11-30") - 1) * 100, 2) == 17.29
    assert round((_close(bars, "BE", "2026-12-01") / _close(bars, "BE", "2026-11-30") - 1) * 100, 2) == 18.09
    assert round((_close(bars, "FWRD", "2026-12-01") / _close(bars, "FWRD", "2026-11-30") - 1) * 100, 2) == 18.10
    assert round((_close(bars, "FRVO", "2026-12-01") / _close(bars, "FRVO", "2026-11-30") - 1) * 100, 2) == 17.70
    assert round((_close(bars, "NRGV", "2026-12-01") / _close(bars, "NRGV", "2026-11-30") - 1) * 100, 2) == 17.27
    assert round((_close(bars, "GTLB", "2026-12-01") / _close(bars, "GTLB", "2026-11-30") - 1) * 100, 2) == 2.92
    assert _close(bars, "GTLB", "2026-12-01") == 47.57
    # 7:31 ET premarket print implied by the +25.60% gap on the Dec 1 close.
    assert round((59.75 / 47.57 - 1) * 100, 2) == 25.60


def test_session_article_is_outside_the_next_days_premarket_gap():
    published = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    article = cc.Article(
        title="Cerebras and NVIDIA Collaborate to Accelerate Agentic Inference",
        description="A same-day release.",
        url="https://example.test/cbrs",
        published=published,
        published_utc="2026-12-01T10:00:00Z",
        tickers=["CBRS"],
        keywords=[],
        publisher="GlobeNewswire Inc.",
    )
    session_start, session_end = cc.news_window_for(date(2026, 12, 1), DEC2)
    gap_start, gap_end = cc.news_window_for(date(2026, 12, 2), DEC2)
    assert cc.articles_in_window([article], session_start, session_end)
    assert not cc.articles_in_window([article], gap_start, gap_end)

    def load(ticker, start, end):
        rows = cc.articles_in_window([article], start, end) if ticker == "CBRS" else []
        return rows, {"pages": 1, "seen": len(rows), "params": {}}

    cc.NEWS_LOADER = load
    cc._FETCH_CACHE.clear()
    session = cc.explain_mover(
        "CBRS", "Cerebras", 17.29, build_time=DEC2,
        move_kind="session", move_session=date(2026, 12, 1), top25=False,
    )
    gap = cc.explain_mover(
        "CBRS", "Cerebras", 1.0, build_time=DEC2,
        move_kind="premarket_gap", move_session=date(2026, 12, 2), top25=False,
    )
    assert session.confirmed
    assert session.headline == article.title
    assert session.primary
    assert any(item["title"] == article.title for item in session.qa["matched"])
    assert gap.qa["matched"] == []
    assert not gap.confirmed


def test_news_fetch_follows_next_url_until_the_window_start():
    start = datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc)
    page1 = {
        "results": [{"published_utc": "2026-12-02T12:00:00Z", "title": "later"}],
        "next_url": "https://api.example.test/page/2",
    }
    page2 = {
        "results": [{"published_utc": "2026-12-01T20:00:00Z", "title": "before-start"}],
        "next_url": "https://api.example.test/page/3",
    }
    calls = []

    def fetch_next(url):
        calls.append(url)
        return page2

    rows, pages = cc.collect_news_pages(page1, fetch_next, start)
    assert calls == ["https://api.example.test/page/2"]
    assert pages == 2
    assert [row["title"] for row in rows] == ["later", "before-start"]


def test_fetch_error_is_printed_and_not_treated_as_no_news():
    def boom(ticker, start, end):
        raise RuntimeError("timeout")

    cc.NEWS_LOADER = boom
    cc._FETCH_CACHE.clear()
    text, _rows = cc.render_check([_row("CBRS", 17.29, "session", "2026-12-01", "Cerebras")], DEC2)
    assert "CATALYST FETCH FAILED CBRS RuntimeError: timeout" in text
    assert "no confirmed catalyst" not in text


def test_dec2_replay_finds_session_news_and_the_premarket_gap():
    _install(_news())
    text, rows = cc.render_check(_dec2_rows(), DEC2)
    by = {row["ticker"]: row for row in rows}

    cbrs = _line(text, "CBRS")
    assert "session 2026-12-01" in cbrs
    assert "window 2026-11-30T21:00Z..2026-12-02T12:31Z" in cbrs
    assert "Cerebras and NVIDIA Collaborate to Accelerate Agentic Inference" in cbrs
    assert cbrs.endswith("(5, primary)") or "(5, primary)" in cbrs
    assert by["CBRS"]["move_kind"] == "session"
    titles = {item["title"] for item in by["CBRS"]["catalyst_qa"]["matched"]}
    assert "Cerebras and NVIDIA Collaborate to Accelerate Agentic Inference" in titles
    assert len(titles) == 5

    be = _line(text, "BE")
    assert "session 2026-12-01" in be
    assert "window 2026-11-30T21:00Z..2026-12-02T12:31Z" in be
    assert "Why Bloom Energy Exploded Higher Today" in be
    assert "(10, primary)" in be
    be_titles = {item["title"] for item in by["BE"]["catalyst_qa"]["matched"]}
    assert "Why Bloom Energy Exploded Higher Today" in be_titles
    assert len(be_titles) == 10

    gtlb = _line(text, "GTLB")
    assert "premarket_gap 2026-12-02" in gtlb
    assert "window 2026-12-01T21:00Z..2026-12-02T12:31Z" in gtlb
    assert "beat" in gtlb.lower()
    assert by["GTLB"]["move_kind"] == "premarket_gap"
    assert any("Q3 Earnings and Revenues Beat" in item["title"] for item in by["GTLB"]["catalyst_qa"]["matched"])

    for ticker in ("FWRD", "FRVO", "NRGV"):
        assert "window 2026-11-30T21:00Z..2026-12-02T12:31Z" in _line(text, ticker)
    assert "CATALYST MATCH SUSPECT" not in text
    assert "CATALYST FETCH FAILED" not in text
    assert "rules_version 2026-12-02.2" in text


def test_nov27_ter_keeps_its_earnings_catalyst():
    _install(_news())
    text, rows = cc.render_check(
        [_row("TER", 5.58, "premarket_gap", "2026-11-27", "Teradyne")],
        NOV27,
    )
    line = _line(text, "TER")
    assert "premarket_gap 2026-11-27" in line
    assert "window 2026-11-25T21:00Z..2026-11-27T12:30Z" in line
    assert "Earnings" in line
    assert rows[0]["catalyst_qa"]["matched"][0]["title"].startswith("Why Is Teradyne (TER) Down")
    assert "CATALYST MATCH SUSPECT" not in text
