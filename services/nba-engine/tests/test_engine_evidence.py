from datetime import datetime, timedelta, timezone

import pytest

from app import clock, decision_store, experiments, feedback_store
from app.engine import decide
from app.guardrails import economics
from app.models import Action, CartEvent, Customer, GuardrailConfig


NOW = datetime(2026, 7, 25, 9, tzinfo=timezone.utc)


def _cart(age):
    return Customer(
        customer_id="evidence-cart",
        cart=CartEvent(status="abandoned", updated_at=NOW - timedelta(hours=age)),
    )


@pytest.mark.parametrize("age", [0, 23, 24, 72])
def test_cart_window_inclusive_and_never_early(monkeypatch, age):
    monkeypatch.setattr(clock, "now", lambda: NOW)
    customer = _cart(age)
    decision = decide(customer)
    assert decision.recommended_action == Action.REMINDER
    assert decision.recommended_send_at == max(NOW, customer.cart.updated_at + timedelta(hours=24))


@pytest.mark.parametrize("age", [-1, 73])
def test_cart_outside_window_has_no_send_time(monkeypatch, age):
    monkeypatch.setattr(clock, "now", lambda: NOW)
    decision = decide(_cart(age))
    assert decision.do_not_disturb
    assert decision.recommended_send_at is None
    assert not decision.message_fa


def test_quiet_hours_cannot_extend_cart_window(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: NOW)
    customer = _cart(71).model_copy(update={"quiet_hours_start": 12, "quiet_hours_end": 15})
    decision = decide(customer)
    assert decision.do_not_disturb
    assert decision.policy.blocked_by == "cart_window"
    assert decision.recommended_send_at is None


def test_later_local_order_closes_cart(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: NOW)
    customer = _cart(30)
    customer = Customer.model_validate({**customer.model_dump(), "orders": [
        {"order_id": "paid", "amount": 500000, "ordered_at": "2026-07-25"},
    ]})
    assert decide(customer).do_not_disturb


def test_contribution_per_order_is_not_incremental_contribution():
    config = GuardrailConfig()
    basket = 520000
    assert economics(Action.FREE_SHIPPING, basket, config).expected_profit == pytest.approx(107000)
    scenario = economics(Action.FREE_SHIPPING, basket, config, purchase_rate=0.05, baseline_rate=0.01)
    assert scenario.expected_profit == pytest.approx(3530)
    flat = economics(Action.FREE_SHIPPING, basket, config, purchase_rate=0.05, baseline_rate=0.05)
    assert flat.expected_profit == pytest.approx(-3750)


def test_historical_feedback_does_not_claim_significance(monkeypatch):
    arms = {str(i): "treated" if i < 50 else "control" for i in range(100)}
    monkeypatch.setattr(decision_store, "list_decisions", lambda **kwargs: [])
    monkeypatch.setattr(decision_store, "arms_for_customers", lambda: arms)
    monkeypatch.setattr(feedback_store, "purchased_customer_ids", lambda: {str(i) for i in range(50)})
    report = experiments.build_report()
    assert report.absolute_lift == 1
    assert not report.significant
    assert report.confidence_interval_low is None
    assert report.confidence_interval_high is None
    assert report.measurement_basis == "historical_feedback_only"
