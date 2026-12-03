"""گروه آزمایش/کنترل (holdout) و گزارش افزایش واقعی (incrementality).

پلتفرم‌های بین‌المللی بین «انتساب» (چه کسی بعد از کمپین خرید کرد) و
«افزایش» (چه کسی فقط به‌خاطر کمپین خرید) تفکیک می‌کنند. این ماژول گروه کنترل
را در لحظه‌ی تصمیم تعیین می‌کند تا همان عدد با شاهد قابل‌اتکا گزارش شود.
"""

from __future__ import annotations

import hashlib
import math

from app.models import IncrementalityGroup, IncrementalityReport

_Z_95 = 1.96
_MIN_SAMPLE = 20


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

    if treated and control:
        # بازه‌ی اطمینان تقریبی ۹۵٪ برای تفاضل دو نسبت
        standard_error = math.sqrt(
            (treated_rate * (1 - treated_rate) / max(len(treated), 1))
            + (control_rate * (1 - control_rate) / max(len(control), 1))
        )
        ci_low = absolute - _Z_95 * standard_error
        ci_high = absolute + _Z_95 * standard_error
        significant = (ci_low > 0 or ci_high < 0) and min(len(treated), len(control)) >= _MIN_SAMPLE
    else:
        ci_low = ci_high = 0.0
        significant = False

    notes: list[str] = []
    if not control:
        notes.append("هنوز مشتری در گروه کنترل قرار نگرفته است؛ عدد فعلی فقط انتساب است، نه افزایش واقعی.")
    elif min(len(treated), len(control)) < _MIN_SAMPLE:
        notes.append(f"نمونه‌ی هر گروه کمتر از {_MIN_SAMPLE} مشتری است؛ نتیجه هنوز معنادار نیست.")
    else:
        notes.append(f"بازه‌ی ۹۵٪ تفاضل نرخ خرید: {ci_low:+.2f} تا {ci_high:+.2f}")

    return IncrementalityReport(
        total_decisions=len(decisions),
        treated_count=len(treated),
        control_count=len(control),
        treated_purchase_rate=round(treated_rate, 3),
        control_purchase_rate=round(control_rate, 3),
        absolute_lift=round(absolute, 3),
        relative_lift=round(relative, 3) if relative is not None else None,
        confidence_interval_low=round(ci_low, 3),
        confidence_interval_high=round(ci_high, 3),
        significant=significant,
        notes=notes,
    )
