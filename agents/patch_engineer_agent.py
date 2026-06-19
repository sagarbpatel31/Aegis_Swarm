from __future__ import annotations

import json
from pathlib import Path

from agents.base import BaseAgent
from core.repair_strategies import select_repair_strategy
from core.scenarios import SabotageScenario


class PatchEngineerAgent(BaseAgent):
    name = "PatchEngineerAgent"

    def apply_patch(
        self,
        diagnostic_report_path: Path,
        payment_service_path: Path,
        scenario: SabotageScenario,
        *,
        iteration_number: int,
    ) -> dict[str, object]:
        report = json.loads(diagnostic_report_path.read_text(encoding="utf-8"))
        source = payment_service_path.read_text(encoding="utf-8")
        changed = False
        selection = select_repair_strategy(
            scenario,
            failure_shape=str(report.get("failure_shape") or ""),
            iteration_number=iteration_number,
        )

        if report.get("failed") and scenario.sabotage_snippet in source:
            source = source.replace(scenario.sabotage_snippet, scenario.baseline_snippet)
            payment_service_path.write_text(source, encoding="utf-8")
            changed = True

        if changed:
            text = (
                f"@RiskGateAgent iteration {iteration_number} applied strategy "
                f"'{selection.selected_strategy}' for {scenario.name}."
            )
        else:
            text = (
                f"@RiskGateAgent iteration {iteration_number} could not apply strategy "
                f"'{selection.selected_strategy}' for {scenario.name} because the expected sabotage signature was not present."
            )

        return {
            "changed": changed,
            "message": self.say(text, mentions=["RiskGateAgent"]),
            "scenario": scenario.name,
            "patch_strategy_used": selection.selected_strategy,
            "selected_strategy": selection.selected_strategy,
            "candidate_strategies": selection.candidate_strategies,
            "failure_shape": selection.failure_shape,
            "selection_reason": selection.selection_reason,
            "strategy_rank": selection.strategy_rank,
            "fallback_strategy": selection.fallback_strategy,
            "fallback_used": selection.fallback_used,
            "repair_confidence": selection.confidence_label,
            "suspected_fault_category": selection.fault_category,
            "patch_result": "restored_baseline_guard" if changed else "expected_sabotage_signature_missing",
        }
