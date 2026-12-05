"""Paid plan catalog and limit checks. Payments are not charged in v1."""

from __future__ import annotations

from botz.config import DEFAULT_MODEL, MODEL_CATALOG
from botz.domain import Plan, PlanId, PlanLimitError, Role, User

FULL_ROSTER: tuple[Role, ...] = (
    Role(
        id="planner",
        label="Planner",
        instructions="You plan a full-stack app: entities, screens, and API needs.",
    ),
    Role(
        id="architect",
        label="Architect",
        instructions="You design schema.sql and backend routes. Not the visual UI.",
    ),
    Role(
        id="designer",
        label="Designer",
        instructions="You design type, color, spacing, and CSS. Human UI, never generic AI slop.",
    ),
    Role(
        id="builder",
        label="Builder",
        instructions="You implement the frontend that talks to the API. Follow the UI skill.",
    ),
    Role(
        id="reviewer",
        label="Reviewer",
        instructions="You review full-stack quality in review.md. You do not implement.",
    ),
)

PLANS: dict[PlanId, Plan] = {
    "starter": Plan(
        id="starter",
        name="Starter",
        price_usd=15,
        blurb="Full-stack crew, any model, up to 5 bots.",
        max_bots=5,
        max_monthly_builds=40,
        allowed_models=None,
        roster="full",
        features=(
            "Create up to 5 bots",
            "Full-stack roster (backend, frontend, data)",
            "Any OpenRouter model",
            "40 app builds / month",
        ),
    ),
    "pro": Plan(
        id="pro",
        name="Pro",
        price_usd=45,
        blurb="Unlimited bots, high usage, full-stack crew.",
        max_bots=None,
        max_monthly_builds=500,
        allowed_models=None,
        roster="full",
        features=(
            "Unlimited bots",
            "Full roster",
            "Any OpenRouter model",
            "High usage: 500 app builds / month",
        ),
    ),
    "enterprise": Plan(
        id="enterprise",
        name="Enterprise",
        price_usd=200,
        blurb="Top tier: unlimited bots and builds, full roster, any model.",
        max_bots=None,
        max_monthly_builds=None,
        allowed_models=None,
        roster="full",
        features=(
            "Unlimited bots",
            "Unlimited app builds",
            "Full roster",
            "Any OpenRouter model",
            "Top-tier limits",
        ),
    ),
}

PLAN_ORDER: tuple[PlanId, ...] = ("starter", "pro", "enterprise")
PAID_PLANS = PLAN_ORDER


def get_plan(plan_id: str) -> Plan:
    cleaned = (plan_id or "").strip().lower()
    if cleaned in {"free", ""}:
        raise ValueError("Botz is paid-only. Pick starter, pro, or enterprise.")
    if cleaned not in PLANS:
        raise ValueError(
            f"Unknown plan {plan_id!r}. Choose starter, pro, or enterprise."
        )
    return PLANS[cleaned]  # type: ignore[index]


def roster_for(plan: Plan) -> tuple[Role, ...]:
    return FULL_ROSTER


def role_ids_for(plan: Plan) -> frozenset[str]:
    return frozenset(role.id for role in roster_for(plan))


def models_for_plan(plan: Plan) -> list[dict]:
    if plan.allowed_models is None:
        return [
            {
                "id": model.id,
                "label": model.label,
                "cost": model.cost,
                "notes": model.notes,
            }
            for model in MODEL_CATALOG
        ]
    allowed = set(plan.allowed_models)
    return [
        {
            "id": model.id,
            "label": model.label,
            "cost": model.cost,
            "notes": model.notes,
        }
        for model in MODEL_CATALOG
        if model.id in allowed
    ]


def can_choose_any_model(plan: Plan) -> bool:
    return plan.allowed_models is None


def assert_role_allowed(plan: Plan, role: str) -> str:
    cleaned = (role or "").strip() or "builder"
    if cleaned not in role_ids_for(plan):
        allowed = ", ".join(sorted(role_ids_for(plan)))
        raise PlanLimitError(
            f"{plan.name} uses the {plan.roster} roster ({allowed}). "
            f"That role is not available: {cleaned}."
        )
    return cleaned


def assert_model_allowed(plan: Plan, model_id: str | None) -> str:
    chosen = (model_id or "").strip() or DEFAULT_MODEL
    if plan.allowed_models is None:
        return chosen
    if chosen not in plan.allowed_models:
        allowed = ", ".join(plan.allowed_models)
        raise PlanLimitError(f"{plan.name} can only use {allowed}.")
    return chosen


def assert_can_create_bot(plan: Plan, bot_count: int) -> None:
    if plan.max_bots is None:
        return
    if bot_count >= plan.max_bots:
        raise PlanLimitError(
            f"{plan.name} allows up to {plan.max_bots} bots. Upgrade your plan to create more."
        )


def assert_can_build(plan: Plan, builds_this_month: int) -> None:
    if plan.max_monthly_builds is None:
        return
    if builds_this_month >= plan.max_monthly_builds:
        raise PlanLimitError(
            f"{plan.name} allows {plan.max_monthly_builds} app builds per month. "
            "Upgrade your plan for more usage."
        )


def plan_payload(plan: Plan) -> dict:
    return {
        "id": plan.id,
        "name": plan.name,
        "price_usd": plan.price_usd,
        "price_label": f"${plan.price_usd}/mo",
        "blurb": plan.blurb,
        "max_bots": plan.max_bots,
        "max_monthly_builds": plan.max_monthly_builds,
        "roster": plan.roster,
        "can_choose_any_model": can_choose_any_model(plan),
        "models": models_for_plan(plan),
        "features": list(plan.features),
    }


def user_public(user: User) -> dict:
    plan = get_plan(user.plan)
    return {
        "id": user.id,
        "email": user.email,
        "plan": user.plan,
        "created_at": user.created_at,
        "plan_details": plan_payload(plan),
    }
