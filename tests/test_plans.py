import pytest

from botz.config import DEFAULT_MODEL
from botz.domain import PlanLimitError
from botz.plans import (
    FULL_ROSTER,
    assert_can_build,
    assert_can_create_bot,
    assert_model_allowed,
    assert_role_allowed,
    get_plan,
)


def test_reject_free_and_missing_plan():
    with pytest.raises(ValueError, match="paid-only"):
        get_plan("free")
    with pytest.raises(ValueError, match="paid-only"):
        get_plan("")


def test_starter_bot_cap():
    plan = get_plan("starter")
    assert plan.max_bots == 5
    assert_can_create_bot(plan, 4)
    with pytest.raises(PlanLimitError, match="5 bots"):
        assert_can_create_bot(plan, 5)


def test_pro_and_enterprise_unlimited_bots():
    assert_can_create_bot(get_plan("pro"), 10_000)
    assert_can_create_bot(get_plan("enterprise"), 10_000)


def test_usage_caps():
    assert_can_build(get_plan("starter"), 39)
    with pytest.raises(PlanLimitError, match="40 app builds"):
        assert_can_build(get_plan("starter"), 40)
    assert_can_build(get_plan("pro"), 499)
    with pytest.raises(PlanLimitError, match="500 app builds"):
        assert_can_build(get_plan("pro"), 500)
    assert_can_build(get_plan("enterprise"), 10_000)


def test_any_model_on_paid_plans():
    for plan_id in ("starter", "pro", "enterprise"):
        plan = get_plan(plan_id)
        assert assert_model_allowed(plan, "openai/o1") == "openai/o1"
        assert assert_model_allowed(plan, None) == DEFAULT_MODEL


def test_full_roster_roles():
    plan = get_plan("starter")
    ids = {role.id for role in FULL_ROSTER}
    assert ids == {"planner", "architect", "designer", "builder", "reviewer"}
    assert_role_allowed(plan, "architect")
    with pytest.raises(PlanLimitError):
        assert_role_allowed(plan, "intern")
