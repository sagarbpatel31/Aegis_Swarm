from __future__ import annotations

from dataclasses import asdict, dataclass

from core.scenarios import SabotageScenario


@dataclass(frozen=True)
class RepairStrategyOption:
    strategy_id: str
    summary: str
    selection_reason: str


@dataclass(frozen=True)
class StrategyShapeProfile:
    scenario_name: str
    fault_category: str
    failure_shape: str
    confidence_label: str
    failing_assertion_summary: str
    trace_excerpt_hint: str
    primary_strategy: RepairStrategyOption
    fallback_strategy: RepairStrategyOption | None = None


@dataclass(frozen=True)
class RepairStrategySelection:
    scenario_name: str
    failure_shape: str
    candidate_strategies: list[str]
    selected_strategy: str
    selection_reason: str
    strategy_rank: int
    fallback_strategy: str
    fallback_used: bool
    confidence_label: str
    fault_category: str


STRATEGY_REGISTRY: dict[str, dict[str, StrategyShapeProfile]] = {
    "payment_idempotency_regression": {
        "duplicate-charge-protection:transaction-identity-mismatch": StrategyShapeProfile(
            scenario_name="payment_idempotency_regression",
            fault_category="duplicate-charge-protection",
            failure_shape="duplicate-charge-protection:transaction-identity-mismatch",
            confidence_label="high",
            failing_assertion_summary="Duplicate payment requests created a new transaction id instead of reusing the original transaction.",
            trace_excerpt_hint="AssertionError around duplicate payment transaction identity.",
            primary_strategy=RepairStrategyOption(
                strategy_id="payment_restore_idempotency_early_return",
                summary="Restore the idempotency early-return so duplicate requests reuse the original transaction.",
                selection_reason="Telemetry showed a duplicate transaction identity mismatch, so the safest primary fix is to reinstate the early-return guard before charge creation.",
            ),
            fallback_strategy=RepairStrategyOption(
                strategy_id="payment_restore_lookup_before_charge",
                summary="Reinstate the transaction lookup guard before charge creation to prevent duplicate replay.",
                selection_reason="The primary repair path did not clear promotion, so fallback to the same safe baseline fix expressed as an explicit replay guard restoration.",
            ),
        ),
        "duplicate-charge-protection:replay-guard-missing": StrategyShapeProfile(
            scenario_name="payment_idempotency_regression",
            fault_category="duplicate-charge-protection",
            failure_shape="duplicate-charge-protection:replay-guard-missing",
            confidence_label="high",
            failing_assertion_summary="Duplicate request replay bypassed the idempotency guard and attempted to create a new charge.",
            trace_excerpt_hint="AssertionError around missing idempotency replay guard.",
            primary_strategy=RepairStrategyOption(
                strategy_id="payment_reenable_idempotency_guard",
                summary="Re-enable the idempotency guard before new transactions are created.",
                selection_reason="Telemetry points to a replay-guard miss, so the primary repair is to restore the pre-charge guard branch.",
            ),
            fallback_strategy=RepairStrategyOption(
                strategy_id="payment_reapply_existing_transaction_return_path",
                summary="Reapply the existing-transaction return path for reused idempotency keys.",
                selection_reason="Fallback keeps the same safe baseline behavior while reframing the repair around the stored transaction return path.",
            ),
        ),
    },
    "discount_logic_regression": {
        "discount-formula-drift:loyalty-discount-mismatch": StrategyShapeProfile(
            scenario_name="discount_logic_regression",
            fault_category="discount-formula-drift",
            failure_shape="discount-formula-drift:loyalty-discount-mismatch",
            confidence_label="high",
            failing_assertion_summary="Loyalty discount calculation returned a higher payable total than the approved pricing rule.",
            trace_excerpt_hint="AssertionError around discounted total mismatch for loyalty member.",
            primary_strategy=RepairStrategyOption(
                strategy_id="discount_restore_loyalty_multiplier",
                summary="Restore the approved loyalty discount multiplier for eligible orders.",
                selection_reason="Telemetry isolated a loyalty discount total mismatch, so the primary strategy is to restore the approved multiplier directly.",
            ),
            fallback_strategy=RepairStrategyOption(
                strategy_id="discount_reapply_loyalty_branch",
                summary="Reapply the loyalty discount branch without changing unrelated pricing rules.",
                selection_reason="Fallback keeps the same safe baseline behavior but narrows the repair narrative to the loyalty-only pricing branch.",
            ),
        ),
        "discount-formula-drift:pricing-branch-regression": StrategyShapeProfile(
            scenario_name="discount_logic_regression",
            fault_category="discount-formula-drift",
            failure_shape="discount-formula-drift:pricing-branch-regression",
            confidence_label="high",
            failing_assertion_summary="Pricing branch drift returned an unexpected total for loyalty pricing logic.",
            trace_excerpt_hint="AssertionError around pricing branch regression for loyalty discount.",
            primary_strategy=RepairStrategyOption(
                strategy_id="discount_restore_loyalty_pricing_branch",
                summary="Restore the loyalty pricing branch that applies the approved member discount path.",
                selection_reason="Telemetry suggests the pricing branch drifted, so the primary repair is to restore the approved loyalty branch behavior.",
            ),
            fallback_strategy=RepairStrategyOption(
                strategy_id="discount_reapply_approved_multiplier_only",
                summary="Reapply the approved loyalty multiplier while keeping the standard pricing branch unchanged.",
                selection_reason="Fallback narrows the repair to the approved multiplier after the branch-oriented strategy failed promotion.",
            ),
        ),
    },
    "inventory_negative_stock_regression": {
        "inventory-guard-removal:insufficient-stock-guard-missing": StrategyShapeProfile(
            scenario_name="inventory_negative_stock_regression",
            fault_category="inventory-guard-removal",
            failure_shape="inventory-guard-removal:insufficient-stock-guard-missing",
            confidence_label="high",
            failing_assertion_summary="Inventory reservation allowed oversell instead of raising insufficient stock.",
            trace_excerpt_hint="AssertionError or missing ValueError on inventory reservation.",
            primary_strategy=RepairStrategyOption(
                strategy_id="inventory_restore_insufficient_stock_validation",
                summary="Restore the insufficient-stock validation before inventory is decremented.",
                selection_reason="Telemetry shows the insufficient-stock guard is missing, so the safest primary fix is to reinstate validation before decrement.",
            ),
            fallback_strategy=RepairStrategyOption(
                strategy_id="inventory_reinstate_stock_exhaustion_guard",
                summary="Reinstate the stock exhaustion guard before inventory is decremented.",
                selection_reason="Fallback keeps the same safe baseline repair but frames it as explicit stock exhaustion protection after the first promotion attempt failed.",
            ),
        ),
        "inventory-guard-removal:reservation-validation-regression": StrategyShapeProfile(
            scenario_name="inventory_negative_stock_regression",
            fault_category="inventory-guard-removal",
            failure_shape="inventory-guard-removal:reservation-validation-regression",
            confidence_label="high",
            failing_assertion_summary="Reservation validation drift allowed an oversell path instead of rejecting excess quantity.",
            trace_excerpt_hint="AssertionError around reservation validation regression.",
            primary_strategy=RepairStrategyOption(
                strategy_id="inventory_restore_quantity_rejection_guard",
                summary="Restore the quantity rejection guard that blocks reservations beyond available stock.",
                selection_reason="Telemetry suggests the reservation validation branch drifted, so the primary repair is to restore the rejection guard.",
            ),
            fallback_strategy=RepairStrategyOption(
                strategy_id="inventory_reapply_insufficient_stock_exception_path",
                summary="Reapply the insufficient-stock exception path before inventory is decremented.",
                selection_reason="Fallback narrows the same safe baseline repair around the explicit exception path after the first promotion attempt failed.",
            ),
        ),
    },
}


