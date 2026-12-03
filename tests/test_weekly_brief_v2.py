"""Tests for weekly_brief_v2 pipeline."""

from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

SERVER_BACKUP = Path(__file__).resolve().parents[1] / "server-backup"
sys.path.insert(0, str(SERVER_BACKUP))


SAMPLE_MD = """## MAJOR DRIVER
Tech led while rates stayed in focus.

## WEEK IN REVIEW
SPY finished the week higher. $SPY and $QQQ both advanced as $XLK outperformed.

## KEY LEVEL
Watch $SPY at $610 — a break above opens room toward resistance.

## WEEK AHEAD
Catalysts lean macro-heavy; vol may stay bid into payrolls.

## BIGGEST RISK
A hot CPI print could unwind the recent risk-on tone.
"""


@pytest.fixture
def sample_context():
    return {
        "brand": {"name": "Options Plunge", "app_url": "https://optionsplunge.com/dashboard"},
        "week_label": "Week of June 23–27, 2026",
        "preheader": "Tech led while rates stayed in focus.",
        "tape": [
            {"symbol": "SPY", "price": "$610.00", "pct": 1.25},
            {"symbol": "QQQ", "price": "$540.00", "pct": 1.80},
            {"symbol": "IWM", "price": "$210.00", "pct": -0.40},
            {"symbol": "VIX", "price": "16.50", "pct": None},
        ],
        "sections": {
            "major_driver": "Tech led while rates stayed in focus.",
            "week_in_review_html": "<p>SPY finished the week higher.</p>",
            "key_level_note": "Watch SPY at 610.",
            "week_ahead_html": "<p>Catalysts lean macro-heavy.</p>",
            "biggest_risk": "A hot CPI print could unwind risk-on tone.",
        },
        "sectors": [
            {"name": "Technology", "etf": "XLK", "pct": 2.1},
            {"name": "Energy", "etf": "XLE", "pct": -1.2},
        ],
        "movers": [
            {
                "ticker": "NVDA",
                "pct": "+4.50%",
                "dir": "up",
                "why": "AI demand",
                "companyName": "NVIDIA Corporation",
            },
        ],
        "levels": {
            "spy": {
                "pivot": "608.00",
                "support": "605.00",
                "support2": "602.00",
                "resistance": "612.00",
                "resistance2": "615.00",
            }
        },
        "week_ahead_bullets": [
            {"date": "Tue", "event": "September Pending Home Sales", "why": "Housing"},
            {"date": "Thu", "event": "Initial Jobless Claims", "why": "Labor market"},
        ],
        "earnings_bullets": [
            {"date": "Tue", "event": "NFLX, IBM", "why": "After the close"},
        ],
        "data_stale": False,
        "unsubscribe_url": "https://optionsplunge.com/unsubscribe",
        "preferences_url": "https://optionsplunge.com/settings",
        "generated_at": "2026-06-29 08:00 ET",
        "date_range": {"monday": "2026-06-23", "friday": "2026-06-27", "label": "Week of June 23–27, 2026"},
        "subject": "Options Plunge — Weekly Brief — Week of June 23–27, 2026",
    }


