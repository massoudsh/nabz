"""Read-only campaign audience preview, using final decisions after safeguards."""

from collections import Counter
from datetime import datetime
from math import fsum
from typing import Literal

from pydantic import BaseModel, Field

from app import clock
from app.catalog import ACTION_METADATA
from app.engine import decide
from app.models import Action, CartStatus, Channel, Customer, CustomerSegment, GuardrailConfig
from app.policy import resolve_timezone

Readiness = Literal["ready", "later", "held"]


class DuplicateCustomerError(ValueError):
    pass


class AudienceFilters(BaseModel):
    segment: CustomerSegment | None = None
    channel: Channel | None = None
    action: Action | None = None
    cart_status: CartStatus | None = None
    status: Readiness | None = None


class AudienceRequest(BaseModel):
    filters: AudienceFilters = Field(default_factory=AudienceFilters)
    customers: list[Customer] = Field(min_length=1, max_length=100)


class AudienceMember(BaseModel):
    customer_id: str
    name: str
    segment_fa: str
    action_fa: str
    channel: Channel | None
    status: Readiness
    earliest_contact_at: datetime | None
    suggested_at: datetime | None
    timezone: str
    reasons: list[str]
    modeled_incentive_cost_toman: float
    adjusted_for_margin_or_budget: bool


class AudiencePreview(BaseModel):
    evaluated_at: datetime
    source_count: int
    matched_count: int
    status_counts: dict[Readiness, int]
    channel_counts: dict[Channel, int]
    modeled_incentive_total_toman: float
    adjusted_count: int
    members: list[AudienceMember]


def preview(customers: list[Customer], filters: AudienceFilters, *, synthetic: bool = False) -> AudiencePreview:
    at = clock.now()
    seen: set[str] = set()
    members: list[AudienceMember] = []
    statuses: Counter[Readiness] = Counter({"ready": 0, "later": 0, "held": 0})
    channels: Counter[Channel] = Counter({channel: 0 for channel in Channel})
    # Demo uses neither persisted feedback nor merchant budget settings.
    override = GuardrailConfig() if synthetic else None

    for customer in customers:
        if customer.customer_id in seen:
            raise DuplicateCustomerError("شناسهٔ مشتری نباید تکراری باشد.")
        seen.add(customer.customer_id)
        if filters.cart_status is not None and customer.cart.status != filters.cart_status:
            continue

        decision = decide(customer, override, at=at, use_feedback=not synthetic)
        held = decision.do_not_disturb or (decision.policy is not None and not decision.policy.allowed)
        channel = None if held else decision.channel
        earliest = None if held else decision.earliest_contact_at
        status: Readiness = "held" if held else "later" if earliest and earliest > at else "ready"
        if (
            (filters.segment is not None and filters.segment != decision.segment)
            or (filters.action is not None and filters.action != decision.recommended_action)
            or (filters.channel is not None and filters.channel != channel)
            or (filters.status is not None and filters.status != status)
        ):
            continue

        suggested_at = None if held else decision.recommended_send_at
        statuses[status] += 1
        if channel is not None:
            channels[channel] += 1
        members.append(AudienceMember(
            customer_id=customer.customer_id,
            name=customer.name,
            segment_fa=decision.segment_label_fa,
            action_fa=ACTION_METADATA[decision.recommended_action]["label_fa"],
            channel=channel,
            status=status,
            earliest_contact_at=earliest,
            suggested_at=suggested_at,
            timezone=resolve_timezone(customer).key,
            reasons=decision.reasoning,
            modeled_incentive_cost_toman=decision.guardrail.incentive_cost if decision.guardrail and not held else 0,
            adjusted_for_margin_or_budget=bool(decision.guardrail and decision.guardrail.downgraded),
        ))

    return AudiencePreview(
        evaluated_at=at, source_count=len(seen), matched_count=len(members),
        status_counts=dict(statuses), channel_counts=dict(channels), members=members,
        modeled_incentive_total_toman=round(fsum(member.modeled_incentive_cost_toman for member in members), 2),
        adjusted_count=sum(member.adjusted_for_margin_or_budget for member in members),
    )
