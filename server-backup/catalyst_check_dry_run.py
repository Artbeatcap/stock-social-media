"""Print the catalyst check from recorded Massive fixtures. Does not post to Slack.

From the repo root in PowerShell:

    python server-backup/catalyst_check_dry_run.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server-backup"))

import catalyst_cluster as cc  # noqa: E402

NY = cc.NY
NEWS_PATH = ROOT / "tests" / "fixtures" / "catalyst_news_dec2.json"


def _load_news():
    payloads = json.loads(NEWS_PATH.read_text(encoding="utf-8"))
    by_ticker = {}
    for payload in payloads.values():
        articles = [cc.article_from_polygon(row) for row in payload["results"]]
        by_ticker.setdefault(payload["ticker"], []).extend(
            article for article in articles if article is not None
        )

    def load(ticker, start, end):
        rows = [
            article for article in by_ticker.get(ticker or "", [])
            if start < article.published <= end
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


def _print_case(title, when, rows):
    text, checked = cc.render_check(rows, when)
    print(title)
    print(text)
    print("MATCHED")
    for row in checked:
        ticker = row["ticker"]
        matched = (row.get("catalyst_qa") or {}).get("matched") or []
        if not matched:
            print(f"{ticker} (none)")
            continue
        for item in matched:
            print(f"{ticker} {item['published_utc']} {item['title']}")
    print()


def main():
    def timing(ticker, _published):
        # GTLB reported after the Dec 1 close. Kept here so the dry run does not call Finnhub.
        return "after the close" if str(ticker).upper() == "GTLB" else ""

    cc._calendar_timing = timing
    _load_news()
    _print_case(
        "as_of 2026-12-02 07:31 ET",
        datetime(2026, 12, 2, 7, 31, tzinfo=NY),
        [
            _row("GTLB", 25.60, "premarket_gap", "2026-12-02", "GitLab"),
            _row("CBRS", 17.29, "session", "2026-12-01", "Cerebras"),
            _row("BE", 18.09, "session", "2026-12-01", "Bloom Energy"),
            _row("FWRD", 18.10, "session", "2026-12-01", "Forward Air"),
            _row("FRVO", 17.70, "session", "2026-12-01", "Fervo Energy"),
            _row("NRGV", 17.27, "session", "2026-12-01", "Energy Vault"),
        ],
    )
    _print_case(
        "as_of 2026-11-27 07:30 ET",
        datetime(2026, 11, 27, 7, 30, tzinfo=NY),
        [_row("TER", 5.58, "premarket_gap", "2026-11-27", "Teradyne")],
    )


if __name__ == "__main__":
    main()