class TestWeeklyBriefHelpers:
    def test_find_fabricated_detects_unknown_ticker(self):
        from weekly_brief_v2 import _find_fabricated

        allowed = {"SPY", "QQQ", "XLK"}
        bad = _find_fabricated("Leaders included $SPY and $FAKE", allowed)
        assert bad == ["FAKE"]

    def test_split_sections_parses_markdown(self):
        from weekly_brief_v2 import _split_sections

        secs = _split_sections(SAMPLE_MD)
        assert "major_driver" in secs
        assert "week_in_review" in secs
        assert "SPY" in secs["week_in_review"]

    def test_fmt_week_label_cross_platform(self):
        from weekly_brief_v2 import _fmt_week_label

        label = _fmt_week_label(date(2026, 6, 23), date(2026, 6, 27))
        assert label == "Week of June 23–27, 2026"

    def test_build_feed_includes_breadth_when_internals_present(self):
        from weekly_brief_v2 import _build_feed

        feed = _build_feed(
            "Week of June 23–27, 2026",
            [{"symbol": "SPY", "price": "$610", "pct": 1.0}],
            [{"name": "Technology", "etf": "XLK", "pct": 2.0}],
            [{"ticker": "NVDA", "pct": "+3%", "dir": "up", "why": ""}],
            {"spy": {"pivot": "608", "support": "605", "support2": "602", "resistance": "612", "resistance2": "615"}},
            [{"date": "Mon", "event": "PMI", "why": ""}],
            internals={
                "breadth": {"advancers": 1867, "decliners": 923, "ad_ratio": 2.02},
                "trend": {"pct_above": 1.5, "above_50dma": True},
                "sectors": [{"name": "Technology", "etf": "XLK", "pct": 1.2}],
            },
        )
        assert "A/D: 1867 advancers / 923 decliners" in feed
        assert "50DMA" in feed

    def test_major_us_events_keep_housing_sentiment_and_claims(self):
        from market_brief_generator import _select_major_us_events

        raw = [
            {"country": "US", "event": "September Pending Home Sales", "impact": "medium", "time": "2026-10-20 14:00:00"},
            {"country": "US", "event": "Initial Jobless Claims", "impact": "high", "time": "2026-10-22 12:30:00"},
            {"country": "US", "event": "Michigan Consumer Sentiment", "impact": "medium", "time": "2026-10-23 14:00:00"},
            {"country": "DE", "event": "CPI", "impact": "high", "time": "2026-10-21 06:00:00"},
            {"country": "US", "event": "API Crude Oil Stock Change", "impact": "low", "time": "2026-10-21 20:30:00"},
        ]
        names = [row["event"] for row in _select_major_us_events(raw, "2026-10-19")]
        assert names == [
            "September Pending Home Sales",
            "Initial Jobless Claims",
            "Michigan Consumer Sentiment",
        ]
        dated = _select_major_us_events(raw, "2026-10-19")
        assert dated[0]["date"] == "2026-10-20"
        assert dated[0]["why"] == "Housing"
        assert dated[1]["why"] == "Labor market"
        low_home = _select_major_us_events(
            [{"country": "US", "event": "Pending Home Sales m/m", "impact": "low", "time": "2026-10-20 10:00:00"}],
            "2026-10-19",
        )
        assert low_home[0]["event"] == "Pending Home Sales m/m"
        noise = _select_major_us_events(
            [{"country": "US", "event": "API Weekly Statistical Bulletin", "impact": "low", "time": "2026-10-20 16:30:00"}],
            "2026-10-19",
        )
        assert noise == []

    def test_trim_keeps_high_impact_when_the_week_is_crowded(self):
        from weekly_brief_v2 import _trim_week_events

        events = [
            {"date": "2026-10-19", "event": f"Print {i}", "impact": "medium"}
            for i in range(8)
        ]
        events[6] = {"date": "2026-10-23", "event": "CPI", "impact": "high"}
        kept = _trim_week_events(events, limit=6)
        assert len(kept) == 6
        assert any(row["event"] == "CPI" for row in kept)

    def test_earnings_groups_anticipated_names_by_session(self):
        from weekly_brief_v2 import _earnings_bullets_from_rows

        rows = [
            {"date": "2026-10-20", "symbol": "NFLX", "hour": "amc", "revenue_estimate": 11_000_000_000, "eps_estimate": 5},
            {"date": "2026-10-20", "symbol": "IBM", "hour": "amc", "revenue_estimate": 16_000_000_000, "eps_estimate": 2},
            {"date": "2026-10-20", "symbol": "TINY", "hour": "amc", "revenue_estimate": None, "eps_estimate": None},
            {"date": "2026-10-22", "symbol": "AAPL", "hour": "bmo", "revenue_estimate": 90_000_000_000, "eps_estimate": 1.5},
        ]
        bullets = _earnings_bullets_from_rows(rows)
        assert bullets[0] == {"date": "Tue", "event": "IBM, NFLX", "why": "After the close"}
        assert bullets[1] == {"date": "Thu", "event": "AAPL", "why": "Before the open"}

    def test_explaining_headline_drops_a_story_about_a_different_company(self):
        from movers_filter import pick_explaining_headline

        title = "Prediction: Microsoft Stock Is Going to Soar After Oct. 28"
        assert pick_explaining_headline([title], "CRWV", "CoreWeave, Inc.") is None

    def test_explaining_headline_prefers_a_fact_over_an_opinion(self):
        from movers_filter import pick_explaining_headline

        chosen = pick_explaining_headline(
            [
                "Prediction: CoreWeave is going to soar",
                "CoreWeave shares slide after a bond sale",
            ],
            "CRWV",
            "CoreWeave, Inc. Class A Ordinary Shares",
        )
        assert chosen == "CoreWeave shares slide after a bond sale"

    def test_points_claim_fails_when_the_feed_is_a_percent(self):
        from weekly_brief_v2 import check_weekly_prose

        errors = check_weekly_prose(
            "## WEEK IN REVIEW\nQQQ lost 5 points.\n",
            {
                "tape": [{"symbol": "QQQ", "price": "$752.00", "pct": -5.32}],
                "sectors": [],
                "movers": [],
                "levels": {},
                "internals": {},
                "week_ahead_bullets": [],
            },
            "  QQQ: $752.00 (-5.32% on the week)\n",
        )
        assert len(errors) == 1
        assert "points" in errors[0]
        assert "5" in errors[0]

    def test_breadth_claim_fails_when_decliners_lead(self):
        from weekly_brief_v2 import check_weekly_prose

        errors = check_weekly_prose(
            "A market where most stocks held up.",
            {
                "tape": [],
                "sectors": [],
                "movers": [],
                "levels": {},
                "internals": {"breadth": {"advancers": 753, "decliners": 1357}},
                "week_ahead_bullets": [],
            },
        )
        assert any("decliners" in err for err in errors)

    def test_preheader_stops_on_a_word(self):
        from weekly_brief_v2 import _clip_preheader

        text = "Technology was the clear engine of a sharp weekly selloff that hit growth and high-beta names hardest"
        clipped = _clip_preheader(text, limit=40)
        assert len(clipped) <= 40
        assert not clipped.endswith("engin")
        assert " " not in clipped[-1:]

    def test_company_suffixes_are_stripped(self):
        from movers_filter import company_base_name

        assert company_base_name("IREN Class A Ordinary Shares") == "IREN"
        assert company_base_name("NVIDIA Corporation") == "NVIDIA"

    def test_missing_earnings_hour_says_time_tba(self):
        from weekly_brief_v2 import _earnings_bullets_from_rows

        bullets = _earnings_bullets_from_rows(
            [{"date": "2026-10-21", "symbol": "XOM", "hour": "", "revenue_estimate": 80_000_000_000, "eps_estimate": 1.8}]
        )
        assert bullets == [{"date": "Wed", "event": "XOM", "why": "Time TBA"}]


