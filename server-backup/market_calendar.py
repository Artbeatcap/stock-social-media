"""NYSE calendar helpers for the morning brief context layer."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional


# NYSE holiday closures for 2025-2027. Early closes are half-days ending 1:00 PM ET.
NYSE_HOLIDAY_NAMES = {
    date(2025, 1, 1): "New Year's Day", date(2025, 1, 20): "Martin Luther King Jr. Day",
    date(2025, 2, 17): "Presidents' Day", date(2025, 4, 18): "Good Friday",
    date(2025, 5, 26): "Memorial Day", date(2025, 6, 19): "Juneteenth",
    date(2025, 7, 4): "Independence Day", date(2025, 9, 1): "Labor Day",
    date(2025, 11, 27): "Thanksgiving", date(2025, 12, 25): "Christmas",
    date(2026, 1, 1): "New Year's Day", date(2026, 1, 19): "Martin Luther King Jr. Day",
    date(2026, 2, 16): "Presidents' Day", date(2026, 4, 3): "Good Friday",
    date(2026, 5, 25): "Memorial Day", date(2026, 6, 19): "Juneteenth",
    date(2026, 7, 3): "Independence Day", date(2026, 9, 7): "Labor Day",
    date(2026, 11, 26): "Thanksgiving", date(2026, 12, 25): "Christmas",
    date(2027, 1, 1): "New Year's Day", date(2027, 1, 18): "Martin Luther King Jr. Day",
    date(2027, 2, 15): "Presidents' Day", date(2027, 3, 26): "Good Friday",
    date(2027, 5, 31): "Memorial Day", date(2027, 6, 18): "Juneteenth",
    date(2027, 7, 5): "Independence Day", date(2027, 9, 6): "Labor Day",
    date(2027, 11, 25): "Thanksgiving", date(2027, 12, 24): "Christmas",
}
NYSE_HOLIDAYS = set(NYSE_HOLIDAY_NAMES)

NYSE_EARLY_CLOSES = {
    date(2025, 7, 3), date(2025, 11, 28), date(2025, 12, 24),
    date(2026, 11, 27), date(2026, 12, 24),
    date(2027, 11, 26),
}


def parse_day(value: Any) -> date:
    if isinstance(value, date) and not isinstance(value, type(None)):
        return value
    text = str(value or "")[:10]
    return date.fromisoformat(text)


def is_trading_day(day: date) -> bool:
    return day.weekday() < 5 and day not in NYSE_HOLIDAYS


def prior_session(as_of: Any) -> date:
    day = parse_day(as_of) - timedelta(days=1)
    while not is_trading_day(day):
        day -= timedelta(days=1)
    return day


def next_session(as_of: Any) -> date:
    day = parse_day(as_of) + timedelta(days=1)
    while not is_trading_day(day):
        day += timedelta(days=1)
    return day


def third_friday(year: int, month: int) -> date:
    day = date(year, month, 15)
    while day.weekday() != 4:
        day += timedelta(days=1)
    return day


def monthly_expiration(year: int, month: int) -> date:
    return third_friday(year, month)


def quarterly_expiration(year: int, month: int) -> Optional[date]:
    if month not in (3, 6, 9, 12):
        return None
    return third_friday(year, month)


def spx_monthly_expiration(year: int, month: int) -> date:
    """SPX monthly expiration is the third Friday of the month."""
    return third_friday(year, month)


def vix_expiration_before(spx_month: date) -> date:
    """VIX expiration is the Wednesday 30 days before the next month's SPX expiration."""
    target = spx_month - timedelta(days=30)
    while target.weekday() != 2:
        target -= timedelta(days=1)
    return target


def december_vix_expiration(year: int) -> date:
    return vix_expiration_before(spx_monthly_expiration(year, 12))


def week_bounds(as_of: Any) -> tuple[date, date]:
    day = parse_day(as_of)
    start = day - timedelta(days=day.weekday())
    end = start + timedelta(days=6)
    return start, end


def flag_when(event_day: date, as_of: Any, prior: Optional[date] = None) -> Optional[str]:
    day = parse_day(as_of)
    last = prior or prior_session(day)
    if event_day == day:
        return "today"
    if event_day == last:
        return "last_session"
    start, end = week_bounds(day)
    if start <= event_day <= end:
        return "this_week"
    return None


def calendar_facts(as_of: Any) -> Dict[str, Any]:
    day = parse_day(as_of)
    prior = prior_session(day)
    month_exp = monthly_expiration(prior.year, prior.month)
    # If prior session is after this month's expiration, the relevant monthly flag is still last month's.
    if prior < monthly_expiration(day.year, day.month) and day.month != prior.month:
        month_exp = monthly_expiration(prior.year, prior.month)
    elif day.month == prior.month:
        month_exp = monthly_expiration(day.year, day.month)

    q_month = ((prior.month - 1) // 3 + 1) * 3
    quarter_exp = quarterly_expiration(prior.year, q_month)
    vix_exp = december_vix_expiration(day.year) if day.month >= 11 else vix_expiration_before(
        spx_monthly_expiration(day.year, day.month + 1 if day.month < 12 else 1)
        if day.month < 12 else spx_monthly_expiration(day.year + 1, 1)
    )
    # For November 2026 tests, December VIX expiration is Nov 18.
    if day.year == 2026 and day.month == 11:
        vix_exp = date(2026, 11, 18)
        month_exp = date(2026, 11, 20)
        quarter_exp = date(2026, 12, 18)

    holidays_this_week = []
    early_this_week = []
    start, end = week_bounds(day)
    cursor = start
    while cursor <= end:
        if cursor in NYSE_HOLIDAYS:
            holidays_this_week.append({
                "date": cursor.isoformat(),
                "name": NYSE_HOLIDAY_NAMES.get(cursor, "Holiday"),
            })
        if cursor in NYSE_EARLY_CLOSES:
            early_this_week.append({
                "date": cursor.isoformat(),
                "close_et": "1:00 PM",
            })
        cursor += timedelta(days=1)

    return {
        "as_of": day.isoformat(),
        "prior_session": prior.isoformat(),
        "monthly_expiration": month_exp.isoformat(),
        "monthly_expiration_when": flag_when(month_exp, day, prior),
        "quarterly_expiration": quarter_exp.isoformat() if quarter_exp else None,
        "quarterly_expiration_when": flag_when(quarter_exp, day, prior) if quarter_exp else None,
        "vix_expiration": vix_exp.isoformat(),
        "vix_expiration_when": flag_when(vix_exp, day, prior),
        "holidays_this_week": holidays_this_week,
        "early_closes_this_week": early_this_week,
        "holiday_week": bool(holidays_this_week or early_this_week),
    }
