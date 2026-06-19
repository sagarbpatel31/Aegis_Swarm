from __future__ import annotations

from pathlib import Path

from agents.base import BaseAgent
from core.diagnostics import run_pytest_with_diagnostics
from core.failure_shapes import infer_failure_shape
from core.repair_strategies import build_diagnostic_enrichment
from core.scenarios import SabotageScenario


class TelemetryMonitorAgent(BaseAgent):
    name = "TelemetryMonitorAgent"

    def collect(self, project_root: Path, outputs_dir: Path, scenario: SabotageScenario) -> dict[str, object]:
        enrichment = build_diagnostic_enrichment(scenario)
        report = run_pytest_with_diagnostics(
            project_root,
            outputs_dir,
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
        report["failure_shape"] = infer_failure_shape(report)
        outcome = "failures detected" if report["failed"] else "no failures detected"
        summary = scenario.telemetry_summary if report["failed"] else "No scenario-specific failure detected."
        report_path = Path(str(report["report_path"])).name
        message = self.say(
            f"@PatchEngineerAgent telemetry run complete for {scenario.name}: {outcome}. Failure shape: {report['failure_shape']}. {summary} Diagnostic report written to {report_path}.",
            mentions=["PatchEngineerAgent"],
        )
        return {"report": report, "message": message, "diagnostic_summary": summary}