class TestBuildWeeklyBrief:
    @patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key", "MASSIVE_API_KEY": "test-massive"})
    @patch("weekly_brief_v2._weekly_movers", return_value=[
        {"ticker": "NVDA", "pct": "+4.50%", "dir": "up", "why": "AI demand"},
    ])
    @patch("weekly_brief_v2._rewrite_in_voice", side_effect=lambda x: x)
    @patch("weekly_brief_v2._llm", return_value=SAMPLE_MD)
    @patch("weekly_brief_v2._fetch_friday_internals")
    @patch("weekly_brief_v2._weekly_pivots")
    @patch("weekly_brief_v2._weekly_sectors")
    @patch("weekly_brief_v2._weekly_index_change")
    @patch("weekly_brief_v2.fetch_stock_prices_strict")
    @patch("weekly_brief_v2._last_completed_week_range")
    def test_build_weekly_brief_context_shape(
        self,
        mock_week_range,
        mock_prices,
        mock_index_chg,
        mock_sectors,
        mock_pivots,
        mock_internals,
        mock_llm,
        mock_voice,
        _mock_movers,
    ):
        from weekly_brief_v2 import build_weekly_brief

        mock_week_range.return_value = (date(2026, 6, 23), date(2026, 6, 27))
        mock_prices.return_value = {
            "spy": {"current_price": 610.0},
            "qqq": {"current_price": 540.0},
            "iwm": {"current_price": 210.0},
            "vix": {"current_price": 16.5},
        }
        mock_index_chg.return_value = 1.25
        mock_sectors.return_value = [{"name": "Technology", "etf": "XLK", "pct": 2.1}]
        mock_pivots.return_value = {
            "pivot": "608.00",
            "support": "605.00",
            "support2": "602.00",
            "resistance": "612.00",
            "resistance2": "615.00",
        }
        mock_internals.return_value = {
            "movers": {
                "gainers": [{"symbol": "HOOG", "pct": 27.3, "last": 12}],
                "losers": [{"symbol": "HOOZ", "pct": -27.1, "last": 8}],
            },
            "breadth": {"advancers": 100, "decliners": 50},
            "sectors": [],
            "trend": {},
        }

        ctx = build_weekly_brief()

        assert ctx["week_label"].startswith("Week of June")
        assert ctx["tape"][0]["symbol"] == "SPY"
        assert ctx["sections"]["major_driver"]
        assert [m["ticker"] for m in ctx["movers"]] == ["NVDA"]
        mock_llm.assert_called_once()

    def test_friday_movers_use_type_filter_and_drop_private_fields(self):
        from weekly_brief_v2 import _friday_session_movers

        with patch("market_internals.get_session_bar_maps") as maps, patch(
            "movers_filter.session_snapshots", return_value=[{"ticker": "NVDA"}]
        ), patch("movers_filter.select_notable_movers") as select:
            maps.return_value = ({"NVDA": {"c": 1}}, {"NVDA": {"c": 1}}, "2026-06-27")
            select.return_value = [
                {
                    "ticker": "NVDA",
                    "pct": "+4.50%",
                    "dir": "up",
                    "why": "AI demand",
                    "companyName": "NVIDIA Corporation",
                    "_price": 100,
                    "_dollarVolume": 1,
                }
            ]
            rows = _friday_session_movers(date(2026, 6, 27))

        assert rows == [
            {
                "ticker": "NVDA",
                "pct": "+4.50%",
                "dir": "up",
                "why": "AI demand",
                "companyName": "NVIDIA Corporation",
            }
        ]
        select.assert_called_once()
        assert select.call_args.kwargs.get("require_news") is True

    def test_av_fallback_drops_leveraged_and_unvetted_names(self):
        from ticker_meta import TickerMeta
        from weekly_brief_v2 import _filter_av_movers

        def meta(ticker, name, typ="CS"):
            return TickerMeta(ticker, name, typ, "stocks", True, "XNAS", 1_000_000_000)

        rows = [
            {"ticker": "HOOG", "pct": "+27.00%", "dir": "up", "why": ""},
            {"ticker": "STXU", "pct": "-20.78%", "dir": "down", "why": ""},
            {"ticker": "STXL", "pct": "-20.69%", "dir": "down", "why": ""},
            {"ticker": "WDCX", "pct": "-20.15%", "dir": "down", "why": ""},
            {"ticker": "NVDA", "pct": "+4.50%", "dir": "up", "why": "AI demand"},
            {"ticker": "AAPL", "pct": "+3.20%", "dir": "up", "why": ""},
            {"ticker": "QBTX", "pct": "-16.00%", "dir": "down", "why": ""},
        ]
        with patch(
            "ticker_meta.get_ticker_meta",
            return_value={
                "HOOG": meta("HOOG", "Leverage Shares 2X Long HOOD Daily ETF", "ETF"),
                "STXU": meta("STXU", "Leverage Shares 2x Long STX Daily ETF", "ETF"),
                "STXL": meta("STXL", "Defiance Daily Target 2X Long STX ETF", "ETF"),
                "WDCX": meta("WDCX", "Tradr 2X Long WDC Daily ETF", "ETF"),
                "NVDA": meta("NVDA", "NVIDIA Corporation"),
                "AAPL": meta("AAPL", "Apple Inc."),
            },
        ):
            kept = _filter_av_movers(rows)

        assert [r["ticker"] for r in kept] == ["NVDA"]
        assert kept[0]["companyName"] == "NVIDIA Corporation"

    def test_sanitize_strips_greeting_signoff_and_rules(self):
        from weekly_brief_v2 import _sanitize_ai_field

        text = (
            "Hey guys, here is your weekly brief.\n\n"
            "Rates held the bid.\n\n"
            "---\n\n"
            "Have a great week guys!"
        )
        assert _sanitize_ai_field(text) == "Rates held the bid."

    @patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}, clear=False)
    @patch("weekly_brief_v2.fetch_stock_prices_strict", return_value={})
    def test_aborts_on_missing_prices(self, _mock_prices):
        from weekly_brief_v2 import BriefDataUnavailable, build_weekly_brief

        with pytest.raises(BriefDataUnavailable, match="Missing live price"):
            build_weekly_brief()

    @patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key", "MASSIVE_API_KEY": "x"})
    @patch("weekly_brief_v2._synthesize", return_value="")
    @patch("weekly_brief_v2._fetch_friday_internals", return_value=None)
    @patch("weekly_brief_v2._weekly_pivots", return_value={"pivot": "1", "support": "1", "support2": "1", "resistance": "1", "resistance2": "1"})
    @patch("weekly_brief_v2._weekly_sectors", return_value=[{"name": "Tech", "etf": "XLK", "pct": 1.0}])
    @patch("weekly_brief_v2._weekly_index_change", return_value=None)
    @patch("weekly_brief_v2.fetch_stock_prices_strict")
    @patch("weekly_brief_v2._last_completed_week_range")
    def test_aborts_when_no_weekly_index_returns(
        self,
        mock_week_range,
        mock_prices,
        mock_index_chg,
        mock_sectors,
        mock_pivots,
        mock_internals,
        mock_synth,
    ):
        from weekly_brief_v2 import BriefDataUnavailable, build_weekly_brief

        mock_week_range.return_value = (date(2026, 6, 23), date(2026, 6, 27))
        mock_prices.return_value = {
            "spy": {"current_price": 610.0},
            "qqq": {"current_price": 540.0},
            "iwm": {"current_price": 210.0},
            "vix": {"current_price": 16.5},
        }

        with pytest.raises(BriefDataUnavailable, match="Missing weekly index returns"):
            build_weekly_brief()

    @patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}, clear=False)
    @patch("weekly_brief_v2._vix_change_from_yahoo", return_value=None)
    @patch("weekly_brief_v2._weekly_index_change")
    @patch("weekly_brief_v2.fetch_stock_prices_strict")
    @patch("weekly_brief_v2._last_completed_week_range")
    def test_missing_vix_weekly_change_aborts(
        self,
        mock_week_range,
        mock_prices,
        mock_index_chg,
        _mock_yahoo,
    ):
        from weekly_brief_v2 import BriefDataUnavailable, build_weekly_brief

        mock_week_range.return_value = (date(2026, 10, 12), date(2026, 10, 16))
        mock_prices.return_value = {
            "spy": {"current_price": 610.0},
            "qqq": {"current_price": 540.0},
            "iwm": {"current_price": 210.0},
            "vix": {"current_price": 16.5},
        }

        def _change(symbol, _mon, _fri):
            if symbol == "VIX":
                return None
            return -1.2

        mock_index_chg.side_effect = _change
        with pytest.raises(BriefDataUnavailable, match="Missing VIX weekly change"):
            build_weekly_brief()


