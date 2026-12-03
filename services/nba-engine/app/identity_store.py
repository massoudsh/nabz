"""ادغام هویت — یک مشتری واقعی ممکن است با شماره تلفن، هندل اینستاگرام و
ایمیل جداگانه شناخته شود. تا وقتی این‌ها یکی نشوند، سگمنت RFM و نمای ۳۶۰
درجه بین کانال‌ها تکه‌تکه می‌ماند.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, SessionLocal
from app.models import IdentityAlias, IdentityAliasType, IdentityLinkRequest, IdentityProfile


class IdentityAliasRecord(Base):
    __tablename__ = "identity_aliases"
    __table_args__ = (UniqueConstraint("alias_type", "alias_value", name="uq_alias"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[str] = mapped_column(String, index=True)
    alias_type: Mapped[str] = mapped_column(String)
    alias_value: Mapped[str] = mapped_column(String)


class IdentityMergeRecord(Base):
    __tablename__ = "identity_merges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    primary_customer_id: Mapped[str] = mapped_column(String, index=True)
    secondary_customer_id: Mapped[str] = mapped_column(String)
    merged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    moved_orders: Mapped[int] = mapped_column(Integer, default=0)
    moved_conversations: Mapped[int] = mapped_column(Integer, default=0)
    moved_decisions: Mapped[int] = mapped_column(Integer, default=0)
    moved_feedback: Mapped[int] = mapped_column(Integer, default=0)


def _normalize(alias_type: IdentityAliasType, value: str) -> str:
    cleaned = value.strip()
    if alias_type == IdentityAliasType.PHONE:
        return "".join(ch for ch in cleaned if ch.isdigit() or ch == "+")
    if alias_type == IdentityAliasType.EMAIL:
        return cleaned.lower()
    return cleaned.lstrip("@").lower()


def link_aliases(request: IdentityLinkRequest) -> IdentityProfile:
    with SessionLocal() as session:
        for alias in request.aliases:
            value = _normalize(alias.alias_type, alias.value)
            existing = (
                session.query(IdentityAliasRecord)
                .filter(
                    IdentityAliasRecord.alias_type == alias.alias_type.value,
                    IdentityAliasRecord.alias_value == value,
                )
                .one_or_none()
            )
            if existing is None:
                session.add(
                    IdentityAliasRecord(
                        customer_id=request.customer_id,
                        alias_type=alias.alias_type.value,
                        alias_value=value,
                    )
                )
            elif existing.customer_id != request.customer_id:
                # alias از قبل به مشتری دیگری تعلق دارد؛ برای ادغام صریح خطا می‌دهیم.
                raise ValueError(
                    f"این شناسه به مشتری دیگری ({existing.customer_id}) وصل است؛ ابتدا merge کنید"
                )
        session.commit()
    return profile(request.customer_id)


def resolve(alias_type: IdentityAliasType, value: str) -> str | None:
    normalized = _normalize(alias_type, value)
    with SessionLocal() as session:
        row = (
            session.query(IdentityAliasRecord)
            .filter(
                IdentityAliasRecord.alias_type == alias_type.value,
                IdentityAliasRecord.alias_value == normalized,
            )
            .one_or_none()
        )
    return row.customer_id if row else None


def profile(customer_id: str) -> IdentityProfile:
    with SessionLocal() as session:
        aliases = (
            session.query(IdentityAliasRecord)
            .filter(IdentityAliasRecord.customer_id == customer_id)
            .all()
        )
        merges = (
            session.query(IdentityMergeRecord)
            .filter(IdentityMergeRecord.primary_customer_id == customer_id)
            .all()
        )
    return IdentityProfile(
        customer_id=customer_id,
        aliases=[
            IdentityAlias(alias_type=IdentityAliasType(row.alias_type), value=row.alias_value)
            for row in aliases
        ],
        merged_from=[row.secondary_customer_id for row in merges],
    )


def merge(primary_customer_id: str, secondary_customer_id: str) -> IdentityProfile:
    """انتقال کامل تاریخچه‌ی مشتری دوم به مشتری اول و حذف پروفایل دوم."""
    if primary_customer_id == secondary_customer_id:
        raise ValueError("ادغام یک مشتری با خودش مجاز نیست")

    from app import decision_store, feedback_store
    from app.integration_store import (
        CustomerProfileRecord,
        IngestedCartRecord,
        IngestedConversationRecord,
        IngestedOrderRecord,
    )

    with SessionLocal() as session:
        primary = session.get(CustomerProfileRecord, primary_customer_id)
        secondary = session.get(CustomerProfileRecord, secondary_customer_id)
        if primary is None or secondary is None:
            raise LookupError("یکی از دو مشتری در داده‌های همگام‌شده وجود ندارد")

        moved_orders = 0
        for order in (
            session.query(IngestedOrderRecord)
            .filter(IngestedOrderRecord.customer_id == secondary_customer_id)
            .all()
        ):
            order.customer_id = primary_customer_id
            moved_orders += 1

        moved_conversations = 0
        for conversation in (
            session.query(IngestedConversationRecord)
            .filter(IngestedConversationRecord.customer_id == secondary_customer_id)
            .all()
        ):
            conversation.customer_id = primary_customer_id
            moved_conversations += 1

        secondary_cart = session.get(IngestedCartRecord, secondary_customer_id)
        if secondary_cart is not None:
            primary_cart = session.get(IngestedCartRecord, primary_customer_id)
            if primary_cart is None:
                session.delete(secondary_cart)
                session.add(
                    IngestedCartRecord(
                        customer_id=primary_customer_id,
                        status=secondary_cart.status,
                        items_value=secondary_cart.items_value,
                        abandon_stage=secondary_cart.abandon_stage,
                        updated_at=secondary_cart.updated_at,
                        distinct_categories=secondary_cart.distinct_categories,
                        provider=secondary_cart.provider,
                    )
                )
            else:
                session.delete(secondary_cart)

        for alias in (
            session.query(IdentityAliasRecord)
            .filter(IdentityAliasRecord.customer_id == secondary_customer_id)
            .all()
        ):
            alias.customer_id = primary_customer_id

        session.delete(secondary)

        moved_decisions = 0
        for decision in session.query(decision_store.DecisionRecord).filter(
            decision_store.DecisionRecord.customer_id == secondary_customer_id
        ):
            decision.customer_id = primary_customer_id
            moved_decisions += 1

        session.add(
            IdentityMergeRecord(
                primary_customer_id=primary_customer_id,
                secondary_customer_id=secondary_customer_id,
                merged_at=datetime.now(timezone.utc),
                moved_orders=moved_orders,
                moved_conversations=moved_conversations,
                moved_decisions=moved_decisions,
                moved_feedback=0,
            )
        )
        session.commit()

    moved_feedback = feedback_store.reattribute_customer(secondary_customer_id, primary_customer_id)
    if moved_feedback:
        with SessionLocal() as session:
            row = (
                session.query(IdentityMergeRecord)
                .filter(
                    IdentityMergeRecord.primary_customer_id == primary_customer_id,
                    IdentityMergeRecord.secondary_customer_id == secondary_customer_id,
                )
                .order_by(IdentityMergeRecord.id.desc())
                .first()
            )
            if row is not None:
                row.moved_feedback = moved_feedback
                session.commit()

    return profile(primary_customer_id)
