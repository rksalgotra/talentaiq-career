from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID
from dataclasses import dataclass
from app.models.billing import Subscription, SubscriptionPlan, PLAN_LIMITS


@dataclass
class SubscriptionUsage:
    plan: str
    used: int
    limit: int
    is_over_limit: bool


async def get_subscription_usage(
    db: AsyncSession,
    candidate_id: UUID,
) -> SubscriptionUsage:
    result = await db.execute(
        select(Subscription).where(Subscription.candidate_id == candidate_id)
    )
    sub = result.scalar_one_or_none()

    if not sub:
        # No subscription record — treat as free plan
        plan = SubscriptionPlan.FREE
        used = 0
    else:
        plan = SubscriptionPlan(sub.plan)
        used = sub.applications_used_this_month

    limit = PLAN_LIMITS[plan]["applications_per_month"]
    return SubscriptionUsage(
        plan=plan.value,
        used=used,
        limit=limit,
        is_over_limit=used >= limit,
    )


async def increment_application_usage(
    db: AsyncSession,
    candidate_id: UUID,
) -> None:
    from sqlalchemy import update
    await db.execute(
        update(Subscription)
        .where(Subscription.candidate_id == candidate_id)
        .values(
            applications_used_this_month=Subscription.applications_used_this_month + 1
        )
    )
    await db.commit()