class TestTemplateRender:
    def test_render_weekly_brief_html_contains_narrative_sections(self, sample_context):
        from flask import Flask, render_template

        app = Flask(__name__, template_folder=str(SERVER_BACKUP / "templates"))
        with app.app_context():
            html = render_template("email/weekly_brief.html.jinja", **sample_context)
            text = render_template("email/weekly_brief.txt.jinja", **sample_context)

        assert "The Week in Markets" in html
        assert "Last Week in Review" in html
        assert "Sector Scorecard" in html
        assert "SPY" in html
        assert "NVIDIA Corporation" in html
        assert "NVIDIA Corporation" in text
        assert "Weekly Brief" in text
        assert "SECTOR SCORECARD" in text
        assert "Earnings on deck" in html
        assert "NFLX, IBM" in html
        assert "Pending Home Sales" in html
        assert "#f4efe6" in html
        assert "#0b0f17" not in html
        assert "#1e3a4c" not in html
        assert "The Week in Markets" in html
        assert "EARNINGS ON DECK" in text


class TestSendWeeklyBriefAdmin:
    @patch("send_weekly_brief.run_weekly_brief")
    def test_blocks_non_sunday_without_force(self, mock_run):
        from pytz import timezone as tz
        from send_weekly_brief import send_weekly_brief_admin

        wednesday = datetime(2026, 8, 26, 10, 0, tzinfo=tz("America/New_York"))
        with patch("send_weekly_brief.datetime") as mock_dt:
            mock_dt.now.return_value = wednesday
            result = send_weekly_brief_admin(force=False)

        assert "not Sunday" in result
        mock_run.assert_not_called()

    @patch("send_weekly_brief.run_weekly_brief", return_value="static/uploads/brief_weekly_latest.html")
    def test_force_sends_on_weekday(self, mock_run):
        from pytz import timezone as tz
        from send_weekly_brief import send_weekly_brief_admin

        wednesday = datetime(2026, 8, 26, 10, 0, tzinfo=tz("America/New_York"))
        with patch("send_weekly_brief.datetime") as mock_dt:
            mock_dt.now.return_value = wednesday
            result = send_weekly_brief_admin(force=True)

        mock_run.assert_called_once_with(skip_confirm=True)
        assert result.endswith("brief_weekly_latest.html")

    @patch("send_weekly_brief.run_weekly_brief", return_value="static/uploads/brief_weekly_latest.html")
    def test_sends_on_sunday(self, mock_run):
        from pytz import timezone as tz
        from send_weekly_brief import send_weekly_brief_admin

        sunday = datetime(2026, 8, 30, 8, 0, tzinfo=tz("America/New_York"))
        with patch("send_weekly_brief.datetime") as mock_dt:
            mock_dt.now.return_value = sunday
            result = send_weekly_brief_admin(force=False)

        mock_run.assert_called_once_with(skip_confirm=True)
        assert result.endswith("brief_weekly_latest.html")


