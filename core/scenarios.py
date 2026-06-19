from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SabotageScenario:
    name: str
    description: str
    target_file: str
    injected_bug_behavior: str
    expected_failing_tests: list[str]
    patch_strategy: str
    risk_category: str
    business_impact: str
    risk_notes: str
    recommended_rollback: str
    affected_component: str
    failure_classification: str
    sabotage_snippet: str
    baseline_snippet: str
    telemetry_summary: str
    recommended_policy_profile: str
    policy_notes: str
    auto_approve_on_first_pass: bool
    manual_review_on_retry_recovery: bool
    recommended_promotion_profile: str
    promotion_notes: str
    default_release_risk_level: str
    recommended_rollout_profile: str
    recommended_environment: str
    rollout_notes: str
    default_rollout_path: str


SCENARIOS: dict[str, SabotageScenario] = {
    "payment_idempotency_regression": SabotageScenario(
        name="payment_idempotency_regression",
        description="Break duplicate payment protection so retries create a second charge.",
        target_file="payment_service.py",
        injected_bug_behavior="Bypass the idempotency early-return and allow a duplicate transaction to be created.",
        expected_failing_tests=["test_process_payment_is_idempotent_for_duplicate_requests"],
        patch_strategy="Restore the existing transaction return path for reused idempotency keys.",
        risk_category="financial-integrity",
        business_impact="Customers can be double-charged during retry storms or network reconnects.",
        risk_notes="Double-charge regressions must be blocked unless duplicate request replay is proven safe.",
        recommended_rollback="Revert the sabotage commit or redeploy the last known-good payment replay guard.",
        affected_component="payment replay path",
        failure_classification="financial-integrity",
        sabotage_snippet="""        if idempotency_key in self._transactions_by_key:
            # BUG: duplicate calls incorrectly create a fresh charge.
            pass
""",
        baseline_snippet="""        if idempotency_key in self._transactions_by_key:
            return self._transactions_by_key[idempotency_key]
""",
        telemetry_summary="Pytest isolated an idempotency failure: a duplicate payment request produced a new transaction id instead of returning the original charge.",
        recommended_policy_profile="strict-review",
        policy_notes="Payment integrity faults should land in operator review even on first-pass repair because customer financial impact is immediate.",
        auto_approve_on_first_pass=False,
        manual_review_on_retry_recovery=True,
        recommended_promotion_profile="strict-review",
        promotion_notes="Financial integrity fixes should not be marked promote-ready without explicit operator validation, even when tests pass.",
        default_release_risk_level="high",
        recommended_rollout_profile="strict-rollout",
        recommended_environment="staging",
        rollout_notes="Payment resilience missions should prefer staged rollout posture with explicit rollback coverage even after approval.",
        default_rollout_path="staged_rollout",
    ),
    "discount_logic_regression": SabotageScenario(
        name="discount_logic_regression",
        description="Misapply the loyalty discount so larger orders receive too little discount.",
        target_file="payment_service.py",
        injected_bug_behavior="Lower the loyalty discount rate from 10 percent to 2 percent during total calculation.",
        expected_failing_tests=["test_calculate_discounted_total_applies_loyalty_discount"],
        patch_strategy="Restore the correct loyalty discount multiplier used for eligible orders.",
        risk_category="pricing-integrity",
        business_impact="Discounted orders are overcharged, creating revenue leakage through refunds and trust loss.",
        risk_notes="Pricing logic changes must retain business-approved discount formulas and customer trust guarantees.",
        recommended_rollback="Revert the pricing commit or re-enable the last verified loyalty discount calculation.",
        affected_component="discount calculator",
        failure_classification="pricing-integrity",
        sabotage_snippet="""        if is_loyalty_member:
            return round(subtotal * 0.98, 2)
""",
        baseline_snippet="""        if is_loyalty_member:
            return round(subtotal * 0.90, 2)
""",
        telemetry_summary="Telemetry found a pricing regression: loyalty discount calculations returned a higher payable total than expected.",
        recommended_policy_profile="balanced-demo",
        policy_notes="Pricing regressions can auto-approve on first-pass recovery, but retry recoveries should be reviewed before promotion.",
        auto_approve_on_first_pass=True,
        manual_review_on_retry_recovery=True,
        recommended_promotion_profile="balanced-demo",
        promotion_notes="Pricing fixes can be promote-ready after clean first-pass recovery, but retry recoveries should be held for review.",
        default_release_risk_level="medium",
        recommended_rollout_profile="balanced-rollout",
        recommended_environment="staging",
        rollout_notes="Pricing fixes can simulate a canary in staging on first-pass recovery, with retry paths staged more conservatively.",
        default_rollout_path="canary_ready",
    ),
    "inventory_negative_stock_regression": SabotageScenario(
        name="inventory_negative_stock_regression",
        description="Allow reservations to oversell stock and push inventory below zero.",
        target_file="payment_service.py",
        injected_bug_behavior="Skip the insufficient inventory guard and subtract requested units unconditionally.",
        expected_failing_tests=["test_reserve_inventory_blocks_negative_stock"],
        patch_strategy="Restore the quantity check that rejects reservations exceeding available units.",
        risk_category="operational-resilience",
        business_impact="Oversold inventory creates fulfillment failures, cancellations, and manual recovery work.",
        risk_notes="Inventory safety checks must never permit negative stock in automated reservation flows.",
        recommended_rollback="Revert the reservation logic change or restore the last known-good stock validation gate.",
        affected_component="inventory reservation guard",
        failure_classification="operational-resilience",
        sabotage_snippet="""        if quantity > available:
            # BUG: inventory protection disabled, reservation will oversell.
            pass
""",
        baseline_snippet="""        if quantity > available:
            raise ValueError("insufficient stock")
""",
        telemetry_summary="Telemetry detected an inventory protection failure: the service accepted a reservation that should have been rejected for insufficient stock.",
        recommended_policy_profile="balanced-demo",
        policy_notes="Operational inventory faults can auto-approve on clean first-pass repair, with retries escalated for review.",
        auto_approve_on_first_pass=True,
        manual_review_on_retry_recovery=True,
        recommended_promotion_profile="balanced-demo",
        promotion_notes="Operational resilience fixes can promote after clean recovery, but any fallback-heavy path should pause for review.",
        default_release_risk_level="medium",
        recommended_rollout_profile="balanced-rollout",
        recommended_environment="preprod",
        rollout_notes="Inventory protection changes should simulate rollout in preprod first, with staged checkpoints before full progression.",
        default_rollout_path="staged_rollout",
    ),
}


def get_scenario(name: str) -> SabotageScenario:
    try:
        return SCENARIOS[name]
    except KeyError as exc:
        raise ValueError(f"Unknown sabotage scenario: {name}") from exc


def list_scenarios() -> list[SabotageScenario]:
    return list(SCENARIOS.values())
