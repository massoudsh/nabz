"""Next-Best-Action decision engine — پیاده‌سازی منطق docs/ARCHITECTURE.md بخش ۳ و ۴.

ترتیب کار: انتخاب اقدام با قوانین اولویت‌دار → تنظیم اطمینان با بازخورد واقعی →
انتخاب کانال مجاز (سیاست تماس) → محافظ سودآوری → ساخت پیام فارسی.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from statistics import mean

from app import clock, feedback_store, guardrails as guardrail_module, policy
from app.catalog import ACTION_METADATA
from app.channels import render_message
from app.insights import recommend_cross_sell, recommend_send_time, rfm_profile
from app.models import (
    AbandonStage,
    Action,
    CartStatus,
    ConversationIntent,
    Customer,
    Decision,
    GuardrailConfig,
    GuardrailOutcome,
)

# نسخه‌ی قوانین — همراه هر تصمیم ذخیره می‌شود تا بتوان آن را بازتولید کرد.
RULE_VERSION = "3"
# Pilot window informed by randomized cart-retargeting experiments (see ENGINE-EVIDENCE.md).
_CART_DELAY = timedelta(hours=24)
_CART_EXPIRY = timedelta(hours=72)


def _as_utc(moment: datetime) -> datetime:
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment.astimezone(timezone.utc)


def _cart_time(customer: Customer, at: datetime) -> datetime | None:
    updated = customer.cart.updated_at
    if customer.cart.status != CartStatus.ABANDONED or updated is None:
        return None
    updated = _as_utc(updated)
    if updated > at or at - updated > _CART_EXPIRY:
        return None
    # Orders have date-only precision; only a strictly later local date proves sequence.
    cart_date = policy.local_time(customer, updated).date()
    current_date = policy.local_time(customer, at).date()
    if any(cart_date < order.ordered_at <= current_date for order in customer.orders):
        return None
    return updated

# حداکثر میزان جابه‌جایی confidence بر اساس بازخورد واقعی (فاز ۲، issue #5).
_ADAPTIVE_ADJUSTMENT_CAP = 0.15


def _adaptive_adjustment(action: Action) -> float:
    """تنظیم confidence بر اساس نرخ خرید واقعیِ ثبت‌شده برای این اقدام."""
    rate = feedback_store.purchase_rate_for_action(action)
    if rate is None:
        return 0.0
    return _clamp((rate - 0.5) * 2 * _ADAPTIVE_ADJUSTMENT_CAP, -_ADAPTIVE_ADJUSTMENT_CAP, _ADAPTIVE_ADJUSTMENT_CAP)


def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, value))


def compute_signals(customer: Customer, at: datetime | None = None) -> dict[str, float]:
    """محاسبه‌ی امتیاز هر سیگنال بین ۰ و ۱ — docs/ARCHITECTURE.md بخش ۳."""

    at = at or clock.now()
    local_date = policy.local_time(customer, at).date()
    orders = sorted((o for o in customer.orders if o.ordered_at <= local_date), key=lambda o: o.ordered_at)

    frequency_score = _clamp(len(orders) / 8.0)

    if orders:
        discount_sensitivity = sum(1 for o in orders if o.used_discount_code) / len(orders)
    else:
        discount_sensitivity = 0.5

    if not orders:
        churn_risk = 0.4
    else:
        days_since_last = (local_date - orders[-1].ordered_at).days
        if len(orders) >= 2:
            gaps = [
                (orders[i + 1].ordered_at - orders[i].ordered_at).days
                for i in range(len(orders) - 1)
            ]
            avg_gap = mean(gaps) if mean(gaps) > 0 else 30
        else:
            avg_gap = 30
        churn_risk = _clamp(days_since_last / (avg_gap * 1.5))

    history = list(customer.past_cart_abandon_stage_history)
    cart_time = _cart_time(customer, at)
    if cart_time is not None:
        history = history + [customer.cart.abandon_stage]
    if history:
        shipping_sensitivity = sum(
            1 for s in history if s == AbandonStage.SHIPPING_COST_SEEN
        ) / len(history)
    else:
        shipping_sensitivity = 0.3

    if cart_time is not None:
        recency_component = _clamp(1 - (at - cart_time) / _CART_EXPIRY)
        value_component = _clamp(
            customer.cart.items_value / max(customer.store_avg_cart_value * 2, 1)
        )
        cart_urgency = _clamp(0.6 * recency_component + 0.4 * value_component)
    else:
        cart_urgency = 0.0

    conversation_intent_signal = 0.0
    for conv in customer.recent_conversations:
        occurred = _as_utc(conv.occurred_at)
        hours_since = (at - occurred).total_seconds() / 3600
        if orders and orders[-1].ordered_at > policy.local_time(customer, occurred).date():
            continue
        if conv.intent in (ConversationIntent.PRICE_QUESTION, ConversationIntent.INTEREST):
            if 0 <= hours_since < 48:
                conversation_intent_signal = max(
                    conversation_intent_signal, _clamp(1 - hours_since / 48)
                )

    contact_budget_remaining = customer.max_messages_per_week - customer.messages_sent_last_7_days

    return {
        "frequency_score": round(frequency_score, 3),
        "discount_sensitivity": round(discount_sensitivity, 3),
        "churn_risk": round(churn_risk, 3),
        "shipping_sensitivity": round(shipping_sensitivity, 3),
        "cart_urgency": round(cart_urgency, 3),
        "conversation_intent_signal": round(conversation_intent_signal, 3),
        "contact_budget_remaining": float(contact_budget_remaining),
    }


def _select_action(
    customer: Customer, signals: dict[str, float], cart_time: datetime | None
) -> tuple[Action, float, list[str]]:
    """قوانین اولویت‌دار — خروجی: اقدام، اطمینان پایه، دلایل."""
    reasoning: list[str] = []

    # قانون ۱: opt-out یا اتمام سقف فرکانس
    if customer.opted_out:
        reasoning.append("مشتری درخواست عدم تماس داده (opted_out=true)")
        return Action.DO_NOT_DISTURB, 1.0, reasoning
    if signals["contact_budget_remaining"] <= 0:
        reasoning.append(
            f"سقف پیام هفتگی پر شده ({customer.messages_sent_last_7_days}/{customer.max_messages_per_week})"
        )
        return Action.DO_NOT_DISTURB, 0.9, reasoning

    # قانون ۲: ریسک ریزش بالا
    if signals["churn_risk"] >= 0.7:
        reasoning.append(f"ریسک ریزش بالا (churn_risk={signals['churn_risk']})")
        return Action.WIN_BACK, 0.6 + 0.4 * signals["churn_risk"], reasoning

    # قانون ۳: سبد رهاشده در مرحله پرداخت با ارزش بالا → BNPL
    if (
        cart_time is not None
        and customer.cart.abandon_stage == AbandonStage.PAYMENT_PAGE
        and customer.cart.items_value > customer.store_avg_cart_value
    ):
        reasoning.append("سبد در مرحله پرداخت رها شده و ارزش آن بالاتر از میانگین فروشگاه است")
        return Action.BNPL_OFFER, 0.55 + 0.4 * signals["cart_urgency"], reasoning

    # قانون ۴: سبد رهاشده هنگام دیدن هزینه ارسال + حساسیت بالا
    if (
        cart_time is not None
        and customer.cart.abandon_stage == AbandonStage.SHIPPING_COST_SEEN
        and signals["shipping_sensitivity"] >= 0.5
    ):
        reasoning.append(
            f"سبد هنگام دیدن هزینه ارسال رها شده و حساسیت به ارسال بالاست ({signals['shipping_sensitivity']})"
        )
        return Action.FREE_SHIPPING, 0.5 + 0.4 * signals["shipping_sensitivity"], reasoning

    # قانون ۵: مشتری وفادار بدون نیاز به تخفیف
    if signals["discount_sensitivity"] <= 0.15 and signals["frequency_score"] >= 0.5:
        reasoning.append(
            f"سابقه‌ی خرید بدون تخفیف (discount_sensitivity={signals['discount_sensitivity']}) و خرید مکرر"
        )
        return Action.VIP_NO_DISCOUNT, 0.5 + 0.4 * signals["frequency_score"], reasoning

    # قانون ۶: سوال قیمت اخیر بدون خرید
    if signals["conversation_intent_signal"] > 0:
        reasoning.append("سوال قیمت/علاقه در مکالمه اخیر بدون خرید بعدی")
        return Action.DISCOUNT_PERCENT, 0.5 + 0.4 * signals["conversation_intent_signal"], reasoning

    # قانون ۷: خرید مکرر با حساسیت متوسط به تخفیف → کش‌بک
    if signals["frequency_score"] >= 0.6 and 0.15 < signals["discount_sensitivity"] < 0.6:
        reasoning.append("مشتری تکرارشونده با حساسیت متوسط به تخفیف")
        return Action.CASHBACK, 0.5 + 0.3 * signals["frequency_score"], reasoning

    # قانون ۸: سبد فعال با چند دسته مرتبط
    if customer.cart.status == CartStatus.ACTIVE and customer.cart.distinct_categories >= 2:
        reasoning.append("سبد فعال شامل چند دسته‌ی مرتبط است")
        return Action.BUNDLE_OFFER, 0.55, reasoning

    # پیش‌فرض: یادآوری ساده
    if customer.cart.status == CartStatus.ABANDONED and cart_time is None:
        return Action.DO_NOT_DISTURB, 0.9, ["زمان سبد معتبر نیست یا پس از آن خرید ثبت شده است"]
    reasoning.append("هیچ سیگنال قوی‌ای یافت نشد؛ یادآوری ساده مناسب‌ترین گزینه است")
    return Action.REMINDER, 0.4, reasoning


def decide(
    customer: Customer, guardrail_config: GuardrailConfig | None = None, *,
    at: datetime | None = None, use_feedback: bool = True,
) -> Decision:
    """اجرای قوانین اولویت‌دار + سیاست تماس + محافظ سودآوری."""
    config = guardrail_config or customer.guardrails or GuardrailConfig()
    at = at or clock.now()
    cart_time = _cart_time(customer, at)
    signals = compute_signals(customer, at)
    action, confidence, reasoning = _select_action(customer, signals, cart_time)
    cart_driven = cart_time is not None and action in (Action.REMINDER, Action.FREE_SHIPPING, Action.BNPL_OFFER)

    profile = rfm_profile(customer)
    cross_sell = recommend_cross_sell(customer)

    ranking = policy.rank_channels(customer, action, at, use_feedback=use_feedback)
    allowed_channels = [item for item in ranking.recommendations if item.allowed]

    if action != Action.DO_NOT_DISTURB:
        if not allowed_channels:
            reasoning.append("هیچ کانالی برای این مشتری مجاز نیست (رضایت یا سقف فرکانس)")
            action = Action.DO_NOT_DISTURB
            confidence = 0.9
            channel = customer.preferred_channel
        else:
            channel = allowed_channels[0].channel
            if channel != customer.preferred_channel:
                selected = allowed_channels[0]
                reasoning.append(
                    f"کانال {policy.channel_label(channel)} به‌جای ترجیح اولیه انتخاب شد ({selected.reason_fa})"
                )
    else:
        channel = customer.preferred_channel

    policy_outcome = policy.evaluate_contact(customer, channel, at)
    if policy_outcome.deferred_until:
        reasoning.append(policy_outcome.checks[-1])

    guardrail_outcome: GuardrailOutcome | None = None

    if action != Action.DO_NOT_DISTURB:
        adjustment = _adaptive_adjustment(action) if use_feedback else 0.0
        if adjustment != 0.0:
            reasoning.append(
                f"امتیاز بر اساس نرخ خرید واقعی این اقدام در بازخوردهای قبلی تنظیم شد ({adjustment:+.2f})"
            )
        confidence = _clamp(confidence + adjustment)

        adjusted_action, guardrail_outcome = guardrail_module.apply_guardrail(
            customer, action, config
        )
        if guardrail_outcome.downgraded:
            reasoning.append(guardrail_outcome.reason_fa)
            action = adjusted_action
    else:
        guardrail_outcome = GuardrailOutcome(
            applied=True,
            original_action=Action.DO_NOT_DISTURB,
            final_action=Action.DO_NOT_DISTURB,
        )

    send_at = earliest_contact_at = None
    if action != Action.DO_NOT_DISTURB:
        if cart_driven and cart_time is not None:
            send_at = policy.next_send_window(customer, max(at, cart_time + _CART_DELAY))
            if send_at > cart_time + _CART_EXPIRY:
                reasoning.append("پایان ساعت سکوت خارج از پنجره پیگیری سبد است")
                action = Action.DO_NOT_DISTURB
                policy_outcome = policy_outcome.model_copy(update={"allowed": False, "blocked_by": "cart_window", "deferred_until": None})
                guardrail_outcome = GuardrailOutcome(
                    applied=True, original_action=guardrail_outcome.original_action, final_action=action,
                )
                send_at = None
            elif at < cart_time + _CART_DELAY:
                reasoning.append("پیگیری سبد تا ۲۴ ساعت پس از رهاشدن به تعویق افتاد")
            earliest_contact_at = send_at
        else:
            earliest_contact_at = policy_outcome.deferred_until or at
            send_at = policy_outcome.deferred_until or recommend_send_time(customer, at)

    do_not_disturb = action == Action.DO_NOT_DISTURB
    message = "" if action == Action.DO_NOT_DISTURB else render_message(action, channel, customer.name)

    return Decision(
        customer_id=customer.customer_id,
        recommended_action=action,
        channel=channel,
        urgency=ACTION_METADATA[action]["urgency"],
        message_fa=message,
        reasoning=reasoning,
        confidence=round(_clamp(confidence), 2),
        do_not_disturb=do_not_disturb,
        signals=signals,
        segment=profile.segment,
        segment_label_fa=profile.segment_label_fa,
        recommended_send_at=send_at,
        earliest_contact_at=earliest_contact_at,
        cross_sell_category=cross_sell,
        loyalty_tier=profile.loyalty_tier,
        policy=policy_outcome,
        guardrail=guardrail_outcome,
        rule_version=RULE_VERSION,
        experiment_arm="treated",
    )
