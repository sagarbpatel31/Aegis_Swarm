from __future__ import annotations

from pathlib import Path

from agents.base import BaseAgent
from core.diagnostics import run_pytest_with_diagnostics
from core.repair_strategies import build_diagnostic_enrichment
from core.scenarios import get_scenario


SECRET_MARKERS = ("api_key", "secret", "token", "password", "-----BEGIN")
VALIDATION_MARKERS = ("raise ValueError", "validate", "insufficient stock", "idempotency_key in", "is_loyalty_member")


class RiskGateAgent(BaseAgent):
    name = "RiskGateAgent"

    def review(
        self,
        project_root: Path,
        outputs_dir: Path,
        *,
        scenario_name: str,
        failure_classification: str,
        affected_component: str,
        recommended_patch_strategy: str,
        expected_files: set[str],
        patch_changed_files: list[str],
        patch_diff: str,
        target_file: Path,
        regression_test_file: Path,
        expected_test_names: list[str],
        rollback_plan: str | None,
    ) -> dict[str, object]:
        enrichment = build_diagnostic_enrichment(get_scenario(scenario_name))
        report = run_pytest_with_diagnostics(
            project_root,
            outputs_dir,
            filename="risk_gate_report.json",
            scenario_name=scenario_name,
            failure_classification=failure_classification,
            affected_component=affected_component,
            recommended_patch_strategy=recommended_patch_strategy,
            suspected_fault_category=str(enrichment["suspected_fault_category"]),
            candidate_patch_strategy=str(enrichment["candidate_patch_strategy"]),
            candidate_strategies=list(enrichment["candidate_strategies"]),
            confidence_label=str(enrichment["confidence_label"]),
            failing_assertion_summary=str(enrichment["failing_assertion_summary"]),
            failure_shape=str(enrichment["failure_shape"]),
        )
        blocking_reasons: list[str] = []

        if not set(patch_changed_files).issubset(expected_files):
            blocking_reasons.append("Patch modified files outside the expected scope.")
        if report["failed"]:
            blocking_reasons.append("Candidate patch does not pass the full regression suite.")
        if not self._has_regression_tests(regression_test_file, expected_test_names):
            blocking_reasons.append("Expected regression tests were not preserved.")
        if self._contains_hardcoded_secrets(target_file):
            blocking_reasons.append("Potential hardcoded secret detected in patched source.")
        if self._removes_validation_logic(patch_diff):
            blocking_reasons.append("Patch removes or weakens validation logic.")
        if not rollback_plan:
            blocking_reasons.append("Rollback plan is missing.")

        approved = not blocking_reasons
        status = "approved" if approved else "blocked"
        message = self.say(
            f"@RegressionAuditorAgent risk gate {status}. "
            + ("Patch is safe to promote to final audit." if approved else "Blocking reasons: " + "; ".join(blocking_reasons)),
            mentions=["RegressionAuditorAgent"] if approved else ["PatchEngineerAgent"],
            payload={"blocking_reasons": blocking_reasons, "risk_gate_status": status},
        )
        return {
            "approved": approved,
            "report": report,
            "blocking_reasons": blocking_reasons,
            "message": message,
            "status": "APPROVED" if approved else "BLOCKED",
        }

    def feedback_for_retry(self, blocking_reasons: list[str]) -> dict[str, object]:
        message = self.say(
            "@PatchEngineerAgent risk gate blocked promotion. Address: " + "; ".join(blocking_reasons),
            mentions=["PatchEngineerAgent"],
            payload={"blocking_reasons": blocking_reasons},
        )
        return {"message": message}

    def _has_regression_tests(self, regression_test_file: Path, expected_test_names: list[str]) -> bool:
        source = regression_test_file.read_text(encoding="utf-8")
        return all(test_name in source for test_name in expected_test_names)

    def _contains_hardcoded_secrets(self, target_file: Path) -> bool:
        lowered = target_file.read_text(encoding="utf-8").lower()
        return any(marker in lowered for marker in SECRET_MARKERS)

    def _removes_validation_logic(self, patch_diff: str) -> bool:
        for line in patch_diff.splitlines():
            if line.startswith("-") and not line.startswith("---") and any(marker in line for marker in VALIDATION_MARKERS):
                return True
        return False