class TestRunWeeklyBriefFailClosed:
    @patch("send_weekly_brief.render_weekly_brief", side_effect=RuntimeError("template boom"))
    @patch("send_weekly_brief.build_weekly_brief")
    def test_render_failure_does_not_fallback(self, mock_build, _mock_render):
        from send_weekly_brief import run_weekly_brief

        mock_build.return_value = {
            "date_range": {"label": "Week of June 23–27, 2026"},
            "data_stale": False,
            "subject": "Options Plunge — Weekly Brief",
        }
        with pytest.raises(RuntimeError, match="template boom"):
            run_weekly_brief(dry_run=True)


FIXTURES = Path(__file__).resolve().parent / "fixtures" / "weekly"


def _fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class TestParseNumbers:
    def test_thousands_dollars_percent_and_scale(self):
        from numeric_claims import parse_numbers

        one = parse_numbers("1,817")
        assert [(c.value, c.unit) for c in one] == [(1817, "count")]
        assert one[0].raw == "1,817"

        shares = parse_numbers("164,044")
        assert [(c.value, c.unit) for c in shares] == [(164044, "count")]

        price = parse_numbers("$1,234.50")
        assert price[0].value == pytest.approx(1234.5)
        assert price[0].unit == "price"
        assert price[0].precision == 2

        pct = parse_numbers("-2.35%")
        assert pct[0].value == pytest.approx(-2.35)
        assert pct[0].unit == "percent"

        billions = parse_numbers("$700 billion")
        assert billions[0].value == pytest.approx(7e11)
        assert billions[0].unit == "usd_amount"
        assert len(billions) == 1

    def test_sentence_final_number_and_percent_punctuation(self):
        from numeric_claims import parse_numbers

        ended = "The ratio was 0.24."
        parsed = parse_numbers(ended)
        assert parsed[0].raw == "0.24"
        assert parsed[0].value == pytest.approx(0.24)
        assert ended[parsed[0].end] == "."

        punct = parse_numbers("Up 2.5%, then flat.")
        assert punct[0].raw == "2.5%"
        assert punct[0].unit == "percent"
        assert punct[0].value == pytest.approx(2.5)

    def test_shown_precision_half_unit(self):
        from numeric_claims import agrees

        assert agrees(728, 0, 728.32)
        assert not agrees(730, 0, 728.32)
        assert agrees(1.8, 1, 1.83)
        assert not agrees(1.8, 1, 1.86)


