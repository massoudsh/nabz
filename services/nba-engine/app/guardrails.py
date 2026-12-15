"""محافظ سودآوری در لحظه‌ی تصمیم.

`campaign_simulator` پیش از اجرای کمپین سود را پیش‌بینی می‌کند؛ این ماژول همان
منطق را به خودِ `decide()` می‌آورد تا یک تصمیم تک‌نفره هم نتواند حاشیه‌ی سود را
بسوزاند یا از بودجه‌ی ماهانه‌ی مشوق عبور کند.
"""

from __future__ import annotations

from dataclasses import dataclass

from app import decision_store
from app.catalog import ACTION_METADATA
from app.models import Action, Customer, GuardrailConfig, GuardrailOutcome

# زنجیره‌ی تنزل: از اقدام پرهزینه به گزینه‌ی ارزان‌تر با همان نیت.
_DOWNGRADE_CHAIN: dict[Action, list[Action]] = {
    Action.DISCOUNT_PERCENT: [Action.CASHBACK, Action.REMINDER],
    Action.CASHBACK: [Action.REMINDER],
    Action.FREE_SHIPPING: [Action.REMINDER],
    Action.WIN_BACK: [Action.REMINDER],
    Action.BUNDLE_OFFER: [Action.REMINDER],
}


@dataclass
class Economics:
    basket_value: float
    incentive_cost: float
    expected_revenue: float
    expected_profit: float


def basket_value(customer: Customer) -> float:
    """ارزش مرجع سبد: سبد جاری، وگرنه آخرین/میانگین سفارش، وگرنه میانگین فروشگاه."""
    if customer.cart.items_value > 0:
        return customer.cart.items_value
    if customer.orders:
        amounts = [order.amount for order in customer.orders]
        return sum(amounts) / len(amounts)
    return customer.store_avg_cart_value


def incentive_cost(action: Action, basket: float, config: GuardrailConfig) -> float:
    if action == Action.FREE_SHIPPING:
        return config.free_shipping_cost
    if action == Action.DISCOUNT_PERCENT:
        return basket * config.discount_rate
    if action == Action.CASHBACK:
        return basket * config.cashback_rate
    if action == Action.WIN_BACK:
        return basket * config.win_back_rate
    return 0.0


def economics(
    action: Action, basket: float, config: GuardrailConfig, *, purchase_rate: float = 1,
    baseline_rate: float = 0,
) -> Economics:
    """Contribution per redemption by default; incremental scenario with explicit rates."""
    if action == Action.DO_NOT_DISTURB:
        return Economics(basket, 0, 0, 0)
    cost = incentive_cost(action, basket, config)
    revenue = basket * purchase_rate
    profit = basket * (purchase_rate - baseline_rate) * config.gross_margin_rate - cost * purchase_rate
    return Economics(
        basket_value=round(basket, 0),
        incentive_cost=cost,
        expected_revenue=revenue,
        expected_profit=profit,
    )


def _is_viable(action: Action, basket: float, config: GuardrailConfig) -> tuple[bool, Economics]:
    economics_result = economics(action, basket, config)
    if economics_result.expected_profit < config.minimum_expected_profit:
        return False, economics_result
    if config.monthly_budget is not None:
        remaining = config.monthly_budget - decision_store.month_incentive_spend()
        if economics_result.incentive_cost > max(remaining, 0):
            return False, economics_result
    return True, economics_result


def apply_guardrail(
    customer: Customer,
    action: Action,
    config: GuardrailConfig,
) -> tuple[Action, GuardrailOutcome]:
    """در صورت زیان‌ده بودن، اقدام را در زنجیره تنزل می‌دهد و دلیل را برمی‌گرداند."""
    if action in (Action.DO_NOT_DISTURB, Action.REMINDER):
        result = economics(action, basket_value(customer), config)
        return action, GuardrailOutcome(
            applied=True,
            original_action=action,
            final_action=action,
            expected_profit=result.expected_profit,
            incentive_cost=result.incentive_cost,
        )

    basket = basket_value(customer)
    viable, result = _is_viable(action, basket, config)

    if viable:
        return action, GuardrailOutcome(
            applied=True,
            original_action=action,
            final_action=action,
            expected_profit=result.expected_profit,
            incentive_cost=result.incentive_cost,
        )

    remaining = None
    if config.monthly_budget is not None:
        remaining = round(config.monthly_budget - decision_store.month_incentive_spend(), 0)

    budget_blocked = config.monthly_budget is not None and result.incentive_cost > max(remaining or 0, 0)
    reason = (
        f"بودجه‌ی ماهانه‌ی مشوق کافی نبود؛ اقدام «{ACTION_METADATA[action]['label_fa']}» متوقف شد"
        if budget_blocked
        else (
            f"سود به‌ازای سفارش ({result.expected_profit:,.0f} تومان) کمتر از حداقل مجاز است؛ "
            f"«{ACTION_METADATA[action]['label_fa']}» ارسال نشد"
        )
    )

    for alternative in _DOWNGRADE_CHAIN.get(action, [Action.REMINDER]):
        alternative_viable, alternative_economics = _is_viable(alternative, basket, config)
        if alternative_viable:
            return alternative, GuardrailOutcome(
                applied=True,
                original_action=action,
                final_action=alternative,
                downgraded=True,
                reason_fa=reason
                + f" و به‌جای آن «{ACTION_METADATA[alternative]['label_fa']}» پیشنهاد شد",
                expected_profit=alternative_economics.expected_profit,
                incentive_cost=alternative_economics.incentive_cost,
                budget_remaining=remaining,
            )

    return Action.REMINDER, GuardrailOutcome(
        applied=True,
        original_action=action,
        final_action=Action.REMINDER,
        downgraded=True,
        reason_fa=reason + " و یادآوری ساده جایگزین شد",
        expected_profit=economics(Action.REMINDER, basket, config).expected_profit,
        incentive_cost=0,
        budget_remaining=remaining,
    )
