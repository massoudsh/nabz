"""بینش مشتری — RFM/CLV، زمان ارسال، پیشنهاد مکمل، سطح وفاداری و نمای ۳۶۰ درجه.

این ماژول شکاف‌هایی را پر می‌کند که رقبای ایرانی (باشگاه مشتریان/RFM) و
بین‌المللی (send-time optimization، cross-sell، CDP timeline و tier) پوشش
می‌دهند و موتور نبض تا پیش از این نداشت — بدون تغییر منطق انتخاب اقدام.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone

from app import policy
from app.models import (
    CartStatus,
    Channel,
    Customer,
    CustomerSegment,
    CustomerTimeline,
    RfmProfile,
    TimelineEvent,
    TimelineEventKind,
)

SEGMENT_LABELS: dict[CustomerSegment, str] = {
    CustomerSegment.CHAMPION: "قهرمان",
    CustomerSegment.LOYAL: "وفادار",
    CustomerSegment.POTENTIAL: "مستعد رشد",
    CustomerSegment.NEW: "تازه‌وارد",
    CustomerSegment.AT_RISK: "در خطر ریزش",
    CustomerSegment.HIBERNATING: "خوابیده",
    CustomerSegment.NEEDS_ATTENTION: "نیازمند توجه",
}

LOYALTY_LABELS = {"bronze": "برنزی", "silver": "نقره‌ای", "gold": "طلایی"}

# نگاشت ساده‌ی دسته به دسته‌ی مکمل؛ در MVP به‌عنوان heuristic مستند شده است.
_CROSS_SELL_AFFINITY: dict[str, str] = {
    "پوشاک": "کیف و کفش",
    "کیف و کفش": "اکسسوری",
    "اکسسوری": "پوشاک",
    "آرایشی": "مراقبت پوست",
    "مراقبت پوست": "آرایشی",
    "دیجیتال": "لوازم جانبی",
    "لوازم جانبی": "دیجیتال",
    "خانه": "دکور",
    "دکور": "خانه",
}

# بازه‌ی ساعت‌های قابل‌ارسال؛ خارج از آن برای تجربه‌ی مشتری ارسال نمی‌شود.
_MIN_SEND_HOUR = 9
_MAX_SEND_HOUR = 20
_DEFAULT_SEND_HOUR = 11


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _recency_score(days: int) -> int:
    if days <= 7:
        return 5
    if days <= 14:
        return 4
    if days <= 30:
        return 3
    if days <= 60:
        return 2
    return 1


def _frequency_score(frequency: int) -> int:
    if frequency >= 8:
        return 5
    if frequency >= 5:
        return 4
    if frequency >= 3:
        return 3
    if frequency >= 2:
        return 2
    return 1


def _monetary_score(monetary: float, store_avg_cart_value: float) -> int:
    ratio = monetary / max(store_avg_cart_value, 1)
    if ratio >= 8:
        return 5
    if ratio >= 5:
        return 4
    if ratio >= 3:
        return 3
    if ratio >= 1.5:
        return 2
    return 1


def _segment(r: int, f: int, m: int) -> CustomerSegment:
    if r >= 4 and f >= 4 and m >= 4:
        return CustomerSegment.CHAMPION
    if r >= 3 and f >= 3:
        return CustomerSegment.LOYAL
    if r <= 2 and f >= 3:
        return CustomerSegment.AT_RISK
    if r <= 2 and f <= 2:
        return CustomerSegment.HIBERNATING
    if r >= 4 and f <= 2:
        return CustomerSegment.NEW if f <= 1 else CustomerSegment.POTENTIAL
    return CustomerSegment.NEEDS_ATTENTION


def _loyalty_tier(monetary: float, store_avg_cart_value: float) -> str:
    ratio = monetary / max(store_avg_cart_value, 1)
    if ratio >= 10:
        return "gold"
    if ratio >= 4:
        return "silver"
    return "bronze"


def _annual_frequency(orders: list) -> float:
    """تخمین تعداد خرید در سال از فاصله‌ی بین اولین و آخرین سفارش."""
    if len(orders) >= 2:
        span_days = max((orders[-1].ordered_at - orders[0].ordered_at).days, 1)
        return (len(orders) - 1) / span_days * 365
    return 12.0 if orders else 0.0


def rfm_profile(customer: Customer) -> RfmProfile:
    """سگمنت RFM + تخمین CLV دو ساله بر پایه‌ی میانگین سبد خرید."""
    orders = sorted(customer.orders, key=lambda order: order.ordered_at)
    frequency = len(orders)
    monetary = sum(order.amount for order in orders)
    average_order_value = monetary / frequency if frequency else 0.0

    if orders:
        recency_days = max((date.today() - orders[-1].ordered_at).days, 0)
    else:
        recency_days = 999

    r = _recency_score(recency_days) if orders else 1
    f = _frequency_score(frequency)
    m = _monetary_score(monetary, customer.store_avg_cart_value)
    # بدون سابقه‌ی خرید، مشتری «تازه‌وارد» است نه «خوابیده» (خوابیده یعنی قبلاً می‌خرید).
    segment = _segment(r, f, m) if orders else CustomerSegment.NEW
    tier = _loyalty_tier(monetary, customer.store_avg_cart_value)

    annual_frequency = _annual_frequency(orders)
    clv_estimate = round(average_order_value * max(annual_frequency, 1.0) * 2, 0) if orders else 0.0

    return RfmProfile(
        customer_id=customer.customer_id,
        recency_days=recency_days if orders else 0,
        frequency=frequency,
        monetary=monetary,
        r_score=r,
        f_score=f,
        m_score=m,
        average_order_value=round(average_order_value, 0),
        segment=segment,
        segment_label_fa=SEGMENT_LABELS[segment],
        clv_estimate=clv_estimate,
        loyalty_tier=tier,
        loyalty_label_fa=LOYALTY_LABELS[tier],
        referral_eligible=segment in (CustomerSegment.CHAMPION, CustomerSegment.LOYAL),
    )


def recommend_send_time(customer: Customer) -> datetime:
    """ساعت تعامل واقعی مشتری را (به وقت محلی خودش) پیدا و در پنجره‌ی مجاز برمی‌گرداند."""
    local_observations = [
        policy.local_time(customer, conversation.occurred_at).hour
        for conversation in customer.recent_conversations
    ]
    if customer.cart.updated_at:
        local_observations.append(policy.local_time(customer, customer.cart.updated_at).hour)

    hour = Counter(local_observations).most_common(1)[0][0] if local_observations else _DEFAULT_SEND_HOUR
    hour = max(_MIN_SEND_HOUR, min(_MAX_SEND_HOUR, hour))

    now_local = policy.local_time(customer)
    target = now_local.replace(hour=hour, minute=0, second=0, microsecond=0)
    if target <= now_local:
        target += timedelta(days=1)

    return policy.next_send_window(customer, target)


def recommend_cross_sell(customer: Customer) -> str | None:
    """دسته‌ی مکملی که مشتری هنوز نخریده و با سابقه‌اش هم‌خوان است."""
    purchased = customer.purchased_categories
    if not purchased:
        return None

    owned = {category for category, count in purchased.items() if count > 0}
    top_category = max(purchased, key=lambda category: purchased[category])

    candidate = _CROSS_SELL_AFFINITY.get(top_category)
    if candidate and candidate not in owned:
        return candidate
    # اگر مکمل مستقیم هم خریده می‌شد، یک گام جلوتر در زنجیره را امتحان می‌کنیم.
    second = _CROSS_SELL_AFFINITY.get(candidate) if candidate else None
    if second and second not in owned:
        return second
    return None


def _cart_event(customer: Customer) -> TimelineEvent | None:
    cart = customer.cart
    if cart.status == CartStatus.NONE or not cart.updated_at:
        return None
    status_label = {
        CartStatus.ABANDONED: "سبد رهاشده",
        CartStatus.ACTIVE: "سبد فعال",
        CartStatus.COMPLETED: "سبد تکمیل‌شده",
    }.get(cart.status, "سبد")
    return TimelineEvent(
        occurred_at=cart.updated_at,
        kind=TimelineEventKind.CART,
        title_fa=status_label,
        detail_fa=f"{cart.items_value:,.0f} تومان".replace(",", "٬"),
    )


def build_timeline(
    customer: Customer,
    extra_decisions: list[TimelineEvent] | None = None,
) -> CustomerTimeline:
    """نمای ۳۶۰ درجه از داده‌ی پروفایل، به‌همراه رویدادهای ذخیره‌شده در صورت وجود."""
    profile = rfm_profile(customer)
    events: list[TimelineEvent] = []

    for order in customer.orders:
        events.append(
            TimelineEvent(
                occurred_at=datetime.combine(order.ordered_at, datetime.min.time(), tzinfo=timezone.utc),
                kind=TimelineEventKind.ORDER,
                title_fa="سفارش ثبت شد",
                detail_fa=f"{order.amount:,.0f} تومان".replace(",", "٬")
                + (" · با تخفیف" if order.used_discount_code else " · بدون تخفیف"),
            )
        )

    cart_event = _cart_event(customer)
    if cart_event:
        events.append(cart_event)

    for conversation in customer.recent_conversations:
        events.append(
            TimelineEvent(
                occurred_at=conversation.occurred_at,
                kind=TimelineEventKind.CONVERSATION,
                title_fa=f"مکالمه · {conversation.intent.value}",
                detail_fa=conversation.text or "—",
                channel=conversation.channel,
            )
        )

    if extra_decisions:
        events.extend(extra_decisions)

    # SQLite تاریخ‌ها را بدون timezone برمی‌گرداند؛ پیش از مرتب‌سازی یکدست می‌کنیم.
    for event in events:
        if event.occurred_at.tzinfo is None:
            event.occurred_at = event.occurred_at.replace(tzinfo=timezone.utc)

    events.sort(key=lambda event: event.occurred_at)

    return CustomerTimeline(
        customer_id=customer.customer_id,
        name=customer.name,
        segment=profile.segment,
        segment_label_fa=profile.segment_label_fa,
        loyalty_tier=profile.loyalty_tier,
        clv_estimate=profile.clv_estimate,
        events=events,
    )


def decision_event(occurred_at: datetime, action_label: str, channel: Channel, status: str) -> TimelineEvent:
    status_label = {"pending": "در انتظار بررسی", "approved": "تایید شد", "rejected": "رد شد"}.get(status, status)
    return TimelineEvent(
        occurred_at=occurred_at,
        kind=TimelineEventKind.DECISION,
        title_fa=f"تصمیم · {action_label}",
        detail_fa=status_label,
        channel=channel,
    )


def feedback_event(occurred_at: datetime, opened: bool, purchased: bool, channel: Channel) -> TimelineEvent:
    outcome = "خرید پس از اقدام" if purchased else ("پیام باز شد" if opened else "بدون بازخورد")
    return TimelineEvent(
        occurred_at=occurred_at,
        kind=TimelineEventKind.FEEDBACK,
        title_fa="نتیجه‌ی اقدام",
        detail_fa=outcome,
        channel=channel,
    )