class TestWeeklyNumericCheck:
    def test_breadth_counts_with_commas_pass(self):
        from weekly_brief_v2 import check_weekly_prose

        errors = check_weekly_prose(
            "## WEEK IN REVIEW\n"
            "Decliners hit 1,817 against 436 advancers, a ratio of 0.24 on the day.\n",
            {"internals": {"breadth": {"advancers": 436, "decliners": 1817}}, "week_ahead_bullets": []},
            _fixture("ad_breadth.txt"),
        )
        assert errors == []

    def test_share_count_absent_from_the_feed_is_one_error(self):
        from weekly_brief_v2 import check_weekly_prose

        errors = check_weekly_prose(
            "## WEEK IN REVIEW\n164,044 shares changed hands.\n",
            {"internals": {"breadth": {"advancers": 436, "decliners": 1817}}, "week_ahead_bullets": []},
            _fixture("ad_breadth.txt"),
        )
        assert len(errors) == 1
        assert '"164,044" (count) in WEEK IN REVIEW:' in errors[0]
        assert "not in feed" in errors[0]

    def test_scaled_dollar_amount_is_not_a_price(self):
        from weekly_brief_v2 import check_weekly_prose

        feed = _fixture("headline_billion.txt")
        ok = check_weekly_prose(
            "## WEEK IN REVIEW\nThe board approved a $700 billion buyback.\n",
            {"week_ahead_bullets": []},
            feed,
        )
        assert ok == []
        bad = check_weekly_prose(
            "## WEEK IN REVIEW\nThe stock closed at $700.\n",
            {"week_ahead_bullets": []},
            feed,
        )
        assert len(bad) == 1
        assert '"$700" (price)' in bad[0]
        headline_pct = check_weekly_prose(
            "## MOVER WHY\n$ACME: shares jumped 40%.\n",
            {"week_ahead_bullets": []},
            feed,
        )
        assert len(headline_pct) == 1
        assert "40%" in headline_pct[0]
        assert "(percent)" in headline_pct[0]

    def test_weekly_percent_is_checked(self):
        from weekly_brief_v2 import check_weekly_prose

        errors = check_weekly_prose(
            "## WEEK IN REVIEW\nSPY fell 2.5% on the week.\n",
            {"week_ahead_bullets": []},
            _fixture("spy_down.txt"),
        )
        assert len(errors) == 1
        assert '"2.5%" (percent)' in errors[0]

    def test_index_names_tenor_quarter_and_week_dates_pass(self):
        from weekly_brief_v2 import check_weekly_prose

        errors = check_weekly_prose(
            "## WEEK IN REVIEW\n"
            "The S&P 500, the 10-year and Q3 framed Week of November 16–20, 2026.\n",
            {"week_ahead_bullets": []},
            _fixture("week_label.txt"),
        )
        assert errors == []

    def test_rounding_follows_shown_precision(self):
        from weekly_brief_v2 import check_weekly_prose

        feed = _fixture("spy_down.txt")
        assert check_weekly_prose(
            "## KEY LEVEL\nWatch $SPY at $728.\n",
            {"week_ahead_bullets": []},
            feed,
        ) == []
        missed = check_weekly_prose(
            "## KEY LEVEL\nWatch $SPY at $730.\n",
            {"week_ahead_bullets": []},
            feed,
        )
        assert len(missed) == 1
        assert '"$730" (price)' in missed[0]

    def test_snippet_does_not_split_on_a_decimal(self):
        from weekly_brief_v2 import check_weekly_prose

        errors = check_weekly_prose(
            "## KEY LEVEL\nResistance is $747.88 — price closed the week at 738.86.\n",
            {"week_ahead_bullets": []},
            "  SPY: $747.88\n",
        )
        assert len(errors) == 1
        assert errors[0].startswith('"738.86" (count) in KEY LEVEL:')
        assert 'Resistance is $747.88' in errors[0]

    def test_prompt_forbids_computed_numbers(self):
        from weekly_brief_v2 import WEEKLY_EMAIL_SYSTEM

        assert "Copy every number from the feed as shown, or rounded." in WEEKLY_EMAIL_SYSTEM
        assert "Never compute a new number." in WEEKLY_EMAIL_SYSTEM
        assert "Write small counts in words." in WEEKLY_EMAIL_SYSTEM


