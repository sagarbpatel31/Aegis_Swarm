from __future__ import annotations

from core.failure_shapes import infer_failure_shape
from core.repair_strategies import build_diagnostic_enrichment, select_repair_strategy
from core.scenarios import get_scenario


def test_selector_is_deterministic_for_same_input() -> None:
    scenario = get_scenario("payment_idempotency_regression")
    first = select_repair_strategy(
        scenario,
        failure_shape="duplicate-charge-protection:transaction-identity-mismatch",
        iteration_number=1,
    )
    second = select_repair_strategy(
        scenario,
        failure_shape="duplicate-charge-protection:transaction-identity-mismatch",
        iteration_number=1,
    )
    assert first == second


def test_selector_can_choose_different_strategies_for_different_failure_shapes() -> None:
    scenario = get_scenario("discount_logic_regression")
    loyalty_shape = select_repair_strategy(
        scenario,
        failure_shape="discount-formula-drift:loyalty-discount-mismatch",
        iteration_number=1,
    )
    branch_shape = select_repair_strategy(
        scenario,
        failure_shape="discount-formula-drift:pricing-branch-regression",
        iteration_number=1,
    )
    assert loyalty_shape.selected_strategy != branch_shape.selected_strategy
    assert loyalty_shape.failure_shape != branch_shape.failure_shape


def test_selector_uses_fallback_on_retry_when_configured() -> None:
    scenario = get_scenario("inventory_negative_stock_regression")
    selection = select_repair_strategy(
        scenario,
        failure_shape="inventory-guard-removal:reservation-validation-regression",
        iteration_number=2,
    )
    assert selection.fallback_used is True
    assert selection.strategy_rank == 2
    assert selection.selected_strategy == selection.fallback_strategy


def test_diagnostic_enrichment_records_candidate_strategies_and_failure_shape() -> None:
    scenario = get_scenario("payment_idempotency_regression")
    enrichment = build_diagnostic_enrichment(
        scenario,
        failure_shape="duplicate-charge-protection:replay-guard-missing",
    )
    assert enrichment["failure_shape"] == "duplicate-charge-protection:replay-guard-missing"
    assert len(enrichment["candidate_strategies"]) == 2
    assert enrichment["candidate_patch_strategy"] in enrichment["candidate_strategies"]


def test_failure_shape_inference_uses_assertion_summary_and_fault_category() -> None:
    report = {
        "suspected_fault_category": "duplicate-charge-protection",
        "failing_tests": ["test_payment_service.py::test_duplicate_payment_returns_same_transaction"],
        "failing_assertion_summary": "Duplicate payment requests created a new transaction id instead of reusing the original transaction.",
        "affected_component": "payment replay path",
        "stack_trace_excerpt": ["AssertionError: transaction_id mismatch"],
    }
    assert infer_failure_shape(report) == "duplicate-charge-protection:transaction-identity-mismatch"
