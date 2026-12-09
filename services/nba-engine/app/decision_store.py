"""لاگ تصمیم‌های صادرشده — پایه‌ی پنل مدیریتی فروشگر (issue #3) و سابقه‌ی حسابرسی.

هر بار `/decide` صدا زده می‌شود، تصمیم با وضعیت ``pending`` و نسخه‌ی قوانین،
گروه آزمایش و هزینه‌ی مشوق ثبت می‌شود. فروشنده از `/admin` تایید/رد می‌کند و
هر تغییر با کاربر و کد دلیل ثبت می‌شود تا تصمیم‌ها بازتولیدپذیر بمانند.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, String
from sqlalchemy.orm import Mapped, mapped_column

from app import experiments
from app.db import Base, SessionLocal
from app.models import Decision

VALID_STATUSES = ("pending", "approved", "rejected")


class DecisionRecord(Base):
    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    customer_id: Mapped[str] = mapped_column(String, index=True)
    action: Mapped[str] = mapped_column(String)
    channel: Mapped[str] = mapped_column(String)
    message_fa: Mapped[str] = mapped_column(String)
    confidence: Mapped[float] = mapped_column(Float)
    urgency: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    rule_version: Mapped[str] = mapped_column(String, default="1")
    experiment_arm: Mapped[str] = mapped_column(String, default="treated")
    incentive_cost: Mapped[float] = mapped_column(Float, default=0.0)

    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String, nullable=True)
    reason_code: Mapped[str | None] = mapped_column(String, nullable=True)


@dataclass
class DecisionLogEntry:
    id: str
    customer_id: str
    action: str
    channel: str
    message_fa: str
    confidence: float
    urgency: str
    status: str
    created_at: datetime
    rule_version: str = "1"
    experiment_arm: str = "treated"
    incentive_cost: float = 0.0
    reviewed_at: datetime | None = None
    reviewed_by: str | None = None
    reason_code: str | None = None


def _current_holdout_rate() -> float:
    try:
        return float(os.environ.get("NBA_HOLDOUT_RATE", "0.1"))
    except ValueError:
        return 0.1


def log_decision(decision: Decision, incentive_cost: float | None = None) -> str:
    decision_id = str(uuid.uuid4())
    arm = experiments.assign_arm(decision.customer_id, _current_holdout_rate())
    decision.experiment_arm = arm.value

    cost = incentive_cost
    if cost is None:
        cost = decision.guardrail.incentive_cost if decision.guardrail else 0.0

    with SessionLocal() as session:
        session.add(
            DecisionRecord(
                id=decision_id,
                customer_id=decision.customer_id,
                action=decision.recommended_action.value,
                channel=decision.channel.value,
                message_fa=decision.message_fa,
                confidence=decision.confidence,
                urgency=decision.urgency,
                status="pending",
                created_at=datetime.now(timezone.utc),
                rule_version=decision.rule_version,
                experiment_arm=arm.value,
                incentive_cost=cost,
            )
        )
        session.commit()
    return decision_id


def list_decisions(status: str | None = None, limit: int = 200) -> list[DecisionLogEntry]:
    with SessionLocal() as session:
        query = session.query(DecisionRecord)
        if status:
            query = query.filter(DecisionRecord.status == status)
        rows = query.order_by(DecisionRecord.created_at.desc()).limit(limit).all()
        return [_to_entry(row) for row in rows]


def _to_entry(row: DecisionRecord) -> DecisionLogEntry:
    return DecisionLogEntry(
        id=row.id,
        customer_id=row.customer_id,
        action=row.action,
        channel=row.channel,
        message_fa=row.message_fa,
        confidence=row.confidence,
        urgency=row.urgency,
        status=row.status,
        created_at=row.created_at,
        rule_version=getattr(row, "rule_version", "1"),
        experiment_arm=getattr(row, "experiment_arm", "treated"),
        incentive_cost=getattr(row, "incentive_cost", 0.0),
        reviewed_at=getattr(row, "reviewed_at", None),
        reviewed_by=getattr(row, "reviewed_by", None),
        reason_code=getattr(row, "reason_code", None),
    )


def set_status(
    decision_id: str,
    status: str,
    reviewer: str | None = None,
    reason_code: str | None = None,
) -> bool:
    if status not in VALID_STATUSES:
        raise ValueError(f"وضعیت نامعتبر: {status}")
    with SessionLocal() as session:
        row = session.get(DecisionRecord, decision_id)
        if row is None:
            return False
        row.status = status
        row.reviewed_at = datetime.now(timezone.utc)
        row.reviewed_by = reviewer or None
        row.reason_code = reason_code or None
        session.commit()
        return True


def bulk_set_status(
    decision_ids: list[str],
    action: str,
    reviewer: str = "",
    reason_code: str = "",
) -> tuple[int, list[str]]:
    """تایید/رد گروهی برای صف تصمیم‌ها — مقیاس‌پذیری عملیاتی."""
    if action not in ("approve", "reject"):
        raise ValueError("عملیات نامعتبر (approve یا reject)")
    status = "approved" if action == "approve" else "rejected"
    updated = 0
    skipped: list[str] = []
    with SessionLocal() as session:
        for decision_id in decision_ids:
            row = session.get(DecisionRecord, decision_id)
            if row is None:
                skipped.append(decision_id)
                continue
            row.status = status
            row.reviewed_at = datetime.now(timezone.utc)
            row.reviewed_by = reviewer or None
            row.reason_code = reason_code or None
            updated += 1
        session.commit()
    return updated, skipped


def status_counts() -> dict[str, int]:
    with SessionLocal() as session:
        rows = session.query(DecisionRecord).all()
    counts = {status: 0 for status in VALID_STATUSES}
    for row in rows:
        counts[row.status] = counts.get(row.status, 0) + 1
    counts["total"] = len(rows)
    return counts


def month_incentive_spend(at: datetime | None = None) -> float:
    """مجموع هزینه‌ی مشوق صادرشده در ماه جاری — برای سقف بودجه."""
    moment = at or datetime.now(timezone.utc)
    start = moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    with SessionLocal() as session:
        rows = (
            session.query(DecisionRecord)
            .filter(DecisionRecord.created_at >= start)
            .all()
        )
    return sum(getattr(row, "incentive_cost", 0.0) or 0.0 for row in rows)


def arms_for_customers() -> dict[str, str]:
    """نخستین گروه آزمایشی ثبت‌شده برای هر مشتری (تصمیم‌های بعدی همان گروه)."""
    with SessionLocal() as session:
        rows = session.query(DecisionRecord).order_by(DecisionRecord.created_at).all()
    arms: dict[str, str] = {}
    for row in rows:
        arms.setdefault(row.customer_id, getattr(row, "experiment_arm", "treated"))
    return arms
