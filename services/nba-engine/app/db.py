"""لایه‌ی اتصال دیتابیس — docs/ARCHITECTURE.md بخش ۶ (فاز ۱: اتصال به Postgres).

آدرس اتصال از متغیر محیطی ``DATABASE_URL`` خوانده می‌شود (مثلاً
``postgresql+psycopg2://user:pass@host:5432/nabz``). اگر تنظیم نشده باشد،
برای توسعه‌ی محلی و تست به یک فایل SQLite کنار سرویس سقوط می‌کند — بدون نیاز
به سرور دیتابیس واقعی برای اجرای تست‌ها. در استقرار واقعی (سرور SSH طبق
قانون بیلد پروژه)، ``DATABASE_URL`` باید به یک نمونه‌ی Postgres اشاره کند.
"""

from __future__ import annotations

import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./nba_dev.db")

_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


# ستون‌هایی که در نسخه‌های بعدی به جدول decisions اضافه شدند؛ create_all آن‌ها را
# به جدول موجود اضافه نمی‌کند، پس برای دیتابیس‌های قدیمی به‌صورت سبک ALTER می‌کنیم.
_DECISION_COLUMNS: dict[str, str] = {
    "rule_version": "VARCHAR DEFAULT '1'",
    "experiment_arm": "VARCHAR DEFAULT 'treated'",
    "incentive_cost": "FLOAT DEFAULT 0",
    "reviewed_at": "TIMESTAMP",
    "reviewed_by": "VARCHAR",
    "reason_code": "VARCHAR",
}


def _ensure_decision_columns() -> None:
    inspector = inspect(engine)
    if "decisions" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("decisions")}
    missing = {name: ddl for name, ddl in _DECISION_COLUMNS.items() if name not in existing}
    if not missing:
        return
    with engine.begin() as connection:
        for name, ddl in missing.items():
            connection.execute(text(f"ALTER TABLE decisions ADD COLUMN {name} {ddl}"))


def init_db() -> None:
    """ساخت جدول‌ها در صورت نبود — روی FastAPI startup صدا زده می‌شود."""
    from app import (  # noqa: F401
        decision_store,
        feedback_store,
        identity_store,
        integration_store,
    )

    Base.metadata.create_all(bind=engine)
    _ensure_decision_columns()
