from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import clock, decision_store, feedback_store
from app.main import app

client = TestClient(app)


def test_demo_audience_is_public_and_does_not_read_merchant_history(monkeypatch):
    monkeypatch.setenv("NBA_API_KEYS", "test-only-key")

    def unexpected_call(*args, **kwargs):
        raise AssertionError("Synthetic preview must not access the merchant store")

    monkeypatch.setattr(feedback_store, "purchase_rate_for_action", unexpected_call)
    monkeypatch.setattr(feedback_store, "purchase_rate_for_action_channel", unexpected_call)
    monkeypatch.setattr(decision_store, "month_incentive_spend", unexpected_call)
    monkeypatch.setattr(decision_store, "log_decision", unexpected_call)
    response = client.get("/demo/audience")
    assert response.status_code == 200
    body = response.json()
    assert body["matched_count"] == body["source_count"] == 6
    assert sum(body["status_counts"].values()) == 6
    assert sum(body["channel_counts"].values()) == 6 - body["status_counts"]["held"]
    roya = next(member for member in body["members"] if member["customer_id"] == "demo_roya")
    assert roya["status"] == "held"
    assert roya["channel"] is None and roya["suggested_at"] is None
    assert roya["earliest_contact_at"] is None
    assert roya["modeled_incentive_cost_toman"] == 0
    assert body["modeled_incentive_total_toman"] > 0
    assert body["modeled_incentive_total_toman"] == sum(m["modeled_incentive_cost_toman"] for m in body["members"])
    assert roya["reasons"]


def test_demo_filters_intersect_and_keep_total_source_count():
    query = {"cart_status": "abandoned", "channel": "whatsapp", "action": "free_shipping"}
    response = client.get("/demo/audience", params=query)
    assert response.status_code == 200
    body = response.json()
    assert body["source_count"] == 6
    assert [member["customer_id"] for member in body["members"]] == ["demo_maryam"]
    assert body["members"][0]["status"] == "later"
    assert body["modeled_incentive_total_toman"] == body["members"][0]["modeled_incentive_cost_toman"] > 0
    assert client.get("/demo/audience", params={**query, "segment": "new"}).json()["members"] == []
    assert client.get("/demo/audience", params={**query, "status": "ready"}).json()["members"] == []
    assert client.get("/demo/audience", params={**query, "status": "later"}).json()["matched_count"] == 1
    assert client.get("/demo/audience", params={"channel": "unknown"}).status_code == 422


def test_preview_is_authenticated_and_read_only(monkeypatch):
    monkeypatch.setenv("NBA_API_KEYS", "test-only-key")
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 20, 1, tzinfo=timezone.utc))

    def no_write(*args, **kwargs):
        raise AssertionError("Dry run must not log decisions")

    monkeypatch.setattr(decision_store, "log_decision", no_write)
    payload = {"customers": [{"customer_id": "customer_1", "timezone": "Asia/Tehran"}]}
    assert client.post("/audiences/preview", json=payload).status_code == 401
    headers = {"X-API-Key": "test-only-key"}
    response = client.post("/audiences/preview", headers=headers, json=payload)
    assert response.status_code == 200
    member = response.json()["members"][0]
    assert member["status"] == "later" and member["suggested_at"]
    assert member["earliest_contact_at"] == member["suggested_at"]
    assert member["timezone"] == "Asia/Tehran"
    assert client.post("/audiences/preview", headers=headers, json={"customers": payload["customers"] * 2}).status_code == 422
    too_many = [{"customer_id": str(index)} for index in range(101)]
    assert client.post("/audiences/preview", headers=headers, json={"customers": too_many}).status_code == 422


def test_ready_contact_can_still_have_a_future_recommended_time(monkeypatch):
    monkeypatch.setenv("NBA_API_KEYS", "test-only-key")
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 20, 10, tzinfo=timezone.utc))
    response = client.post("/audiences/preview", headers={"X-API-Key": "test-only-key"}, json={
        "customers": [{"customer_id": "customer_1", "timezone": "Asia/Tehran"}],
        "filters": {"status": "ready"},
    })
    assert response.status_code == 200
    body = response.json()
    member = body["members"][0]
    assert member["earliest_contact_at"] == body["evaluated_at"]
    assert datetime.fromisoformat(member["suggested_at"]) > datetime.fromisoformat(body["evaluated_at"])


def test_action_filter_uses_final_action_after_profit_guardrail(monkeypatch):
    from app import demo

    monkeypatch.setenv("NBA_API_KEYS", "test-only-key")
    customer = demo.customers()[0].model_dump(mode="json")
    customer["guardrails"] = {"gross_margin_rate": 0, "free_shipping_cost": 100000}
    headers = {"X-API-Key": "test-only-key"}
    for action, expected in [("free_shipping", 0), ("reminder", 1)]:
        response = client.post("/audiences/preview", headers=headers, json={
            "customers": [customer], "filters": {"action": action},
        })
        assert response.status_code == 200
        body = response.json()
        assert body["matched_count"] == expected
        assert body["modeled_incentive_total_toman"] == 0
        assert body["adjusted_count"] == expected
        if expected:
            assert body["members"][0]["adjusted_for_margin_or_budget"]