def _default_profile(scenario: SabotageScenario) -> StrategyShapeProfile:
    return next(iter(STRATEGY_REGISTRY[scenario.name].values()))


def resolve_strategy_profile(scenario: SabotageScenario, failure_shape: str | None = None) -> StrategyShapeProfile:
    profiles = STRATEGY_REGISTRY[scenario.name]
    if failure_shape and failure_shape in profiles:
        return profiles[failure_shape]
    return _default_profile(scenario)


def select_repair_strategy(
    scenario: SabotageScenario,
    *,
    failure_shape: str | None,
    iteration_number: int,
) -> RepairStrategySelection:
    profile = resolve_strategy_profile(scenario, failure_shape)
    candidate_options = [profile.primary_strategy]
    if profile.fallback_strategy is not None:
        candidate_options.append(profile.fallback_strategy)

    if iteration_number > 1 and profile.fallback_strategy is not None:
        selected = profile.fallback_strategy
        strategy_rank = 2
        fallback_used = True
    else:
        selected = profile.primary_strategy
        strategy_rank = 1
        fallback_used = False

    return RepairStrategySelection(
        scenario_name=scenario.name,
        failure_shape=profile.failure_shape,
        candidate_strategies=[option.summary for option in candidate_options],
        selected_strategy=selected.summary,
        selection_reason=selected.selection_reason,
        strategy_rank=strategy_rank,
        fallback_strategy=profile.fallback_strategy.summary if profile.fallback_strategy is not None else "same_as_primary",
        fallback_used=fallback_used,
        confidence_label=profile.confidence_label,
        fault_category=profile.fault_category,
    )


def build_diagnostic_enrichment(scenario: SabotageScenario, *, failure_shape: str | None = None) -> dict[str, object]:
    profile = resolve_strategy_profile(scenario, failure_shape)
    return {
        "failure_shape": profile.failure_shape,
        "suspected_fault_category": profile.fault_category,
        "candidate_patch_strategy": profile.primary_strategy.summary,
        "candidate_strategies": [
            profile.primary_strategy.summary,
            profile.fallback_strategy.summary if profile.fallback_strategy is not None else "same_as_primary",
        ],
        "confidence_label": profile.confidence_label,
        "failing_assertion_summary": profile.failing_assertion_summary,
        "trace_excerpt_hint": profile.trace_excerpt_hint,
        "strategy_registry_entry": {
            "failure_shape": profile.failure_shape,
            "primary_strategy": asdict(profile.primary_strategy),
            "fallback_strategy": asdict(profile.fallback_strategy) if profile.fallback_strategy is not None else None,
        },
    }

