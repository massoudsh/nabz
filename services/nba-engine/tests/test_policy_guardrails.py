"""سیاست تماس (کانال/ساعت/سقف) و محافظ سودآوری در لحظه‌ی تصمیم."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app import feedback_store, policy
from app.engine import decide
from app.main import app
from app.models import (
    AbandonStage,
    Action,
    CampaignFeedback,
    CartEvent,
    CartStatus,
    Channel,
    ConversationEvent,
    ConversationIntent,
    Customer,
    GuardrailConfig,
    Order,
)

client = TestClient(app)
TODAY = date.today()
TEHRAN = ZoneInfo("Asia/Tehran")


def _shipping_customer(**kwargs) -> Customer:
    return Customer(
        customer_id="t_policy_shipping",
        name="مریم",
        preferred_channel=Channel.WHATSAPP,
        cart=CartEvent(
            status=CartStatus.ABANDONED,
            items_value=520000,
            abandon_stage=AbandonStage.SHIPPING_COST_SEEN,
            updated_at=datetime.now(timezone.utc) - timedelta(hours=5),
        ),
        past_cart_abandon_stage_history=[AbandonStage.SHIPPING_COST_SEEN],
        **kwargs,
    )


def test_quiet_hours_defer_send_time_instead_of_blocking():
    customer = _shipping_customer(quiet_hours_start=21, quiet_hours_end=9)
    # 23:30 تهران = ساعت سکوت
    moment = datetime(2026, 6, 1, 20, 0, tzinfo=timezone.utc)

    outcome = policy.evaluate_contact(customer, Channel.WHATSAPP, at=moment)

    assert outcome.allowed is True
    assert outcome.deferred_until is not None
    assert outcome.deferred_until > moment
    assert outcome.deferred_until.astimezone(TEHRAN).hour == 9


def test_daytime_in_tehran_is_not_quiet():
    customer = _shipping_customer()
    moment = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)  # 15:30 تهران

    assert policy.in_quiet_hours(customer, moment) is False


def test_channel_consent_blocks_only_that_channel():
    customer = Customer(
        customer_id="t_consent",
        name="آوا",
        preferred_channel=Channel.WHATSAPP,
        channel_consent={"whatsapp": False},
    )

    assert policy.evaluate_contact(customer, Channel.WHATSAPP).allowed is False
    assert policy.evaluate_contact(customer, Channel.SMS).allowed is True


def test_channel_cap_is_enforced_per_channel():
    customer = Customer(
        customer_id="t_channel_cap",
        name="سحر",
        max_messages_per_week=5,
        max_messages_per_channel_per_week={"sms": 1},
        messages_sent_by_channel_last_7_days={"sms": 1},
    )

    assert policy.evaluate_contact(customer, Channel.SMS).allowed is False
    assert policy.evaluate_contact(customer, Channel.WHATSAPP).allowed is True


def test_decision_switches_to_allowed_channel():
    customer = _shipping_customer(channel_consent={"whatsapp": False})

    decision = decide(customer)

    assert decision.recommended_action == Action.FREE_SHIPPING
    assert decision.channel != Channel.WHATSAPP
    assert any("کانال" in reason for reason in decision.reasoning)


def test_decision_holds_when_every_channel_is_blocked():
    customer = _shipping_customer(
        channel_consent={"whatsapp": False, "instagram_dm": False, "sms": False}
    )

    decision = decide(customer)

    assert decision.recommended_action == Action.DO_NOT_DISTURB
    assert decision.do_not_disturb is True
    assert decision.message_fa == ""


def test_channel_ranking_prefers_history_over_preference():
    customer = Customer(customer_id="t_rank", name="لیلا", preferred_channel=Channel.INSTAGRAM_DM)
    for index in range(6):
        feedback_store.record(
            CampaignFeedback(
                customer_id=f"t_rank_hist_{index}",
                action=Action.BUNDLE_OFFER,
                channel=Channel.WHATSAPP,
                opened=True,
                purchased=True,
            )
        )

    ranking = policy.rank_channels(customer, Action.BUNDLE_OFFER)

    assert ranking.recommended_channel == Channel.WHATSAPP
    assert ranking.recommendations[0].score > ranking.recommendations[-1].score


def test_guardrail_downgrades_unprofitable_discount():
    customer = Customer(
        customer_id="t_guard_discount",
        name="آوا",
        orders=[Order(order_id="g1", amount=200000, ordered_at=TODAY - timedelta(days=5))],
        recent_conversations=[
            ConversationEvent(
                channel=Channel.INSTAGRAM_DM,
                text="قیمت این مدل چقدر است؟",
                intent=ConversationIntent.PRICE_QUESTION,
                occurred_at=datetime.now(timezone.utc) - timedelta(hours=2),
            )
        ],
    )
    strict = GuardrailConfig(gross_margin_rate=0.05, discount_rate=0.5, minimum_expected_profit=10000)

    decision = decide(customer, strict)

    assert decision.guardrail is not None
    assert decision.guardrail.downgraded is True
    assert decision.recommended_action == Action.REMINDER
    assert decision.guardrail.incentive_cost == 0


def test_guardrail_keeps_profitable_incentive():
    customer = _shipping_customer()
    healthy = GuardrailConfig(gross_margin_rate=0.4, free_shipping_cost=50000)

    decision = decide(customer, healthy)

    assert decision.recommended_action == Action.FREE_SHIPPING
    assert decision.guardrail is not None
    assert decision.guardrail.downgraded is False
    assert decision.guardrail.expected_profit > 0


def test_guardrail_blocks_when_monthly_budget_is_exhausted():
    customer = _shipping_customer()

    decision = decide(customer, GuardrailConfig(monthly_budget=0))

    assert decision.recommended_action != Action.FREE_SHIPPING
    assert decision.guardrail is not None
    assert "بودجه" in decision.guardrail.reason_fa


def test_channel_endpoint_returns_ranking():
    response = client.post(
        "/insights/channels",
        json=Customer(customer_id="t_chan", name="مریم", preferred_channel=Channel.WHATSAPP).model_dump(mode="json"),
    )

    assert response.status_code == 200
    body = response.json()
    assert len(body["recommendations"]) == 3
    assert body["recommended_channel"] in {item["channel"] for item in body["recommendations"]}
    scores = [item["score"] for item in body["recommendations"]]
    assert scores == sorted(scores, reverse=True)
