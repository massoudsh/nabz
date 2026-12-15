"""آزمایش/کنترل (incrementality)، ادغام هویت و حاکمیت تصمیم."""

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app import decision_store, experiments
from app.engine import RULE_VERSION
from app.main import app
from app.models import IncrementalityGroup

client = TestClient(app)
TODAY = date.today()


def test_assign_arm_is_stable_and_extreme_rates_are_deterministic():
    assert experiments.assign_arm("c_any", 0.0) == IncrementalityGroup.TREATED
    assert experiments.assign_arm("c_any", 1.0) == IncrementalityGroup.CONTROL

    first = experiments.assign_arm("c_stable", 0.3)
    assert all(experiments.assign_arm("c_stable", 0.3) == first for _ in range(5))


def test_holdout_split_is_roughly_proportional():
    arms = [experiments.assign_arm(f"c_{index}", 0.5) for index in range(400)]
    controls = sum(1 for arm in arms if arm == IncrementalityGroup.CONTROL)

    assert 140 <= controls <= 260


def test_incrementality_report_structure_and_notes():
    decision_store.log_decision(
        __import__("app.models", fromlist=["Decision"]).Decision(
            customer_id="c_inc_1",
            recommended_action="reminder",
            channel="sms",
            urgency="low",
            message_fa="سلام",
            reasoning=["test"],
            confidence=0.5,
        )
    )

    response = client.get("/reports/incrementality")

    assert response.status_code == 200
    body = response.json()
    assert body["total_decisions"] >= 1
    assert body["treated_count"] + body["control_count"] >= 1
    assert 0 <= body["treated_purchase_rate"] <= 1
    assert 0 <= body["control_purchase_rate"] <= 1
    assert body["notes"]


def test_control_arm_is_recorded_on_decision(monkeypatch):
    monkeypatch.setenv("NBA_HOLDOUT_RATE", "1")
    from app.models import Decision

    decision = Decision(
        customer_id="c_control_only",
        recommended_action="reminder",
        channel="sms",
        urgency="low",
        message_fa="سلام",
        reasoning=["test"],
        confidence=0.5,
    )

    decision_store.log_decision(decision)

    assert decision.experiment_arm == "control"
    entries = [entry for entry in decision_store.list_decisions() if entry.customer_id == "c_control_only"]
    assert entries and entries[0].experiment_arm == "control"


def _ingest_order(client: TestClient, customer_id: str, order_id: str, amount: float) -> None:
    response = client.post(
        "/integrations/storefront/orders",
        json={
            "provider": "woocommerce",
            "customer_id": customer_id,
            "customer_name": customer_id,
            "order_id": order_id,
            "amount": amount,
            "ordered_at": (TODAY - timedelta(days=3)).isoformat(),
        },
    )
    assert response.status_code == 200


def test_identity_link_and_resolve():
    response = client.post(
        "/identities/link",
        json={
            "customer_id": "id_primary",
            "aliases": [
                {"alias_type": "phone", "value": "0912 000 0001"},
                {"alias_type": "instagram", "value": "@Nabz_Shop"},
            ],
        },
    )

    assert response.status_code == 200
    assert len(response.json()["aliases"]) == 2

    resolved = client.get("/identities/resolve", params={"alias_type": "phone", "value": "09120000001"})
    assert resolved.status_code == 200
    assert resolved.json()["customer_id"] == "id_primary"

    instagram = client.get("/identities/resolve", params={"alias_type": "instagram", "value": "nabz_shop"})
    assert instagram.json()["customer_id"] == "id_primary"


def test_identity_resolve_unknown_returns_404():
    response = client.get("/identities/resolve", params={"alias_type": "email", "value": "nobody@example.com"})

    assert response.status_code == 404


def test_identity_merge_moves_history_and_records_origin():
    _ingest_order(client, "merge_primary", "mp_1", 300000)
    _ingest_order(client, "merge_secondary", "ms_1", 450000)
    client.post(
        "/identities/link",
        json={"customer_id": "merge_secondary", "aliases": [{"alias_type": "phone", "value": "09350000002"}]},
    )

    response = client.post(
        "/identities/merge",
        json={"primary_customer_id": "merge_primary", "secondary_customer_id": "merge_secondary"},
    )

    assert response.status_code == 200
    body = response.json()
    assert "merge_secondary" in body["merged_from"]
    assert any(alias["value"] == "09350000002" for alias in body["aliases"])

    snapshot = client.get("/integrations/customers/merge_primary").json()
    assert snapshot["order_count"] == 2
    assert client.get("/integrations/customers/merge_secondary").status_code == 404


def test_identity_merge_rejects_missing_customer():
    response = client.post(
        "/identities/merge",
        json={"primary_customer_id": "does_not_exist", "secondary_customer_id": "also_missing"},
    )

    assert response.status_code == 404


def test_bulk_review_and_audit_trail():
    decision = client.post(
        "/decide",
        json={"customer_id": "c_audit", "name": "نگار"},
    )
    assert decision.status_code == 200
    assert decision.json()["rule_version"] == RULE_VERSION

    entries = [entry for entry in client.get("/reports/audit").json()["entries"] if entry["customer_id"] == "c_audit"]
    assert entries
    decision_id = entries[0]["decision_id"]

    review = client.post(
        "/admin/decisions/bulk",
        json={
            "decision_ids": [decision_id, "missing-id"],
            "action": "approve",
            "reason_code": "campaign_q4",
            "reviewer": "sara",
        },
    )

    assert review.status_code == 200
    assert review.json()["updated"] == 1
    assert review.json()["skipped"] == ["missing-id"]

    reviewed = [
        entry
        for entry in client.get("/reports/audit").json()["entries"]
        if entry["decision_id"] == decision_id
    ][0]
    assert reviewed["status"] == "approved"
    assert reviewed["reviewed_by"] == "sara"
    assert reviewed["reason_code"] == "campaign_q4"


def test_bulk_review_rejects_invalid_action():
    response = client.post(
        "/admin/decisions/bulk",
        json={"decision_ids": ["x"], "action": "maybe"},
    )

    assert response.status_code == 422
