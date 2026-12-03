#!/usr/bin/env python3
"""
Weekly Market Brief Sender (Hybrid)

If a source JSON is provided, uses it. Otherwise builds a Weekly Brief with:
 - Week of <Mon–Fri> date range
 - Week-ahead catalysts (Finnhub ➜ Alpha Vantage fallback)
 - Movers snapshot (Alpha Vantage TOP_GAINERS_LOSERS, budget-friendly)
Sends the email and writes a preview HTML for /brief/weekly.
"""

import os
import sys
import json
import argparse
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from pytz import timezone
NY = timezone("America/New_York")

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from emailer import render_weekly_brief, send_weekly_brief_direct, send_weekly_brief
from weekly_brief_v2 import build_weekly_brief, check_weekly_prose, BriefDataUnavailable
from weekly_content_publisher import publish_weekly_content, summarize_contract_keys

logger = logging.getLogger("weekly_brief_sender")
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

def load_weekly_context_from_json(path: Path) -> dict:
    """Load weekly context from a JSON file if present"""
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)

def get_weekly_subscribers() -> List[str]:
    """Get weekly subscriber list from database (Pro users + weekly subscribers) or environment fallback"""
    try:
        # Try to get subscribers from database first
        from app import app, db
        from models import User
        
        with app.app_context():
            # Get Pro users (active or trialing) + users with weekly subscription enabled
            subscribers = User.query.filter(
                db.or_(
                    # Pro users should get weekly brief
                    User.subscription_status.in_(['active', 'trialing']),
                    # Users who explicitly subscribed to weekly
                    User.is_subscribed_weekly == True
                ),
                User.email_verified == True
            ).all()
            
            emails = [user.email for user in subscribers if user.email]
            logger.info(f"📧 Found {len(emails)} weekly subscribers (Pro users + weekly subscribers)")
            return emails
            
    except Exception as e:
        logger.warning(f"Database query failed ({e}), falling back to environment variables")
        
        # Fallback to environment variable
        weekly_to = os.getenv("WEEKLY_TO") or os.getenv("NEWSLETTER_TO")
        if not weekly_to:
            logger.error("No WEEKLY_TO or NEWSLETTER_TO configured")
            return []
        return [e.strip() for e in weekly_to.split(',') if e.strip()]

def save_preview(html_content: str, label: str = "Weekly"):
    """Save latest weekly brief for the Flask preview route"""
    try:
        base = Path(__file__).resolve().parent
        upload = base / "static" / "uploads"
        upload.mkdir(parents=True, exist_ok=True)
        (upload / "brief_weekly_latest.html").write_text(html_content, encoding="utf-8")
        (upload / "brief_latest_date.txt").write_text(datetime.now(tz=NY).strftime("%Y-%m-%d %H:%M ET"), encoding="utf-8")
        logger.info(f"Saved {label} preview to {upload}")
    except Exception as e:
        logger.warning(f"Could not save preview: {e}")

def _parse_as_of(value: str) -> datetime:
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"--as-of must be YYYY-MM-DD, got {value!r}") from exc
    return NY.localize(datetime(parsed.year, parsed.month, parsed.day, 18, 0))


def run_check_only(folder: Path) -> List[str]:
    """Rerun the numeric check on a saved feed and draft. No model, mail, or Slack."""
    folder = Path(folder)
    feed_path = folder / "feed.txt"
    if not feed_path.is_file():
        raise FileNotFoundError(f"No feed.txt in {folder}")
    draft_path = folder / "draft_2.md"
    if not draft_path.is_file():
        draft_path = folder / "draft_1.md"
    if not draft_path.is_file():
        raise FileNotFoundError(f"No draft_1.md in {folder}")
    feed = feed_path.read_text(encoding="utf-8")
    draft = draft_path.read_text(encoding="utf-8")
    ctx_path = folder / "ctx.json"
    ctx = json.loads(ctx_path.read_text(encoding="utf-8")) if ctx_path.is_file() else {}
    errors = check_weekly_prose(draft, ctx, feed)
    if errors:
        print("\n".join(errors))
    else:
        print("numeric-check ok")
    return errors


