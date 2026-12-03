"""تست بینش مشتری — RFM/CLV، زمان ارسال، cross-sell، سطح وفاداری و نمای ۳۶۰ درجه."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.insights import build_timeline, recommend_cross_sell, recommend_send_time, rfm_profile
from app.main import app
from app.models import (
    AbandonStage,
    CartEvent,
    CartStatus,
    Channel,
    ConversationEvent,
    ConversationIntent,
    Customer,
    CustomerSegment,
    Order,
)

client = TestClient(app)

TODAY = date.today()


def _loyal_customer() -> Customer:
    return Customer(
        customer_id="t_loyal",
        name="لیلا",
        orders=[
            Order(order_id=f"o{index}", amount=400000, ordered_at=TODAY - timedelta(days=7 * (8 - index)))
            for index in range(8)
        ],
        purchased_categories={"پوشاک": 5},
    )


def _at_risk_customer() -> Customer:
    return Customer(
        customer_id="t_risk",
        name="سحر",
        orders=[
            Order(order_id="r1", amount=420000, ordered_at=TODAY - timedelta(days=150)),
            Order(order_id="r2", amount=390000, ordered_at=TODAY - timedelta(days=110)),
            Order(order_id="r3", amount=410000, ordered_at=TODAY - timedelta(days=90)),
        ],
    )


def test_rfm_profile_scores_loyal_customer_as_high_value():
    profile = rfm_profile(_loyal_customer())

    assert profile.frequency == 8
    assert profile.f_score == 5
    assert profile.segment in (CustomerSegment.CHAMPION, CustomerSegment.LOYAL)
    assert profile.clv_estimate > 0
    assert profile.referral_eligible is True


def test_rfm_profile_marks_stale_customer_as_at_risk():
    profile = rfm_profile(_at_risk_customer())

    assert profile.r_score <= 2
    assert profile.segment == CustomerSegment.AT_RISK
    assert profile.referral_eligible is False


def test_loyalty_tier_reflects_spend():
    assert rfm_profile(_loyal_customer()).loyalty_tier in ("silver", "gold")
    assert rfm_profile(Customer(customer_id="t_new")).loyalty_tier == "bronze"


def test_cross_sell_suggests_unpurchased_complementary_category():
    assert recommend_cross_sell(_loyal_customer()) == "کیف و کفش"
    assert recommend_cross_sell(Customer(customer_id="t_empty")) is None


def test_send_time_is_timezone_aware_and_in_social_hours():
    customer = Customer(
        customer_id="t_time",
        name="آوا",
        recent_conversations=[
            ConversationEvent(
                channel=Channel.WHATSAPP,
                text="سلام",
                intent=ConversationIntent.INTEREST,
                occurred_at=datetime.now(timezone.utc).replace(hour=16, minute=20),
            )
        ],
    )

    send_at = recommend_send_time(customer)
    local_hour = send_at.astimezone(ZoneInfo("Asia/Tehran")).hour

    assert send_at.tzinfo is not None
    assert 9 <= local_hour <= 20


def test_send_time_defaults_when_no_interaction_history():
    send_at = recommend_send_time(Customer(customer_id="t_quiet"))
    local_hour = send_at.astimezone(ZoneInfo("Asia/Tehran")).hour

    assert send_at.tzinfo is not None
    assert 9 <= local_hour <= 20


def test_timeline_merges_orders_cart_and_conversations_chronologically():
    now = datetime.now(timezone.utc)
    customer = Customer(
        customer_id="t_timeline",
        name="مریم",
        orders=[
            Order(order_id="a", amount=300000, ordered_at=TODAY - timedelta(days=20)),
            Order(order_id="b", amount=350000, ordered_at=TODAY - timedelta(days=5)),
        ],
        cart=CartEvent(
            status=CartStatus.ABANDONED,
            items_value=500000,
            abandon_stage=AbandonStage.SHIPPING_COST_SEEN,
            updated_at=now - timedelta(hours=3),
        ),
        recent_conversations=[
            ConversationEvent(
                channel=Channel.WHATSAPP,
                text="قیمت؟",
                intent=ConversationIntent.PRICE_QUESTION,
                occurred_at=now - timedelta(hours=1),
            )
        ],
    )

    timeline = build_timeline(customer)
    timestamps = [event.occurred_at for event in timeline.events]

    assert len(timeline.events) == 4
    assert timestamps == sorted(timestamps)
    assert [event.kind for event in timeline.events][-2:] == ["cart", "conversation"]


def test_decision_carries_segment_send_time_and_cross_sell():
    response = client.post("/decide", json=_loyal_customer().model_dump(mode="json"))

    assert response.status_code == 200
    body = response.json()
    assert body["segment"] in ("champion", "loyal")
    assert body["segment_label_fa"]
    assert body["recommended_send_at"] is not None
    assert body["cross_sell_category"] == "کیف و کفش"
    assert body["loyalty_tier"] in ("silver", "gold")


def test_segment_endpoint_returns_rfm_profile():
    response = client.post("/insights/segment", json=_at_risk_customer().model_dump(mode="json"))

    assert response.status_code == 200
    body = response.json()
    assert body["segment"] == "at_risk"
    assert 1 <= body["r_score"] <= 5


def test_payload_timeline_endpoint_returns_events():
    payload = Customer(
        customer_id="t_payload",
        name="آوا",
        orders=[Order(order_id="p1", amount=200000, ordered_at=TODAY - timedelta(days=3))],
    ).model_dump(mode="json")

    response = client.post("/insights/timeline", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["customer_id"] == "t_payload"
    assert body["events"][0]["kind"] == "order"


def test_demo_insights_cover_all_six_scenarios():
    response = client.get("/demo/insights")

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 6
    assert all(item["rfm"]["segment_label_fa"] for item in items)


def test_integration_timeline_includes_logged_decision():
    client.post(
        "/integrations/storefront/orders",
        json={
            "provider": "woocommerce",
            "customer_id": "c_timeline",
            "customer_name": "نگار",
            "order_id": "tl_1",
            "amount": 450000,
            "ordered_at": (TODAY - timedelta(days=4)).isoformat(),
        },
    )
    client.post("/integrations/customers/c_timeline/decide")

    response = client.get("/integrations/customers/c_timeline/timeline")

    assert response.status_code == 200
    kinds = [event["kind"] for event in response.json()["events"]]
    assert "order" in kinds
    assert "decision" in kinds


def test_integration_timeline_unknown_customer_returns_404():
    response = client.get("/integrations/customers/never_synced/timeline")

    assert response.status_code == 404