class TestWeeklyRunLogAndAlert:
    def test_alert_cuts_on_a_line_boundary(self, monkeypatch):
        from weekly_brief_v2 import _alert_weekly_failure

        monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.example/weekly")
        monkeypatch.setattr("weekly_brief_v2.ALERT_CHAR_LIMIT", 220)
        lines = [
            f'"fig{i}" (count) in WEEK IN REVIEW: "Decliners hit fig{i} against the tape" not in feed'
            for i in range(8)
        ]
        with patch("requests.post") as posted:
            _alert_weekly_failure("\n".join(lines), Path("logs/weekly/2026-11-27"))
        text = posted.call_args.kwargs["json"]["text"]
        assert len(text) <= 220 or text.endswith("more")
        assert "+1 more" in text or "+2 more" in text or "+3 more" in text or "+4 more" in text or "+5 more" in text or "+6 more" in text or "+7 more" in text
        body, _, suffix = text.rpartition("\n")
        assert suffix.startswith("+") and suffix.endswith(" more")
        for line in body.splitlines():
            assert line in (["Weekly brief aborted: " + lines[0]] + lines)

    def test_retry_saves_both_drafts_and_names_the_figure(self, monkeypatch, tmp_path):
        from weekly_brief_v2 import BriefDataUnavailable, _synthesize

        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        monkeypatch.setenv("WEEKLY_LOG_DIR", str(tmp_path))
        monkeypatch.setenv("SLACK_WEBHOOK_URL", "")
        calls = []

        def fake_llm(user, max_tokens=1800, temp=0.7):
            calls.append(user)
            if len(calls) == 1:
                return "## WEEK IN REVIEW\n164,044 shares changed hands.\n"
            return "## WEEK IN REVIEW\nVolume was heavy.\n"

        monkeypatch.setattr("weekly_brief_v2._llm", fake_llm)
        monkeypatch.setattr("weekly_brief_v2._rewrite_in_voice", lambda text: text)
        feed = _fixture("ad_breadth.txt")
        _synthesize(feed, set(), {"week_ahead_bullets": []}, week_ending="2026-11-20")
        assert "164,044" in calls[1]
        assert "Replace with the feed value or remove." in calls[1]
        folder = tmp_path / "2026-11-20"
        assert (folder / "feed.txt").read_text(encoding="utf-8") == feed
        assert "164,044" in (folder / "draft_1.md").read_text(encoding="utf-8")
        assert "Volume was heavy" in (folder / "draft_2.md").read_text(encoding="utf-8")
        assert json.loads((folder / "errors.json").read_text(encoding="utf-8")) == []

    def test_second_failure_aborts_without_scrubbing(self, monkeypatch, tmp_path):
        from weekly_brief_v2 import BriefDataUnavailable, _synthesize

        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        monkeypatch.setenv("WEEKLY_LOG_DIR", str(tmp_path))
        monkeypatch.setattr("weekly_brief_v2._llm", lambda *a, **k: "## WEEK IN REVIEW\n164,044 shares changed hands.\n")
        monkeypatch.setattr("weekly_brief_v2._rewrite_in_voice", lambda text: text)
        alerts = []
        monkeypatch.setattr("weekly_brief_v2._alert_weekly_failure", lambda *a, **k: alerts.append(a[0]))
        with pytest.raises(BriefDataUnavailable, match="164,044"):
            _synthesize("WEEK: none\n", set(), {"week_ahead_bullets": []}, week_ending="2026-11-27")
        saved = json.loads((tmp_path / "2026-11-27" / "errors.json").read_text(encoding="utf-8"))
        assert len(saved) == 1
        assert "164,044" in saved[0]
        assert "164,044" in alerts[0]
        assert (tmp_path / "2026-11-27" / "draft_2.md").exists()

    def test_parser_crash_aborts_with_the_error(self, monkeypatch, tmp_path):
        from weekly_brief_v2 import BriefDataUnavailable, _synthesize

        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        monkeypatch.setenv("WEEKLY_LOG_DIR", str(tmp_path))
        monkeypatch.setattr("weekly_brief_v2._llm", lambda *a, **k: "## WEEK IN REVIEW\nPlain text.\n")
        monkeypatch.setattr("weekly_brief_v2._rewrite_in_voice", lambda text: text)

        def boom(_text):
            raise RuntimeError("boom")

        monkeypatch.setattr("numeric_claims.parse_numbers", boom)
        with pytest.raises(BriefDataUnavailable, match="numeric-check crashed: boom"):
            _synthesize("1\n", set(), {"week_ahead_bullets": []}, week_ending="2026-11-27")

    def test_prune_keeps_twelve_weeks(self, tmp_path):
        from weekly_brief_v2 import _prune_weekly_logs

        for day in range(1, 15):
            (tmp_path / f"2026-01-{day:02d}").mkdir()
        (tmp_path / "notes").mkdir()
        _prune_weekly_logs(tmp_path, keep=12)
        names = sorted(p.name for p in tmp_path.iterdir())
        assert "notes" in names
        assert "2026-01-01" not in names
        assert "2026-01-02" not in names
        assert "2026-01-14" in names
        assert len([name for name in names if name.startswith("2026")]) == 12


