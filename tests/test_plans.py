import pytest

from botz.config import DEFAULT_MODEL
from botz.domain import PlanLimitError
from botz.plans import assert_can_talk, assert_model_allowed, get_plan


def test_reject_free_and_missing_plan():
    with pytest.raises(ValueError, match="paid-only"):
        get_plan("free")
    with pytest.raises(ValueError, match="paid-only"):
        get_plan("")


def test_starter_still_names_a_bot_cap():
    plan = get_plan("starter")
    assert plan.max_bots == 5
    assert get_plan("pro").max_bots is None
    assert get_plan("enterprise").max_bots is None


def test_usage_caps():
    assert_can_talk(get_plan("starter"), 39)
    with pytest.raises(PlanLimitError, match="40 messages"):
        assert_can_talk(get_plan("starter"), 40)
    assert_can_talk(get_plan("pro"), 499)
    with pytest.raises(PlanLimitError, match="500 messages"):
        assert_can_talk(get_plan("pro"), 500)
    assert_can_talk(get_plan("enterprise"), 10_000)


def test_any_model_on_paid_plans():
    for plan_id in ("starter", "pro", "enterprise"):
        plan = get_plan(plan_id)
        assert assert_model_allowed(plan, "openai/o1") == "openai/o1"
        assert assert_model_allowed(plan, None) == DEFAULT_MODEL