def run_weekly_brief(
    *,
    dry_run: bool = False,
    test_email: Optional[str] = None,
    source: Optional[Path] = None,
    skip_confirm: bool = False,
    as_of: Optional[datetime] = None,
) -> str:
    """Build, render, and send (or dry-run) the v2 weekly brief.

    Raises BriefDataUnavailable / RuntimeError on hard failure instead of
    swapping in a different template or inventing content.
    """
    if source:
        src = Path(source)
        if not src.exists():
            raise FileNotFoundError(f"Source file not found: {src}")
        context = load_weekly_context_from_json(src)
        logger.info("Loaded weekly context from %s", src)
    else:
        logger.info("Building weekly brief with v2 pipeline.")
        context = build_weekly_brief(as_of=as_of, notify=not dry_run)

    dr = context.get("date_range", {})
    label = dr.get("label") or datetime.now(tz=NY).strftime("Week of %Y-%m-%d")
    subject = context.get("subject") or f"Options Plunge — Weekly Brief — {label}"
    if context.get("data_stale"):
        subject = f"[Partial data] {subject}"

    html, text = render_weekly_brief(context)

    if dry_run:
        outdir = Path("out/weekly") / datetime.now(tz=NY).strftime("%Y-%m-%d")
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "weekly.html").write_text(html, encoding="utf-8")
        (outdir / "weekly.txt").write_text(text, encoding="utf-8")
        logger.info("Dry-run files saved to %s", outdir)
        save_preview(html, label="Weekly (dry-run)")
        logger.info("ChartSignl contract keys: %s", summarize_contract_keys(context))
        return str(outdir)

    if test_email:
        recipients = [test_email]
        logger.info("Sending weekly brief to test recipient: %s", test_email)
    else:
        recipients = get_weekly_subscribers()
        if not recipients:
            raise RuntimeError("No recipients configured")
        if not skip_confirm and os.getenv("CONFIRM_SEND") != "1":
            raise RuntimeError("Set CONFIRM_SEND=1 to confirm weekly send")

    success = send_weekly_brief(html, text, subject, recipients) or send_weekly_brief_direct(
        html, text, subject, recipients
    )
    if not success:
        raise RuntimeError("Weekly brief send failed")
    logger.info("Weekly brief sent to %s recipients", len(recipients))
    save_preview(html, label="Weekly")
    publish_weekly_content(context)
    return "static/uploads/brief_weekly_latest.html"


def send_weekly_brief_admin(*, force: bool = False) -> str:
    """Admin/manual send: Sunday-only unless force=True. Uses the v2 pipeline."""
    now = datetime.now(tz=NY)
    if not force and now.weekday() != 6:
        msg = (
            f"Weekly brief blocked — today is {now.strftime('%A %Y-%m-%d %H:%M %Z')}, not Sunday."
        )
        logger.info(msg)
        return msg
    return run_weekly_brief(skip_confirm=True)


def main():
    parser = argparse.ArgumentParser(description="Send Weekly Market Brief")
    parser.add_argument("--source", help="Path to weekly JSON file (optional)", required=False)
    parser.add_argument("--dry-run", action="store_true", help="Write files but do not send")
    parser.add_argument("--test-email", help="Send to a single email for testing")
    parser.add_argument("--as-of", metavar="YYYY-MM-DD", help="Run as if today is this New York date")
    parser.add_argument(
        "--check-only",
        metavar="FOLDER",
        help="Rerun the numeric check on a saved feed.txt and draft. No model, email, or Slack.",
    )
    args = parser.parse_args()

    if args.check_only:
        try:
            errors = run_check_only(Path(args.check_only))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            logger.error("Weekly check failed: %s", exc)
            sys.exit(1)
        sys.exit(1 if errors else 0)

    try:
        as_of = _parse_as_of(args.as_of) if args.as_of else None
    except ValueError as exc:
        logger.error("%s", exc)
        sys.exit(1)

    try:
        run_weekly_brief(
            dry_run=args.dry_run,
            test_email=args.test_email,
            source=Path(args.source) if args.source else None,
            as_of=as_of,
        )
    except BriefDataUnavailable as err:
        logger.error("Weekly brief aborted: %s", err)
        sys.exit(1)
    except Exception as e:
        logger.error("Error sending weekly brief: %s", e)
        sys.exit(1)

if __name__ == "__main__":
    main()