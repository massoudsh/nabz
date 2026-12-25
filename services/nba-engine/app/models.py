"""Pydantic schemas for the Nabz Next-Best-Action engine."""

from __future__ import annotations

from datetime import date, datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Channel(str, Enum):
    INSTAGRAM_DM = "instagram_dm"
    WHATSAPP = "whatsapp"
    SMS = "sms"


class AbandonStage(str, Enum):
    NONE = "none"
    SHIPPING_COST_SEEN = "shipping_cost_seen"
    PAYMENT_PAGE = "payment_page"


class CartStatus(str, Enum):
    ABANDONED = "abandoned"
    ACTIVE = "active"
    COMPLETED = "completed"
    NONE = "none"


class ConversationIntent(str, Enum):
    PRICE_QUESTION = "price_question"
    COMPLAINT = "complaint"
    INTEREST = "interest"
    NONE = "none"


class Action(str, Enum):
    REMINDER = "reminder"
    FREE_SHIPPING = "free_shipping"
    DISCOUNT_PERCENT = "discount_percent"
    CASHBACK = "cashback"
    BNPL_OFFER = "bnpl_offer"
    BUNDLE_OFFER = "bundle_offer"
    VIP_NO_DISCOUNT = "vip_no_discount"
    WIN_BACK = "win_back"
    DO_NOT_DISTURB = "do_not_disturb"


class CustomerSegment(str, Enum):
    """RFM segment — هم‌ارز قابلیتی که رقبای CRM/باشگاه مشتریان ارائه می‌دهند."""

    CHAMPION = "champion"
    LOYAL = "loyal"
    POTENTIAL = "potential"
    NEW = "new"
    AT_RISK = "at_risk"
    HIBERNATING = "hibernating"
    NEEDS_ATTENTION = "needs_attention"


class TimelineEventKind(str, Enum):
    ORDER = "order"
    CART = "cart"
    CONVERSATION = "conversation"
    DECISION = "decision"
    FEEDBACK = "feedback"


class Order(BaseModel):
    order_id: str
    amount: float = Field(..., ge=0, description="مبلغ سفارش به تومان")
    used_discount_code: bool = False
    ordered_at: date


class CartEvent(BaseModel):
    status: CartStatus = CartStatus.NONE
    items_value: float = Field(0, ge=0)
    abandon_stage: AbandonStage = AbandonStage.NONE
    updated_at: Optional[datetime] = None
    distinct_categories: int = Field(0, ge=0, description="تعداد دسته‌های متفاوت آیتم‌های سبد فعلی")


class ConversationEvent(BaseModel):
    channel: Channel
    text: str = ""
    intent: ConversationIntent = ConversationIntent.NONE
    occurred_at: datetime


class GuardrailConfig(BaseModel):
    """اقتصاد فروشگاه برای نگه‌داشتن حاشیه‌ی سود در لحظه‌ی تصمیم."""

    gross_margin_rate: float = Field(0.35, ge=0, le=1)
    free_shipping_cost: float = Field(75000, ge=0)
    discount_rate: float = Field(0.10, ge=0, le=1)
    cashback_rate: float = Field(0.08, ge=0, le=1)
    win_back_rate: float = Field(0.15, ge=0, le=1)
    minimum_expected_profit: float = Field(0, ge=0)
    monthly_budget: Optional[float] = Field(
        None, ge=0, description="سقف ماهانه‌ی هزینه‌ی مشوق؛ None یعنی بدون سقف"
    )


class GuardrailOutcome(BaseModel):
    applied: bool = False
    original_action: Optional[Action] = None
    final_action: Optional[Action] = None
    downgraded: bool = False
    reason_fa: str = ""
    expected_profit: float = Field(0, description="Legacy name: contribution per redeemed order, not a forecast")
    incentive_cost: float = 0
    budget_remaining: Optional[float] = None


class PolicyOutcome(BaseModel):
    allowed: bool = True
    checks: list[str] = Field(default_factory=list)
    blocked_by: Optional[str] = None
    deferred_until: Optional[datetime] = None


