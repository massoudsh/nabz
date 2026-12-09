from __future__ import annotations

from app.demo import customer_by_id
from app.engine import decide
from app.guardrails import basket_value as _basket_value
from app.guardrails import economics as _economics
from app.models import (
    Action,
    CampaignSimulation,
    CampaignSimulationItem,
    CampaignSimulationRequest,
    GuardrailConfig,
)


def _config_from_request(request: CampaignSimulationRequest) -> GuardrailConfig:
    """پیش‌بینی what-if کمپین با همان محاسبات محافظ سودآوری موتور."""
    return GuardrailConfig(
        gross_margin_rate=request.gross_margin_rate,
        free_shipping_cost=request.free_shipping_cost,
        discount_rate=request.discount_rate,
        cashback_rate=request.cashback_rate,
        win_back_rate=request.win_back_rate,
        minimum_expected_profit=request.minimum_expected_profit,
    )


def simulate_demo_campaign(request: CampaignSimulationRequest) -> CampaignSimulation:
    config = _config_from_request(request)
    items: list[CampaignSimulationItem] = []

    for customer_id in request.customer_ids:
        customer = customer_by_id(customer_id)
        if customer is None:
            continue

        # تصمیم با محافظ پیش‌فرض گرفته می‌شود؛ سپس همان تصمیم با اقتصاد سناریوی کمپین ارزیابی می‌شود.
        decision = decide(customer)
        basket = _basket_value(customer)
        result = _economics(decision.recommended_action, decision.confidence, basket, config)

        is_held = decision.do_not_disturb or result.expected_profit < request.minimum_expected_profit
        if decision.do_not_disturb:
            reason = "مشتری نباید پیام جدیدی دریافت کند؛ سقف تماس یا رضایت او رعایت می‌شود."
        elif result.expected_profit < request.minimum_expected_profit:
            reason = "پیشنهاد با حداقل سود مورد انتظار کمپین هم‌خوان نیست و نگه داشته می‌شود."
        else:
            reason = "پیشنهاد از محافظ سودآوری عبور کرده و برای اجرا مناسب است."
        items.append(
            CampaignSimulationItem(
                customer_id=customer.customer_id,
                customer_name=customer.name,
                action=decision.recommended_action,
                channel=decision.channel,
                basket_value=round(basket),
                confidence=decision.confidence,
                incentive_cost=round(result.incentive_cost),
                expected_revenue=round(result.expected_revenue),
                expected_profit=round(result.expected_profit),
                is_profitable=not is_held,
                guardrail_reason=reason,
            )
        )

    eligible = [item for item in items if item.is_profitable]
    protected_margin = sum(item.incentive_cost for item in items if not item.is_profitable)
    return CampaignSimulation(
        customer_count=len(items),
        eligible_count=len(eligible),
        held_count=len(items) - len(eligible),
        projected_revenue=round(sum(item.expected_revenue for item in eligible)),
        incentive_cost=round(sum(item.incentive_cost for item in eligible)),
        projected_profit=round(sum(item.expected_profit for item in eligible)),
        protected_margin=round(protected_margin),
        items=items,
    )
