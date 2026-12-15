"""ساعت مشترک — یک منبع زمان برای موتور، سیاست تماس و بینش مشتری."""

from __future__ import annotations

from datetime import date, datetime, timezone


def now() -> datetime:
    """زمان جاری UTC با timezone — یکدست برای همه‌ی ماژول‌ها."""
    return datetime.now(timezone.utc)


def today() -> date:
    return date.today()
