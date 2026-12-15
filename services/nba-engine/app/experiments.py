"""گروه آزمایش/کنترل (holdout) و گزارش افزایش واقعی (incrementality).

پلتفرم‌های بین‌المللی بین «انتساب» (چه کسی بعد از کمپین خرید کرد) و
«افزایش» (چه کسی فقط به‌خاطر کمپین خرید) تفکیک می‌کنند. این ماژول گروه کنترل
را تعیین می‌کند؛ گزارش فعلی صرفاً مقایسه‌ی توصیفی بازخوردهای تاریخی است.
"""

from __future__ import annotations

import hashlib

from app.models import IncrementalityGroup, IncrementalityReport

def assign_arm(customer_id: str, holdout_rate: float) -> IncrementalityGroup:
    """تخصیص پایدار بر پایه‌ی هش شناسه — همان مشتری همیشه در یک گروه می‌ماند."""
    if holdout_rate <= 0:
        return IncrementalityGroup.TREATED
    if holdout_rate >= 1:
        return IncrementalityGroup.CONTROL

    digest = hashlib.sha256(customer_id.encode("utf-8")).hexdigest()
    bucket = int(digest[:8], 16) / 0xFFFFFFFF
    return IncrementalityGroup.CONTROL if bucket < holdout_rate else IncrementalityGroup.TREATED


def build_report() -> IncrementalityReport:
    from app import decision_store, feedback_store

    decisions = decision_store.list_decisions(limit=10000)
    arms = decision_store.arms_for_customers()
    purchased = feedback_store.purchased_customer_ids()

    treated = {customer for customer, arm in arms.items() if arm != "control"}
    control = {customer for customer, arm in arms.items() if arm == "control"}

    treated_buyers = len(treated & purchased)
    control_buyers = len(control & purchased)
    treated_rate = treated_buyers / len(treated) if treated else 0.0
    control_rate = control_buyers / len(control) if control else 0.0
    absolute = treated_rate - control_rate
    relative = (absolute / control_rate) if control_rate > 0 else None

    notes = [
        "مقایسه توصیفی بازخوردهای تاریخی است؛ خریدها به پنجره آزمایش یا ارسال واقعی متصل نیستند."
    ]
    if not treated or not control:
        notes.append("برای مقایسه، وجود هر دو گروه لازم است.")

    return IncrementalityReport(
        total_decisions=len(decisions),
        treated_count=len(treated),
        control_count=len(control),
        treated_purchase_rate=round(treated_rate, 3),
        control_purchase_rate=round(control_rate, 3),
        absolute_lift=round(absolute, 3) if treated and control else None,
        relative_lift=round(relative, 3) if treated and relative is not None else None,
        notes=notes,
    )
