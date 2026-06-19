from __future__ import annotations

import json
import shutil
from pathlib import Path

from core.history import MissionPersistence
from core.band_client import BandClientConfig
from core.policy_store import default_policy_config
from core.workflow import AegisSwarmWorkflow


def _copy_project(tmp_path: Path) -> Path:
    source = Path(__file__).resolve().parents[1]
    destination = tmp_path / "aegis-swarm-copy"
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    return destination


def test_successful_mission_writes_all_expected_artifacts(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(project_root).run("payment_idempotency_regression")
    assert result["final_decision"] == "APPROVED"
    assert result["decision_packet"]["approval_mode"] == "auto-approve-safe"
    assert result["decision_packet"]["operator_decision"] == "approved"
    assert result["decision_packet"]["ready_for_operator_review"] is False
    assert result["decision_packet"]["operator_action"] == "approved"
    assert result["decision_packet"]["band_transport_mode"] in {"local-simulation", "real-api"}
    assert isinstance(result["decision_packet"]["band_fallback_triggered"], bool)
    assert result["risk_gate_report"]["candidate_patch_strategy"]
    assert result["regression_report"]["candidate_patch_strategy"]
    assert result["regression_report"]["confidence_label"] == "high"
    assert Path(result["diagnostic_report_path"]).exists()
    assert Path(result["risk_gate_report_path"]).exists()
    assert Path(result["repair_report_path"]).exists()
    assert Path(result["strategy_evaluation_report_path"]).exists()
    assert Path(result["promotion_report_path"]).exists()
    assert Path(result["rollout_report_path"]).exists()
    assert Path(result["audit_report_path"]).exists()
    assert Path(result["decision_packet_path"]).exists()
    assert Path(result["replay_manifest_path"]).exists()
    assert Path(result["history_record_path"]).exists()
    assert result["decision_packet"]["successful_iteration"] == 1
    assert result["decision_packet"]["repair_outcome"] == "first_pass_recovery"
    assert result["repair_report"]["last_patch_strategy"]
    assert result["decision_packet"]["failure_shape"]
    assert result["decision_packet"]["winning_strategy"]
    assert result["decision_packet"]["fallback_used"] is False
    assert result["decision_packet"]["promotion_status"] == "promote_ready"
    assert result["decision_packet"]["rollout_status"] == "canary_ready"
    assert result["decision_packet"]["target_environment"] == "staging"
    assert result["decision_packet"]["release_risk_level"] in {"low", "medium", "high"}
    assert isinstance(result["decision_packet"]["release_risk_score"], int)
    assert result["strategy_evaluation_report"]["winning_strategy"] == result["decision_packet"]["winning_strategy"]


def test_risk_gate_block_then_retry_success(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    workflow = AegisSwarmWorkflow(project_root)
    original_review = workflow.risk_gate.review
    state = {"calls": 0}

    def flaky_review(*args, **kwargs):
        state["calls"] += 1
        if state["calls"] == 1:
            return {
                "approved": False,
                "report": {
                    "exit_code": 0,
                    "failed": False,
                    "stdout": ".......                                                                  [100%]\n7 passed in 0.00s\n",
                    "stderr": "",
                    "stack_trace": "",
                    "stack_trace_excerpt": [],
                    "failing_tests": [],
                    "test_counts": {"passed": 7, "failed": 0, "total": 7},
                    "report_path": str(project_root / "outputs" / "risk_gate_report.json"),
                },
                "blocking_reasons": ["Synthetic first-pass review block."],
                "message": workflow.risk_gate.say(
                    "@PatchEngineerAgent risk gate blocked promotion. Blocking reasons: Synthetic first-pass review block.",
                    mentions=["PatchEngineerAgent"],
                ),
                "status": "BLOCKED",
            }
        return original_review(*args, **kwargs)

    workflow.risk_gate.review = flaky_review
    result = workflow.run("payment_idempotency_regression")
    assert result["final_decision"] == "APPROVED"
    assert result["decision_packet"]["retry_count"] == 1
    assert result["decision_packet"]["final_approval"] is True
    assert result["decision_packet"]["successful_iteration"] == 2
    assert result["decision_packet"]["repair_outcome"] == "recovered_after_retry"
    assert len(result["decision_packet"]["repair_iterations"]) == 2
    assert result["decision_packet"]["fallback_used"] is True
    assert result["decision_packet"]["winning_strategy"] == result["strategy_evaluation_report"]["winning_strategy"]


def test_balanced_policy_escalates_recovered_mission_to_manual_review(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    workflow = AegisSwarmWorkflow(project_root, policy_profile="balanced-demo")
    original_review = workflow.risk_gate.review
    state = {"calls": 0}

    def flaky_review(*args, **kwargs):
        state["calls"] += 1
        if state["calls"] == 1:
            return {
                "approved": False,
                "report": {
                    "exit_code": 0,
                    "failed": False,
                    "stdout": ".......                                                                  [100%]\n7 passed in 0.00s\n",
                    "stderr": "",
                    "stack_trace": "",
                    "stack_trace_excerpt": [],
                    "failing_tests": [],
                    "test_counts": {"passed": 7, "failed": 0, "total": 7},
                    "report_path": str(project_root / "outputs" / "risk_gate_report.json"),
                    "scenario_name": "payment_idempotency_regression",
                    "failure_classification": "financial-integrity",
                    "affected_component": "payment replay path",
                    "recommended_patch_strategy": "Restore the existing transaction return path for reused idempotency keys.",
                    "suspected_fault_category": "duplicate-charge-protection",
                    "candidate_patch_strategy": "Restore the idempotency early-return so duplicate requests reuse the original transaction.",
                    "confidence_label": "high",
                    "failing_assertion_summary": "Duplicate payment requests created a new transaction id instead of reusing the original transaction.",
                },
                "blocking_reasons": ["Synthetic first-pass review block."],
                "message": workflow.risk_gate.say(
                    "@PatchEngineerAgent risk gate blocked promotion. Blocking reasons: Synthetic first-pass review block.",
                    mentions=["PatchEngineerAgent"],
                ),
                "status": "BLOCKED",
            }
        return original_review(*args, **kwargs)

    workflow.risk_gate.review = flaky_review
    result = workflow.run("payment_idempotency_regression")
    assert result["final_decision"] == "PENDING REVIEW"
    assert result["decision_packet"]["policy_profile"] == "balanced-demo"
    assert result["decision_packet"]["policy_outcome"] == "require_manual_review"
    assert result["decision_packet"]["resolved_approval_mode"] == "manual-review-required"
    assert result["decision_packet"]["ready_for_operator_review"] is True
    assert result["decision_packet"]["promotion_status"] == "hold_for_review"
    assert result["decision_packet"]["rollout_status"] == "hold_rollout"


def test_scenario_default_policy_escalates_financial_first_pass_to_manual_review(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(project_root, policy_profile="scenario-default").run("payment_idempotency_regression")
    assert result["final_decision"] == "PENDING REVIEW"
    assert result["decision_packet"]["policy_profile"] == "scenario-default"
    assert result["decision_packet"]["policy_outcome"] == "require_manual_review"
    assert result["decision_packet"]["resolved_approval_mode"] == "manual-review-required"
    assert result["decision_packet"]["scenario_recommended_policy_profile"] == "strict-review"
    assert result["decision_packet"]["promotion_status"] == "hold_for_review"
    assert result["decision_packet"]["rollout_status"] == "hold_rollout"


def test_scenario_default_policy_auto_approves_discount_first_pass(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(project_root, policy_profile="scenario-default").run("discount_logic_regression")
    assert result["final_decision"] == "APPROVED"
    assert result["decision_packet"]["policy_profile"] == "scenario-default"
    assert result["decision_packet"]["policy_outcome"] == "auto_approve"
    assert result["decision_packet"]["resolved_approval_mode"] == "auto-approve-safe"
    assert result["decision_packet"]["scenario_recommended_policy_profile"] == "balanced-demo"


def test_strict_review_holds_financial_integrity_first_pass_for_promotion(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(project_root, policy_profile="strict-review").run("payment_idempotency_regression")
    assert result["decision_packet"]["policy_profile"] == "strict-review"
    assert result["decision_packet"]["policy_outcome"] == "require_manual_review"
    assert result["decision_packet"]["promotion_status"] == "hold_for_review"
    assert result["decision_packet"]["rollout_status"] == "hold_rollout"
    assert result["decision_packet"]["release_risk_level"] in {"medium", "high"}


def test_custom_policy_config_can_disable_retry_review_escalation(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    policy_config = default_policy_config()
    policy_config["profiles"]["balanced-demo"]["require_manual_review_on_retry_recovery"] = False
    workflow = AegisSwarmWorkflow(project_root, policy_profile="balanced-demo", policy_config=policy_config)
    original_review = workflow.risk_gate.review
    state = {"calls": 0}

    def flaky_review(*args, **kwargs):
        state["calls"] += 1
        if state["calls"] == 1:
            return {
                "approved": False,
                "report": {
                    "exit_code": 0,
                    "failed": False,
                    "stdout": ".......                                                                  [100%]\n7 passed in 0.00s\n",
                    "stderr": "",
                    "stack_trace": "",
                    "stack_trace_excerpt": [],
                    "failing_tests": [],
                    "test_counts": {"passed": 7, "failed": 0, "total": 7},
                    "report_path": str(project_root / "outputs" / "risk_gate_report.json"),
                    "scenario_name": "payment_idempotency_regression",
                    "failure_classification": "financial-integrity",
                    "affected_component": "payment replay path",
                    "recommended_patch_strategy": "Restore the existing transaction return path for reused idempotency keys.",
                    "suspected_fault_category": "duplicate-charge-protection",
                    "candidate_patch_strategy": "Restore the idempotency early-return so duplicate requests reuse the original transaction.",
                    "confidence_label": "high",
                    "failing_assertion_summary": "Duplicate payment requests created a new transaction id instead of reusing the original transaction.",
                },
                "blocking_reasons": ["Synthetic first-pass review block."],
                "message": workflow.risk_gate.say(
                    "@PatchEngineerAgent risk gate blocked promotion. Blocking reasons: Synthetic first-pass review block.",
                    mentions=["PatchEngineerAgent"],
                ),
                "status": "BLOCKED",
            }
        return original_review(*args, **kwargs)

    workflow.risk_gate.review = flaky_review
    result = workflow.run("payment_idempotency_regression")
    assert result["final_decision"] == "APPROVED"
    assert result["decision_packet"]["policy_outcome"] == "auto_approve"
    assert result["decision_packet"]["policy_state"]["policy_rule_snapshot"]["profile_rules"]["require_manual_review_on_retry_recovery"] is False


def test_risk_gate_retry_exhausted_blocks_mission(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    workflow = AegisSwarmWorkflow(project_root)

    def blocked_review(*args, **kwargs):
        return {
            "approved": False,
            "report": {
                "exit_code": 0,
                "failed": False,
                "stdout": ".......                                                                  [100%]\n7 passed in 0.00s\n",
                "stderr": "",
                "stack_trace": "",
                "stack_trace_excerpt": [],
                "failing_tests": [],
                "test_counts": {"passed": 7, "failed": 0, "total": 7},
                "report_path": str(project_root / "outputs" / "risk_gate_report.json"),
            },
            "blocking_reasons": ["Synthetic persistent block."],
            "message": workflow.risk_gate.say(
                "@PatchEngineerAgent risk gate blocked promotion. Blocking reasons: Synthetic persistent block.",
                mentions=["PatchEngineerAgent"],
            ),
            "status": "BLOCKED",
        }

    workflow.risk_gate.review = blocked_review
    result = workflow.run("payment_idempotency_regression")
    assert result["final_decision"] == "REPAIR REQUIRED"
    assert result["decision_packet"]["retry_count"] == 1
    assert result["decision_packet"]["final_approval"] is False
    assert result["decision_packet"]["risk_gate_status"] == "BLOCKED"
    assert result["decision_packet"]["repair_outcome"] == "failed_after_max_iterations"
    assert result["decision_packet"]["promotion_status"] == "blocked"
    assert result["decision_packet"]["rollout_status"] == "hold_rollout"
    assert len(result["decision_packet"]["repair_iterations"]) == 2
    assert result["strategy_evaluation_report"]["repair_outcome"] == "failed_after_max_iterations"


def test_manual_review_can_approve_mission(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(
        project_root,
        approval_mode="manual-review-required",
        operator_decision="approve",
        operator_notes="Operator approved deterministic demo patch.",
        approved_by="qa-operator",
    ).run("discount_logic_regression")
    assert result["final_decision"] == "APPROVED"
    assert result["decision_packet"]["approval_mode"] == "manual-review-required"
    assert result["decision_packet"]["operator_decision"] == "approve"
    assert result["decision_packet"]["approved_by"] == "qa-operator"
    assert result["decision_packet"]["approval_state"] == "approved"
    assert result["decision_packet"]["promotion_status"] == "promote_ready"
    assert result["decision_packet"]["rollout_status"] == "canary_ready"


def test_manual_review_can_reject_mission(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(
        project_root,
        approval_mode="manual-review-required",
        operator_decision="reject",
        operator_notes="Operator rejected deterministic demo patch.",
        approved_by="qa-operator",
    ).run("discount_logic_regression")
    assert result["final_decision"] == "REJECTED"
    assert result["decision_packet"]["operator_decision"] == "reject"
    assert result["decision_packet"]["approval_gate_status"] == "REJECTED"
    assert result["decision_packet"]["approval_state"] == "rejected"
    assert result["decision_packet"]["promotion_status"] == "blocked"
    assert result["decision_packet"]["rollout_status"] == "hold_rollout"


def test_manual_review_pending_before_operator_action(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(
        project_root,
        approval_mode="manual-review-required",
        operator_decision="pending",
        operator_notes="Awaiting operator review.",
        approved_by="pending-operator",
        operator_display_name="Aegis Operator",
    ).run("discount_logic_regression")
    assert result["final_decision"] == "PENDING REVIEW"
    assert result["decision_packet"]["ready_for_operator_review"] is True
    assert result["decision_packet"]["approval_state"] == "pending_review"
    assert result["decision_packet"]["operator_decision"] == "pending"
    assert result["decision_packet"]["assigned_operator"] == "Aegis Operator"
    assert result["decision_packet"]["operator_action"] == "assigned"
    assert result["decision_packet"]["review_requested_at"]
    assert result["decision_packet"]["review_completed_at"] == ""


def test_real_band_config_without_network_keeps_mission_running(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(
        project_root,
        band_config=BandClientConfig(
            api_key="key",
            workspace_id="workspace-1",
            base_url="https://band.invalid/api/v1",
            dry_run=True,
        ),
    ).run("payment_idempotency_regression")
    assert result["band_mode"] == "Real Band API Mode"
    assert result["decision_packet"]["band_transport_status"] == "dry-run"
    assert result["decision_packet"]["band_transport"]["request_outcomes"]
    assert result["history_record"]["band_transport_outcome"] == "dry-run"
    assert result["replay_manifest"]["band_transport"]["outcome"] == "dry-run"


def test_invalid_real_band_config_uses_degraded_fallback_without_blocking_mission(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(
        project_root,
        band_config=BandClientConfig(
            api_key="key",
            workspace_id="workspace-1",
            base_url="band://bad-url",
            dry_run=False,
        ),
    ).run("discount_logic_regression")
    assert result["final_decision"] == "APPROVED"
    assert result["decision_packet"]["band_transport_status"] == "degraded-fallback"
    assert result["decision_packet"]["band_fallback_triggered"] is True
    assert result["decision_packet"]["band_transport"]["request_outcomes"][0]["status"] == "degraded-fallback"


def test_final_decision_packet_contains_required_v2_fields(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(project_root).run("discount_logic_regression")
    packet = result["decision_packet"]
    required_fields = {
        "mission_id",
        "rollback_plan",
        "timeline_events",
        "risk_gate_report_path",
        "total_mission_duration",
        "mission_metrics",
        "retry_history",
        "approval_mode",
        "approval_state",
        "ready_for_operator_review",
        "review_requested_at",
        "review_completed_at",
        "operator_decision",
        "approved_by",
        "approved_at",
        "assigned_operator",
        "acting_operator",
        "operator_display_name",
        "operator_action",
        "operator_action_reason",
        "operator_action_at",
        "operator_actions",
        "policy_profile",
        "policy_name",
        "policy_outcome",
        "resolved_approval_mode",
        "policy_reasons",
        "policy_state",
        "band_transport_status",
        "band_transport_mode",
        "band_transport_outcome",
        "band_fallback_triggered",
        "repair_iterations",
        "successful_iteration",
        "repair_outcome",
        "repair_confidence",
        "repair_report_path",
        "failure_shape",
        "winning_strategy",
        "fallback_used",
        "strategy_evaluation_report_path",
        "promotion_status",
        "promotion_recommendation",
        "promotion_reasons",
        "release_risk_score",
        "release_risk_level",
        "promotion_report_path",
        "target_environment",
        "rollout_profile",
        "rollout_status",
        "rollout_recommendation",
        "rollout_reasons",
        "rollout_stage_plan",
        "rollback_readiness",
        "rollout_report_path",
    }
    assert required_fields.issubset(packet.keys())


def test_mission_creates_history_directory_and_updates_index(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(project_root).run("discount_logic_regression")
    persistence = MissionPersistence(project_root)
    records = persistence.load_records()

    assert records
    assert records[0]["mission_id"] == result["mission_id"]
    mission_dir = project_root / "outputs" / "history" / result["mission_id"]
    assert mission_dir.exists()
    for expected_name in (
        "diagnostic_report.json",
        "risk_gate_report.json",
        "regression_report.json",
        "repair_report.json",
        "strategy_evaluation_report.json",
        "promotion_report.json",
        "rollout_report.json",
        "final_decision_packet.json",
        "audit_report.md",
        "replay_manifest.json",
        "mission_record.json",
    ):
        assert (mission_dir / expected_name).exists()


def test_loading_stored_mission_matches_live_summary(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    live_result = AegisSwarmWorkflow(project_root).run("inventory_negative_stock_regression")
    persistence = MissionPersistence(project_root)
    stored = persistence.load_mission_bundle(live_result["mission_id"])

    assert stored["decision_packet"]["mission_id"] == live_result["decision_packet"]["mission_id"]
    assert stored["decision_packet"]["approval_status"] == live_result["decision_packet"]["approval_status"]
    assert stored["decision_packet"]["risk_gate_status"] == live_result["decision_packet"]["risk_gate_status"]
    assert stored["decision_packet"]["approval_mode"] == live_result["decision_packet"]["approval_mode"]
    assert stored["decision_packet"]["approval_state"] == live_result["decision_packet"]["approval_state"]
    assert stored["decision_packet"]["repair_outcome"] == live_result["decision_packet"]["repair_outcome"]
    assert stored["decision_packet"]["policy_outcome"] == live_result["decision_packet"]["policy_outcome"]
    assert stored["decision_packet"]["failure_shape"] == live_result["decision_packet"]["failure_shape"]
    assert stored["decision_packet"]["winning_strategy"] == live_result["decision_packet"]["winning_strategy"]
    assert stored["decision_packet"]["fallback_used"] == live_result["decision_packet"]["fallback_used"]
    assert stored["decision_packet"]["promotion_status"] == live_result["decision_packet"]["promotion_status"]
    assert stored["decision_packet"]["release_risk_level"] == live_result["decision_packet"]["release_risk_level"]
    assert stored["decision_packet"]["rollout_status"] == live_result["decision_packet"]["rollout_status"]
    assert stored["decision_packet"]["target_environment"] == live_result["decision_packet"]["target_environment"]
    assert abs(stored["metrics"]["total_mission_duration_seconds"] - live_result["metrics"]["total_mission_duration_seconds"]) < 0.05


def test_pending_manual_review_can_be_persisted_to_approved(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    pending_result = AegisSwarmWorkflow(
        project_root,
        approval_mode="manual-review-required",
        operator_decision="pending",
        operator_notes="Awaiting operator review.",
        approved_by="pending-operator",
    ).run("payment_idempotency_regression")
    persistence = MissionPersistence(project_root)
    assigned = persistence.assign_manual_review(
        pending_result["mission_id"],
        assigned_operator="Queue Operator",
        acting_operator="Queue Operator",
        reason="Assigned from persistence update.",
    )
    assert assigned["decision_packet"]["assigned_operator"] == "Queue Operator"
    updated = persistence.update_manual_review(
        pending_result["mission_id"],
        operator_decision="approve",
        operator_notes="Approved from persistence update.",
        approved_by="queue-operator",
    )
    assert updated["decision_packet"]["approval_status"] == "APPROVED"
    assert updated["decision_packet"]["approval_state"] == "approved"
    assert updated["decision_packet"]["ready_for_operator_review"] is False


def test_replay_action_is_persisted_in_history_bundle(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    result = AegisSwarmWorkflow(project_root).run("discount_logic_regression")
    persistence = MissionPersistence(project_root)
    replayed = persistence.log_replay_action(
        result["mission_id"],
        acting_operator="replay-operator",
        reason="Operator replayed mission during triage.",
    )
    assert replayed["decision_packet"]["operator_action"] == "replayed"
    assert replayed["decision_packet"]["acting_operator"] == "replay-operator"
    assert replayed["decision_packet"]["operator_actions"][-1]["action_type"] == "replayed"
    assert replayed["transcript"][-1]["payload"]["operator_action"] == "replayed"


def test_example_output_artifacts_match_schema() -> None:
    root = Path(__file__).resolve().parents[1]
    packet = json.loads((root / "outputs" / "example_final_decision_packet.json").read_text(encoding="utf-8"))
    diagnostic = json.loads((root / "outputs" / "example_diagnostic_report.json").read_text(encoding="utf-8"))
    risk_gate = json.loads((root / "outputs" / "example_risk_gate_report.json").read_text(encoding="utf-8"))
    repair = json.loads((root / "outputs" / "example_repair_report.json").read_text(encoding="utf-8"))
    strategy = json.loads((root / "outputs" / "example_strategy_evaluation_report.json").read_text(encoding="utf-8"))
    promotion = json.loads((root / "outputs" / "example_promotion_report.json").read_text(encoding="utf-8"))
    rollout = json.loads((root / "outputs" / "example_rollout_report.json").read_text(encoding="utf-8"))
    assert {"mission_id", "risk_gate_status", "retry_count", "final_approval", "timeline_events", "approval_mode", "operator_decision", "assigned_operator", "acting_operator", "operator_display_name", "operator_action", "operator_action_reason", "operator_action_at", "operator_actions", "band_transport_status", "band_transport_mode", "band_transport_outcome", "band_fallback_triggered", "repair_iterations", "repair_outcome", "policy_profile", "policy_outcome", "resolved_approval_mode", "failure_shape", "winning_strategy", "fallback_used", "strategy_evaluation_report_path", "promotion_status", "promotion_recommendation", "promotion_reasons", "release_risk_score", "release_risk_level", "promotion_report_path", "target_environment", "rollout_profile", "rollout_status", "rollout_recommendation", "rollout_reasons", "rollout_stage_plan", "rollback_readiness", "rollout_report_path"}.issubset(packet)
    assert {"scenario_name", "failing_tests", "failure_classification", "affected_component", "recommended_patch_strategy", "suspected_fault_category", "candidate_patch_strategy", "candidate_strategies", "confidence_label", "failing_assertion_summary", "failure_shape"}.issubset(diagnostic)
    assert {"scenario_name", "failing_tests", "failure_classification", "affected_component", "recommended_patch_strategy", "candidate_patch_strategy", "confidence_label"}.issubset(risk_gate)
    assert {"mission_id", "total_iterations", "successful_iteration", "repair_outcome", "repair_confidence", "last_patch_strategy", "all_attempted_strategies", "iterations", "failure_shape", "winning_strategy", "fallback_used"}.issubset(repair)
    assert {"mission_id", "scenario_name", "failure_shape", "candidate_strategies", "iterations", "winning_strategy", "fallback_used", "repair_outcome"}.issubset(strategy)
    assert {"mission_id", "scenario_name", "promotion_status", "promotion_recommendation", "release_risk_score", "release_risk_level", "promotion_reasons", "rollback_plan", "changed_files", "winning_strategy", "failure_shape", "fallback_used", "successful_iteration", "approval_state", "operator_decision"}.issubset(promotion)
    assert {"mission_id", "scenario_name", "target_environment", "rollout_profile", "rollout_status", "rollout_recommendation", "rollout_reasons", "rollout_stage_plan", "rollback_readiness", "rollback_plan", "changed_files", "winning_strategy", "failure_shape", "fallback_used", "successful_iteration", "approval_state", "operator_decision"}.issubset(rollout)
