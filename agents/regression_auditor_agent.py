from __future__ import annotations

from pathlib import Path

from agents.base import BaseAgent
from core.diagnostics import run_pytest_with_diagnostics
from core.repair_strategies import build_diagnostic_enrichment
from core.scenarios import SabotageScenario


class RegressionAuditorAgent(BaseAgent):
    name = "RegressionAuditorAgent"

    def audit(self, project_root: Path, outputs_dir: Path, scenario: SabotageScenario) -> dict[str, object]:
        enrichment = build_diagnostic_enrichment(scenario)
        report = run_pytest_with_diagnostics(
            project_root,
            outputs_dir,
            filename="regression_report.json",
            scenario_name=scenario.name,
            failure_classification=scenario.failure_classification,
            affected_component=scenario.affected_component,
            recommended_patch_strategy=scenario.patch_strategy,
            suspected_fault_category=str(enrichment["suspected_fault_category"]),
            candidate_patch_strategy=str(enrichment["candidate_patch_strategy"]),
            candidate_strategies=list(enrichment["candidate_strategies"]),
            confidence_label=str(enrichment["confidence_label"]),
            failing_assertion_summary=str(enrichment["failing_assertion_summary"]),
            failure_shape=str(enrichment["failure_shape"]),
        )
        approved = not report["failed"]
        verdict = "approved" if approved else "rejected"
        message = self.say(
            f"@PromotionGateAgent regression audit {verdict} for {scenario.name}; pytest exit code {report['exit_code']}.",
            mentions=["PromotionGateAgent"],
        )
        return {"approved": approved, "report": report, "message": message}
