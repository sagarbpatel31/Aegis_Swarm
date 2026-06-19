from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import traceback
from pathlib import Path


def run_pytest_with_diagnostics(
    project_root: Path,
    outputs_dir: Path,
    filename: str = "diagnostic_report.json",
    *,
    scenario_name: str | None = None,
    failure_classification: str | None = None,
    affected_component: str | None = None,
    recommended_patch_strategy: str | None = None,
    suspected_fault_category: str | None = None,
    candidate_patch_strategy: str | None = None,
    candidate_strategies: list[str] | None = None,
    confidence_label: str | None = None,
    failing_assertion_summary: str | None = None,
    failure_shape: str | None = None,
) -> dict[str, object]:
    outputs_dir.mkdir(parents=True, exist_ok=True)
    test_target = project_root / "sample_repo" / "test_payment_service.py"
    command = [sys.executable, "-m", "pytest", str(test_target), "-q"]
    env = os.environ.copy()
    env.setdefault("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")

    try:
        completed = subprocess.run(
            command,
            cwd=project_root,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        report = {
            "command": command,
            "exit_code": completed.returncode,
            "failed": completed.returncode != 0,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "stack_trace": _extract_stack_trace(completed.stdout, completed.stderr),
            "stack_trace_excerpt": _extract_stack_trace_excerpt(completed.stdout, completed.stderr),
            "failing_tests": _extract_failing_tests(completed.stdout),
            "test_counts": _extract_test_counts(completed.stdout),
            "scenario_name": scenario_name,
            "failure_classification": failure_classification,
            "affected_component": affected_component,
            "recommended_patch_strategy": recommended_patch_strategy,
            "suspected_fault_category": suspected_fault_category,
            "candidate_patch_strategy": candidate_patch_strategy,
            "candidate_strategies": candidate_strategies or [],
            "confidence_label": confidence_label,
            "failing_assertion_summary": _extract_assertion_summary(completed.stdout) or failing_assertion_summary,
            "failure_shape": failure_shape,
        }
    except Exception as exc:  # pragma: no cover - defensive guard for local execution issues.
        report = {
            "command": command,
            "exit_code": 1,
            "failed": True,
            "stdout": "",
            "stderr": str(exc),
            "stack_trace": traceback.format_exc(),
            "stack_trace_excerpt": traceback.format_exc().splitlines()[-10:],
            "failing_tests": [],
            "test_counts": {"passed": None, "failed": None, "total": None},
            "scenario_name": scenario_name,
            "failure_classification": failure_classification,
            "affected_component": affected_component,
            "recommended_patch_strategy": recommended_patch_strategy,
            "suspected_fault_category": suspected_fault_category,
            "candidate_patch_strategy": candidate_patch_strategy,
            "candidate_strategies": candidate_strategies or [],
            "confidence_label": confidence_label,
            "failing_assertion_summary": failing_assertion_summary,
            "failure_shape": failure_shape,
        }

    report_path = outputs_dir / filename
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    report["report_path"] = str(report_path)
    return report


def _extract_stack_trace(stdout: str, stderr: str) -> str:
    combined = "\n".join(part for part in [stdout.strip(), stderr.strip()] if part)
    if "FAILURES" in combined or "Traceback" in combined:
        return combined
    return ""


def _extract_stack_trace_excerpt(stdout: str, stderr: str) -> list[str]:
    trace = _extract_stack_trace(stdout, stderr)
    if not trace:
        return []
    return trace.strip().splitlines()[:12]


def _extract_failing_tests(stdout: str) -> list[str]:
    return re.findall(r"FAILED\s+([^\s]+)", stdout)


def _extract_test_counts(stdout: str) -> dict[str, int | None]:
    passed_match = re.search(r"(\d+)\s+passed", stdout)
    failed_match = re.search(r"(\d+)\s+failed", stdout)
    passed = int(passed_match.group(1)) if passed_match else 0
    failed = int(failed_match.group(1)) if failed_match else 0
    total = passed + failed if (passed_match or failed_match) else None
    return {"passed": passed if passed_match else None, "failed": failed if failed_match else None, "total": total}


def _extract_assertion_summary(stdout: str) -> str:
    for line in stdout.splitlines():
        stripped = line.strip()
        if stripped.startswith("E       AssertionError") or stripped.startswith("E       assert"):
            return stripped.replace("E       ", "", 1)
    return ""
