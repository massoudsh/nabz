"""سیاست تماس و انتخاب کانال — پیش از صدور هر تصمیم اجرا می‌شود.

رقبای بین‌المللی (Braze/Adobe) سقف فرکانس را به‌تفکیک کانال و «ساعت سکوت» را
به وقت محلی مشتری اعمال می‌کنند، و کانال را به‌جای یک تنظیم ثابت، انتخاب
می‌کنند. این ماژول همان دو کار را برای نبض انجام می‌دهد.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app import clock, feedback_store
from app.models import (
    Channel,
    ChannelRanking,
    ChannelRecommendation,
    Customer,
    PolicyOutcome,
)

DEFAULT_TIMEZONE = "Asia/Tehran"

# وزن‌های امتیازدهی کانال؛ تنظیم‌شده تا ترجیح ثبت‌شده‌ی مشتری معیار پایه بماند.
_PREFERRED_BASE = 1.0
_OTHER_BASE = 0.55
_FATIGUE_PENALTY = 0.5
_HISTORY_MIN_SAMPLES = 5
_HISTORY_WEIGHT = 1.0

CHANNEL_LABELS: dict[Channel, str] = {
    Channel.INSTAGRAM_DM: "دایرکت اینستاگرام",
    Channel.WHATSAPP: "واتساپ",
    Channel.SMS: "پیامک",
}


def channel_label(channel: Channel) -> str:
    return CHANNEL_LABELS[channel]


def resolve_timezone(customer: Customer) -> ZoneInfo:
    try:
        return ZoneInfo(customer.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


def local_time(customer: Customer, at: datetime | None = None) -> datetime:
    """زمان لحظه به وقت محلی مشتری؛ ورودی UTC یا naive را می‌پذیرد."""
    moment = at or clock.now()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(resolve_timezone(customer))


def _is_quiet_hour(hour: int, start: int, end: int) -> bool:
    if start == end:
        return False
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def in_quiet_hours(customer: Customer, at: datetime | None = None) -> bool:
    hour = local_time(customer, at).hour
    return _is_quiet_hour(hour, customer.quiet_hours_start, customer.quiet_hours_end)


def next_send_window(customer: Customer, at: datetime | None = None) -> datetime:
    """نخستین لحظه‌ی مجاز برای ارسال، به UTC (پایان ساعت سکوت در صورت نیاز)."""
    moment = at or clock.now()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)

    local = moment.astimezone(resolve_timezone(customer))
    if not _is_quiet_hour(local.hour, customer.quiet_hours_start, customer.quiet_hours_end):
        return moment

    end_hour = customer.quiet_hours_end
    candidate = local.replace(hour=end_hour, minute=0, second=0, microsecond=0)
    if candidate <= local:
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc)


def channel_consent(customer: Customer, channel: Channel) -> bool:
    """کانال غایب در نقشه‌ی رضایت یعنی مجاز (سازگاری با داده‌ی موجود)."""
    return customer.channel_consent.get(channel.value, True)


def _channel_cap_remaining(customer: Customer, channel: Channel) -> int | None:
    cap = customer.max_messages_per_channel_per_week.get(channel.value)
    if cap is None:
        return None
    sent = customer.messages_sent_by_channel_last_7_days.get(channel.value, 0)
    return max(cap - sent, 0)


def evaluate_contact(customer: Customer, channel: Channel, at: datetime | None = None) -> PolicyOutcome:
    """آیا در این لحظه می‌توان از این کانال پیام داد؟"""
    checks: list[str] = []
    moment = at or clock.now()

    if customer.opted_out:
        return PolicyOutcome(allowed=False, blocked_by="opt_out", checks=["مشتری درخواست عدم تماس داده است"])

    total_remaining = customer.max_messages_per_week - customer.messages_sent_last_7_days
    if total_remaining <= 0:
        return PolicyOutcome(
            allowed=False,
            blocked_by="weekly_cap",
            checks=[f"سقف هفتگی پیام پر شده ({customer.messages_sent_last_7_days}/{customer.max_messages_per_week})"],
        )

    if not channel_consent(customer, channel):
        return PolicyOutcome(
            allowed=False,
            blocked_by="channel_consent",
            checks=[f"مشتری برای {CHANNEL_LABELS[channel]} رضایت نداده است"],
        )

    cap_remaining = _channel_cap_remaining(customer, channel)
    if cap_remaining is not None and cap_remaining <= 0:
        return PolicyOutcome(
            allowed=False,
            blocked_by="channel_cap",
            checks=[f"سقف هفتگی {CHANNEL_LABELS[channel]} پر شده است"],
        )

    if in_quiet_hours(customer, moment):
        deferred = next_send_window(customer, moment)
        checks.append(
            f"الان ساعت سکوت محلی است؛ ارسال به {deferred.astimezone(resolve_timezone(customer)).strftime('%H:%M')} منتقل شد"
        )
        return PolicyOutcome(allowed=True, deferred_until=deferred, checks=checks)

    return PolicyOutcome(allowed=True, checks=checks)


def _history_score(action, channel: Channel) -> float:
    rate = feedback_store.purchase_rate_for_action_channel(action, channel, min_samples=_HISTORY_MIN_SAMPLES)
    if rate is None:
        return 0.0
    return (rate - 0.5) * _HISTORY_WEIGHT


def _fatigue_ratio(customer: Customer, channel: Channel) -> float:
    cap = customer.max_messages_per_channel_per_week.get(channel.value)
    if not cap:
        return 0.0
    sent = customer.messages_sent_by_channel_last_7_days.get(channel.value, 0)
    return min(sent / cap, 1.0)


def rank_channels(
    customer: Customer, action, at: datetime | None = None, *, use_feedback: bool = True
) -> ChannelRanking:
    """امتیاز هر کانال بر پایه‌ی ترجیح، سابقه‌ی خرید و خستگی تماس."""
    recommendations: list[ChannelRecommendation] = []
    for channel in Channel:
        outcome = evaluate_contact(customer, channel, at)
        if not outcome.allowed:
            recommendations.append(
                ChannelRecommendation(
                    channel=channel,
                    score=0.0,
                    allowed=False,
                    reason_fa=outcome.blocked_by or "غیرمجاز",
                )
            )
            continue

        score = _PREFERRED_BASE if channel == customer.preferred_channel else _OTHER_BASE
        if use_feedback:
            score += _history_score(action, channel)
        score -= _FATIGUE_PENALTY * _fatigue_ratio(customer, channel)

        reasons = []
        if channel == customer.preferred_channel:
            reasons.append("کانال ترجیحی مشتری")
        if outcome.deferred_until:
            reasons.append("خارج از ساعت سکوت")
        if not reasons:
            reasons.append("جایگزین قابل‌دسترس")

        recommendations.append(
            ChannelRecommendation(
                channel=channel,
                score=round(score, 3),
                allowed=True,
                reason_fa=" · ".join(reasons),
            )
        )

    ranked = sorted(recommendations, key=lambda item: item.score, reverse=True)
    return ChannelRanking(
        customer_id=customer.customer_id,
        recommended_channel=ranked[0].channel,
        recommendations=ranked,
    )
