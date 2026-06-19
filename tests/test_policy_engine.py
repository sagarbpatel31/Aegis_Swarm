from __future__ import annotations

from core.policy_engine import evaluate_policy, evaluate_rollout_policy
from core.scenarios import get_scenario


def test_disabled_policy_passthroughs_approval_and_promotion() -> None:
    decision = evaluate_policy(
        policy_profile="disabled",
        scenario=get_scenario("discount_logic_regression"),
        repair_summary={
            "repair_outcome": "first_pass_recovery",
            "fallback_used": False,
        },
        requested_approval_mode="auto-approve-safe",
        risk_gate_status="APPROVED",
    )
    assert decision.approval_outcome == "passthrough"
    assert decision.promotion_outcome == "passthrough"


def test_balanced_demo_holds_retry_recovery_for_promotion() -> None:
    decision = evaluate_policy(
        policy_profile="balanced-demo",
        scenario=get_scenario("discount_logic_regression"),
        repair_summary={
            "repair_outcome": "recovered_after_retry",
            "fallback_used": True,
        },
        requested_approval_mode="auto-approve-safe",
        risk_gate_status="APPROVED",
    )
    assert decision.approval_outcome == "require_manual_review"
    assert decision.promotion_outcome == "hold_for_review"


def test_strict_review_holds_financial_integrity_first_pass_for_promotion() -> None:
    decision = evaluate_policy(
        policy_profile="strict-review",
        scenario=get_scenario("payment_idempotency_regression"),
        repair_summary={
            "repair_outcome": "first_pass_recovery",
            "fallback_used": False,
        },
        requested_approval_mode="auto-approve-safe",
        risk_gate_status="APPROVED",
    )
    assert decision.approval_outcome == "require_manual_review"
    assert decision.promotion_outcome == "hold_for_review"


def test_scenario_default_uses_scenario_release_risk_for_promotion_hold() -> None:
    decision = evaluate_policy(
        policy_profile="scenario-default",
        scenario=get_scenario("payment_idempotency_regression"),
        repair_summary={
            "repair_outcome": "first_pass_recovery",
            "fallback_used": False,
        },
        requested_approval_mode="auto-approve-safe",
        risk_gate_status="APPROVED",
    )
    assert decision.approval_outcome == "require_manual_review"
    assert decision.promotion_outcome == "hold_for_review"


def test_demo_safe_rollout_allows_canary_for_promotable_mission() -> None:
    decision = evaluate_rollout_policy(
        rollout_profile="demo-safe",
        scenario=get_scenario("discount_logic_regression"),
        repair_summary={"repair_outcome": "first_pass_recovery", "fallback_used": False},
        approval_state="approved",
        operator_decision="approved",
        promotion_status="promote_ready",
        release_risk_level="low",
    )
    assert decision.rollout_outcome == "canary_ready"


def test_balanced_rollout_stages_retry_recovery() -> None:
    decision = evaluate_rollout_policy(
        rollout_profile="balanced-rollout",
        scenario=get_scenario("inventory_negative_stock_regression"),
        repair_summary={"repair_outcome": "recovered_after_retry", "fallback_used": True},
        approval_state="approved",
        operator_decision="approved",
        promotion_status="promote_ready",
        release_risk_level="medium",
    )
    assert decision.rollout_outcome == "staged_rollout"


def test_strict_rollout_holds_financial_integrity_even_when_promotable() -> None:
    decision = evaluate_rollout_policy(
        rollout_profile="strict-rollout",
        scenario=get_scenario("payment_idempotency_regression"),
        repair_summary={"repair_outcome": "first_pass_recovery", "fallback_used": False},
        approval_state="approved",
        operator_decision="approved",
        promotion_status="promote_ready",
        release_risk_level="medium",
    )
    assert decision.rollout_outcome == "hold_rollout"


def test_scenario_default_rollout_uses_environment_defaults() -> None:
    decision = evaluate_rollout_policy(
        rollout_profile="scenario-default",
        scenario=get_scenario("inventory_negative_stock_regression"),
        repair_summary={"repair_outcome": "first_pass_recovery", "fallback_used": False},
        approval_state="approved",
        operator_decision="approved",
        promotion_status="promote_ready",
        release_risk_level="medium",
    )
    assert decision.target_environment == "preprod"
    assert decision.rollout_outcome == "staged_rollout"
