"""Paid plan catalog and limit checks. Payments are not charged in v1."""

from __future__ import annotations

from botz.config import DEFAULT_MODEL, MODEL_CATALOG
from botz.domain import Plan, PlanId, PlanLimitError, User

PLANS: dict[PlanId, Plan] = {
    "starter": Plan(
        id="starter",
        name="Starter",
        price_usd=15,
        blurb="Any model, 40 messages / month.",
        max_bots=5,
        max_monthly_builds=40,
        allowed_models=None,
        features=(
            "Any model",
            "40 messages / month",
        ),
    ),
    "pro": Plan(
        id="pro",
        name="Pro",
        price_usd=45,
        blurb="Any model, 500 messages / month.",
        max_bots=None,
        max_monthly_builds=500,
        allowed_models=None,
        features=(
            "Any model",
            "500 messages / month",
        ),
    ),
    "enterprise": Plan(
        id="enterprise",
        name="Enterprise",
        price_usd=200,
        blurb="Any model, unlimited messages.",
        max_bots=None,
        max_monthly_builds=None,
        allowed_models=None,
        features=(
            "Any model",
            "Unlimited messages",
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


def models_for_plan(plan: Plan) -> list[dict]:
    if plan.allowed_models is None:
        catalog = [
            {
                "id": model.id,
                "label": model.label,
                "cost": model.cost,
                "notes": model.notes,
            }
            for model in MODEL_CATALOG
        ]
    else:
        allowed = set(plan.allowed_models)
        catalog = [
            {
                "id": model.id,
                "label": model.label,
                "cost": model.cost,
                "notes": model.notes,
            }
            for model in MODEL_CATALOG
            if model.id in allowed
        ]
    return catalog


def models_for_user(user: User) -> list[dict]:
    from botz import store

    plan = get_plan(user.plan)
    catalog = models_for_plan(plan)
    seen = {item["id"] for item in catalog}
    for custom in store.list_custom_models(user.id):
        if custom.model_id in seen:
            continue
        catalog.append(
            {
                "id": custom.model_id,
                "label": custom.label or custom.model_id,
                "cost": "custom",
                "notes": "Added on this account.",
            }
        )
        seen.add(custom.model_id)
    return catalog


def can_choose_any_model(plan: Plan) -> bool:
    return plan.allowed_models is None


def assert_model_allowed(plan: Plan, model_id: str | None) -> str:
    chosen = (model_id or "").strip() or DEFAULT_MODEL
    if plan.allowed_models is None:
        return chosen
    if chosen not in plan.allowed_models:
        allowed = ", ".join(plan.allowed_models)
        raise PlanLimitError(f"{plan.name} can only use {allowed}.")
    return chosen


def assert_can_talk(plan: Plan, messages_this_month: int) -> None:
    if plan.max_monthly_builds is None:
        return
    if messages_this_month >= plan.max_monthly_builds:
        raise PlanLimitError(
            f"{plan.name} allows {plan.max_monthly_builds} messages per month. "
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
        "max_monthly_messages": plan.max_monthly_builds,
        "max_monthly_builds": plan.max_monthly_builds,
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
        "display_name": user.display_name,
        "default_model": user.default_model,
        "plan_details": plan_payload(plan),
    }