class Customer(BaseModel):
    customer_id: str
    name: str = "مشتری"
    preferred_channel: Channel = Channel.INSTAGRAM_DM
    opted_out: bool = False
    max_messages_per_week: int = Field(3, ge=0)
    messages_sent_last_7_days: int = Field(0, ge=0)
    joined_at: Optional[date] = None

    orders: list[Order] = Field(default_factory=list)
    cart: CartEvent = Field(default_factory=CartEvent)
    recent_conversations: list[ConversationEvent] = Field(default_factory=list)
    last_story_reaction_at: Optional[datetime] = None
    past_cart_abandon_stage_history: list[AbandonStage] = Field(
        default_factory=list, description="سابقه‌ی مرحله‌ی رهاشدن سبدهای قبلی (اختیاری)"
    )

    # میانگین ارزش سبد فروشگاه، برای مقایسه نسبی سبد این مشتری (اختیاری، پیش‌فرض معقول)
    store_avg_cart_value: float = Field(300000, ge=0)

    # تعداد خرید به‌تفکیک دسته — ورودی پیشنهاد مکمل (cross-sell)
    purchased_categories: dict[str, int] = Field(default_factory=dict)

    # اقتصاد فروشگاه؛ اگر ارسال نشود مقادیر پیش‌فرض محافظ اعمال می‌شود
    guardrails: Optional["GuardrailConfig"] = None

    # سیاست تماس: منطقه‌ی زمانی، رضایت هر کانال و سقف پیام هر کانال
    timezone: str = Field("Asia/Tehran", description="منطقه‌ی زمانی IANA برای ساعت تماس محلی")
    channel_consent: dict[str, bool] = Field(
        default_factory=dict,
        description="رضایت به‌تفکیک کانال؛ کانال غایب یعنی مجاز",
    )
    messages_sent_by_channel_last_7_days: dict[str, int] = Field(
        default_factory=dict,
        description="تعداد پیام ارسالی به‌تفکیک کانال در ۷ روز گذشته",
    )
    max_messages_per_channel_per_week: dict[str, int] = Field(
        default_factory=dict,
        description="سقف پیام هفتگی به‌تفکیک کانال؛ کانال غایب یعنی بدون سقف جداگانه",
    )
    quiet_hours_start: int = Field(21, ge=0, le=23, description="شروع ساعت سکوت به وقت محلی")
    quiet_hours_end: int = Field(9, ge=0, le=23, description="پایان ساعت سکوت به وقت محلی")


class Decision(BaseModel):
    customer_id: str
    recommended_action: Action
    channel: Channel
    urgency: str  # low | medium | high
    message_fa: str
    reasoning: list[str]
    confidence: float = Field(..., ge=0, le=1, description="Rule-fit score, not a calibrated purchase probability")
    do_not_disturb: bool = False
    signals: dict[str, float] = Field(default_factory=dict)

    # بینش مشتری: سگمنت RFM، زمان ارسال پیشنهادی، پیشنهاد مکمل و سطح وفاداری
    segment: CustomerSegment = CustomerSegment.NEEDS_ATTENTION
    segment_label_fa: str = "نیازمند توجه"
    recommended_send_at: Optional[datetime] = None
    earliest_contact_at: Optional[datetime] = None
    cross_sell_category: Optional[str] = None
    loyalty_tier: str = "bronze"

    # سیاست تماس، محافظ سود و نسخه‌ی قوانین (برای بازتولیدپذیری تصمیم)
    policy: Optional[PolicyOutcome] = None
    guardrail: Optional[GuardrailOutcome] = None
    rule_version: str = "1"
    experiment_arm: str = "treated"


class RfmProfile(BaseModel):
    """پروفایل RFM + تخمین ارزش طول عمر مشتری (CLV)."""

    customer_id: str
    recency_days: int = Field(..., ge=0)
    frequency: int = Field(..., ge=0)
    monetary: float = Field(..., ge=0)
    r_score: int = Field(..., ge=1, le=5)
    f_score: int = Field(..., ge=1, le=5)
    m_score: int = Field(..., ge=1, le=5)
    average_order_value: float = Field(..., ge=0)
    segment: CustomerSegment
    segment_label_fa: str
    clv_estimate: float = Field(..., ge=0)
    loyalty_tier: str
    loyalty_label_fa: str
    referral_eligible: bool = False


class TimelineEvent(BaseModel):
    occurred_at: datetime
    kind: TimelineEventKind
    title_fa: str
    detail_fa: str
    channel: Optional[Channel] = None


class CustomerTimeline(BaseModel):
    """نمای ۳۶۰ درجه: سفارش، سبد، مکالمه، تصمیم و بازخورد در یک خط زمانی."""

    customer_id: str
    name: str
    segment: CustomerSegment
    segment_label_fa: str
    loyalty_tier: str
    clv_estimate: float
    events: list[TimelineEvent] = Field(default_factory=list)


class DemoInsightItem(BaseModel):
    customer_id: str
    name: str
    next_action: Action
    rfm: RfmProfile
    recommended_send_at: Optional[datetime] = None
    cross_sell_category: Optional[str] = None


class DemoInsights(BaseModel):
    items: list[DemoInsightItem]


class CampaignFeedback(BaseModel):
    """نتیجه‌ی واقعی یک اقدام پیشنهادی — docs/ARCHITECTURE.md بخش ۲ (CampaignHistory)."""

    customer_id: str
    action: Action
    channel: Channel
    opened: bool = False
    purchased: bool = False
    sent_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ConversationProvider(str, Enum):
    INSTAGRAM_GRAPH = "instagram_graph"
    WHATSAPP_BUSINESS = "whatsapp_business"


class StorefrontProvider(str, Enum):
    GENERIC = "generic"
    WOOCOMMERCE = "woocommerce"
    SHOPIFY = "shopify"


