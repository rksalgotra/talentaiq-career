import uuid
import enum
from sqlalchemy import Column, String, Boolean, DateTime, Integer, Float, ForeignKey, Enum, func, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.core.database import Base


class SubscriptionPlan(str, enum.Enum):
    FREE    = "free"
    STARTER = "starter"   # ₹299/month — 300 apps
    PRO     = "pro"       # ₹599/month — 900 apps
    POWER   = "power"     # ₹1199/month — 3000 apps


PLAN_LIMITS = {
    SubscriptionPlan.FREE:    {"applications_per_month": 10,   "price_inr": 0},
    SubscriptionPlan.STARTER: {"applications_per_month": 300,  "price_inr": 299},
    SubscriptionPlan.PRO:     {"applications_per_month": 900,  "price_inr": 599},
    SubscriptionPlan.POWER:   {"applications_per_month": 3000, "price_inr": 1199},
}


class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    candidate_id = Column(UUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, unique=True)

    plan = Column(
        Enum(SubscriptionPlan, name="subscription_plan", values_callable=lambda x: [e.value for e in x]),
        default=SubscriptionPlan.FREE, nullable=False,
    )
    is_active = Column(Boolean, default=True)

    # Razorpay
    razorpay_subscription_id = Column(String(200), nullable=True)
    razorpay_customer_id = Column(String(200), nullable=True)

    # Usage (resets monthly)
    applications_used_this_month = Column(Integer, default=0)
    usage_reset_at = Column(DateTime(timezone=True), nullable=True)

    current_period_start = Column(DateTime(timezone=True), nullable=True)
    current_period_end = Column(DateTime(timezone=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    candidate = relationship("Candidate", back_populates="subscription")

    __table_args__ = (
        Index("ix_subscriptions_plan_active", "plan", "is_active"),
        Index("ix_subscriptions_razorpay", "razorpay_subscription_id"),
    )