class TestWeeklyCheckCli:
    def test_check_only_uses_the_saved_draft(self, tmp_path, capsys):
        from send_weekly_brief import run_check_only

        folder = tmp_path / "2026-11-20"
        folder.mkdir()
        (folder / "feed.txt").write_text(_fixture("ad_breadth.txt"), encoding="utf-8")
        (folder / "draft_1.md").write_text(
            "## WEEK IN REVIEW\n164,044 shares changed hands.\n",
            encoding="utf-8",
        )
        (folder / "ctx.json").write_text("{}", encoding="utf-8")
        errors = run_check_only(folder)
        assert len(errors) == 1
        assert "164,044" in capsys.readouterr().out

    @patch("send_weekly_brief.save_preview")
    @patch("send_weekly_brief.render_weekly_brief", return_value=("<p>x</p>", "x"))
    @patch("send_weekly_brief.build_weekly_brief")
    def test_dry_run_forwards_as_of_and_stays_quiet(self, mock_build, _render, _preview, tmp_path, monkeypatch):
        from send_weekly_brief import run_weekly_brief

        mock_build.return_value = {
            "date_range": {"label": "Week of November 16–20, 2026"},
            "subject": "Week ahead",
            "data_stale": False,
        }
        monkeypatch.chdir(tmp_path)
        when = datetime(2026, 11, 22, 18, 0)
        run_weekly_brief(dry_run=True, as_of=when)
        assert mock_build.call_args.kwargs["as_of"] == when
        assert mock_build.call_args.kwargs["notify"] is False