class ConversationIngest(BaseModel):
    provider: ConversationProvider
    customer_id: str
    text: str = ""
    channel: Channel
    intent: ConversationIntent = ConversationIntent.NONE
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    customer_name: str = "مشتری"
    opted_out: bool = False


class StorefrontOrderIngest(BaseModel):
    provider: StorefrontProvider = StorefrontProvider.GENERIC
    customer_id: str
    order_id: str
    amount: float = Field(..., ge=0)
    used_discount_code: bool = False
    ordered_at: date
    customer_name: str = "مشتری"


class StorefrontCartIngest(BaseModel):
    provider: StorefrontProvider = StorefrontProvider.GENERIC
    customer_id: str
    status: CartStatus = CartStatus.NONE
    items_value: float = Field(0, ge=0)
    abandon_stage: AbandonStage = AbandonStage.NONE
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    distinct_categories: int = Field(0, ge=0)
    customer_name: str = "مشتری"


class CustomerSnapshot(BaseModel):
    customer: Customer
    order_count: int
    conversation_count: int


class CampaignReport(BaseModel):
    total_decisions: int
    approved_decisions: int
    rejected_decisions: int
    pending_decisions: int
    feedback_count: int
    opened_count: int
    purchased_count: int
    purchase_rate: float


class DemoOverview(BaseModel):
    customers: list[Customer]
    decisions: list[Decision]
    action_counts: dict[str, int]


class CampaignSimulationRequest(BaseModel):
    purchase_rate: float = Field(0.05, ge=0, le=1, description="Hypothetical treated conversion rate")
    baseline_rate: float = Field(0.01, ge=0, le=1, description="Hypothetical no-contact conversion rate")
    customer_ids: list[str] = Field(min_length=1)
    gross_margin_rate: float = Field(0.35, ge=0, le=1)
    free_shipping_cost: float = Field(75000, ge=0)
    discount_rate: float = Field(0.10, ge=0, le=1)
    cashback_rate: float = Field(0.08, ge=0, le=1)
    win_back_rate: float = Field(0.15, ge=0, le=1)
    minimum_expected_profit: float = Field(0, ge=0)


class CampaignSimulationItem(BaseModel):
    customer_id: str
    customer_name: str
    action: Action
    channel: Channel
    basket_value: float
    confidence: float
    incentive_cost: float
    expected_revenue: float
    expected_profit: float
    is_profitable: bool
    guardrail_reason: str


class CampaignSimulation(BaseModel):
    customer_count: int
    eligible_count: int
    held_count: int
    projected_revenue: float
    incentive_cost: float
    projected_profit: float
    protected_margin: float
    items: list[CampaignSimulationItem]


class ChannelRecommendation(BaseModel):
    channel: Channel
    score: float
    allowed: bool
    reason_fa: str


class ChannelRanking(BaseModel):
    customer_id: str
    recommended_channel: Channel
    recommendations: list[ChannelRecommendation]


class IncrementalityGroup(str, Enum):
    CONTROL = "control"
    TREATED = "treated"


class IncrementalityReport(BaseModel):
    """مقایسه‌ی گروه آزمایش و کنترل — معیار واقعی اثر، نه انتساب خام."""

    total_decisions: int
    treated_count: int
    control_count: int
    treated_purchase_rate: float
    control_purchase_rate: float
    absolute_lift: float | None = None
    relative_lift: Optional[float] = None
    confidence_interval_low: float | None = None
    confidence_interval_high: float | None = None
    measurement_basis: str = "historical_feedback_only"
    significant: bool = False
    notes: list[str] = Field(default_factory=list)


class IdentityAliasType(str, Enum):
    PHONE = "phone"
    INSTAGRAM = "instagram"
    EMAIL = "email"


class IdentityAlias(BaseModel):
    alias_type: IdentityAliasType
    value: str


class IdentityLinkRequest(BaseModel):
    customer_id: str
    aliases: list[IdentityAlias] = Field(min_length=1)


class IdentityProfile(BaseModel):
    customer_id: str
    aliases: list[IdentityAlias] = Field(default_factory=list)
    merged_from: list[str] = Field(default_factory=list)


class IdentityMergeRequest(BaseModel):
    primary_customer_id: str
    secondary_customer_id: str


class BulkReviewRequest(BaseModel):
    decision_ids: list[str] = Field(min_length=1)
    action: str = Field(..., pattern="^(approve|reject)$")
    reason_code: str = ""
    reviewer: str = ""


class BulkReviewResult(BaseModel):
    updated: int
    skipped: list[str] = Field(default_factory=list)


class AuditEntry(BaseModel):
    decision_id: str
    customer_id: str
    action: str
    channel: str
    status: str
    confidence: float
    rule_version: str
    experiment_arm: str
    created_at: datetime
    reviewed_at: Optional[datetime] = None
    reviewed_by: Optional[str] = None
    reason_code: Optional[str] = None


class AuditTrail(BaseModel):
    entries: list[AuditEntry]
