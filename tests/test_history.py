from __future__ import annotations

import json
from pathlib import Path

from core.history import compare_history_records, compare_mission_postures, compare_routing_checkpoints, derive_attempted_strategy_summary, derive_checkpoint_agent, derive_checkpoint_summary, derive_failure_shape, derive_fallback_used, derive_last_patch_strategy, derive_queue_status, derive_routing_checkpoint, derive_routing_lane, diff_policy_rule_snapshots, explain_mission_differences, explain_single_mission, filter_history_records, find_related_mission, summarize_history, summarize_mission_posture, summarize_queue, summarize_related_missions


def _sample_records() -> list[dict[str, object]]:
    return [
        {
            "history_schema_version": "4.0",
            "mission_id": "mission-a",
            "scenario": "payment_idempotency_regression",
            "started_at": "2026-06-13 10:00:00 UTC",
            "ended_at": "2026-06-13 10:00:10 UTC",
            "band_mode": "Local Band Simulation Mode",
            "band_transport_status": "local-simulation",
            "room_closure_status": "closed",
            "room_id": "room-a",
            "branch_name": "aegis/mission-a",
            "final_status": "APPROVED",
            "risk_gate_status": "APPROVED",
            "approval_mode": "auto-approve-safe",
            "policy_profile": "disabled",
            "policy_name": "disabled-pass-through",
            "policy_outcome": "passthrough",
            "resolved_approval_mode": "auto-approve-safe",
            "approval_state": "approved",
            "ready_for_operator_review": False,
            "review_requested_at": "",
            "review_completed_at": "2026-06-13 10:00:08 UTC",
            "operator_decision": "approved",
            "operator_notes": "Auto-approved",
            "approved_by": "system:auto-approve",
            "approved_at": "2026-06-13 10:00:08 UTC",
            "assigned_operator": "system:auto-approve",
            "acting_operator": "system:auto-approve",
            "operator_display_name": "system:auto-approve",
            "operator_action": "approved",
            "operator_action_reason": "Auto-approved",
            "operator_action_at": "2026-06-13 10:00:08 UTC",
            "retry_count": 0,
            "total_iterations": 1,
            "successful_iteration": 1,
            "repair_outcome": "first_pass_recovery",
            "repair_confidence": "high",
            "failure_shape": "duplicate-charge-protection:transaction-identity-mismatch",
            "winning_strategy": "Restore the idempotency early-return so duplicate requests reuse the original transaction.",
            "fallback_used": False,
            "promotion_status": "promote_ready",
            "promotion_recommendation": "Release is ready for promotion under the deterministic safety policy.",
            "release_risk_score": 18,
            "release_risk_level": "low",
            "rollout_status": "canary_ready",
            "rollout_profile": "balanced-rollout",
            "target_environment": "staging",
            "rollout_recommendation": "Mission is ready for deterministic canary rollout simulation.",
            "rollback_readiness": "Ready for rollback simulation: Revert the sabotage commit or redeploy the last known-good payment replay guard.",
            "last_patch_strategy": "Restore the idempotency early-return so duplicate requests reuse the original transaction.",
            "all_attempted_strategies": ["Restore the idempotency early-return so duplicate requests reuse the original transaction."],
            "time_to_detect": 0.3,
            "time_to_patch": 0.5,
            "total_duration": 1.2,
            "band_transport_mode": "local-simulation",
            "band_transport_outcome": "local-simulation",
            "band_fallback_triggered": False,
            "artifact_paths": {"final_decision_packet_path": "outputs/history/mission-a/final_decision_packet.json"},
        },
        {
            "history_schema_version": "4.0",
            "mission_id": "mission-b",
            "scenario": "discount_logic_regression",
            "started_at": "2026-06-13 11:00:00 UTC",
            "ended_at": "2026-06-13 11:00:20 UTC",
            "band_mode": "Local Band Simulation Mode",
            "band_transport_status": "local-simulation",
            "room_closure_status": "closed",
            "room_id": "room-b",
            "branch_name": "aegis/mission-b",
            "final_status": "REPAIR REQUIRED",
            "risk_gate_status": "BLOCKED",
            "approval_mode": "manual-review-required",
            "policy_profile": "balanced-demo",
            "policy_name": "balanced-demo-review-escalation",
            "policy_outcome": "require_manual_review",
            "resolved_approval_mode": "manual-review-required",
            "approval_state": "rejected",
            "ready_for_operator_review": False,
            "review_requested_at": "2026-06-13 11:00:15 UTC",
            "review_completed_at": "2026-06-13 11:00:18 UTC",
            "operator_decision": "reject",
            "operator_notes": "Operator rejected patch.",
            "approved_by": "demo-operator",
            "approved_at": "2026-06-13 11:00:18 UTC",
            "assigned_operator": "demo-operator",
            "acting_operator": "demo-operator",
            "operator_display_name": "demo-operator",
            "operator_action": "rejected",
            "operator_action_reason": "Operator rejected patch.",
            "operator_action_at": "2026-06-13 11:00:18 UTC",
            "retry_count": 1,
            "total_iterations": 2,
            "successful_iteration": None,
            "repair_outcome": "failed_after_max_iterations",
            "repair_confidence": "high",
            "failure_shape": "discount-formula-drift:loyalty-discount-mismatch",
            "winning_strategy": "Restore the approved loyalty discount multiplier for eligible orders.",
            "fallback_used": True,
            "promotion_status": "blocked",
            "promotion_recommendation": "Block release and require corrective action before promotion.",
            "release_risk_score": 92,
            "release_risk_level": "high",
            "rollout_status": "hold_rollout",
            "rollout_profile": "strict-rollout",
            "target_environment": "staging",
            "rollout_recommendation": "Hold rollout and require operator release review before simulated deployment.",
            "rollback_readiness": "Immediate rollback hold: Revert the pricing commit or re-enable the last verified loyalty discount calculation.",
            "last_patch_strategy": "Restore the approved loyalty discount multiplier for eligible orders.",
            "all_attempted_strategies": [
                "Restore the approved loyalty discount multiplier for eligible orders.",
                "Reapply the loyalty discount branch without changing unrelated pricing rules.",
            ],
            "time_to_detect": 0.4,
            "time_to_patch": 0.7,
            "total_duration": 2.0,
            "band_transport_mode": "local-simulation",
            "band_transport_outcome": "local-simulation",
            "band_fallback_triggered": False,
            "artifact_paths": {"final_decision_packet_path": "outputs/history/mission-b/final_decision_packet.json"},
        },
    ]


def test_filter_history_records_supports_multiple_dimensions() -> None:
    records = _sample_records()
    filtered = filter_history_records(
        records,
        scenario="discount_logic_regression",
        final_status="REPAIR REQUIRED",
        band_mode="Local Band Simulation Mode",
        band_transport_mode="local-simulation",
        risk_gate_status="BLOCKED",
        approval_mode="manual-review-required",
        operator_decision="reject",
        operator_action="rejected",
        assigned_operator="demo-operator",
        routing_lane="operator rejection",
        checkpoint_phase="risk gate",
        repair_outcome="failed_after_max_iterations",
        winning_strategy="Restore the approved loyalty discount multiplier for eligible orders.",
    )
    assert [record["mission_id"] for record in filtered] == ["mission-b"]


def test_derive_queue_status_supports_pending_and_terminal_states() -> None:
    pending = {
        **_sample_records()[0],
        "approval_state": "pending_review",
        "ready_for_operator_review": True,
        "operator_decision": "pending",
        "final_status": "PENDING REVIEW",
        "assigned_operator": "",
    }
    assigned = {**pending, "assigned_operator": "Aegis Operator"}
    assert derive_queue_status(pending) == "pending_assignment"
    assert derive_queue_status(assigned) == "assigned_for_review"
    assert derive_queue_status(_sample_records()[0]) == "approved"
    assert derive_queue_status(_sample_records()[1]) == "rejected"


def test_filter_history_records_supports_transport_outcome_and_operator_action() -> None:
    records = _sample_records()
    records[0]["band_transport_outcome"] = "connected"
    records[1]["band_transport_outcome"] = "degraded-fallback"
    filtered = filter_history_records(
        records,
        operator_action="approved",
        band_transport_outcome="connected",
    )
    assert [record["mission_id"] for record in filtered] == ["mission-a"]


def test_derive_checkpoint_summary_returns_normalized_summary_text() -> None:
    assert derive_checkpoint_summary(_sample_records()[0]) == "Approval gate kept the mission autonomous."
    assert derive_checkpoint_summary(_sample_records()[1]) == "Risk gate forced another repair path."


def test_derive_checkpoint_agent_returns_decisive_agent() -> None:
    assert derive_checkpoint_agent(_sample_records()[0]) == "ApprovalGateAgent"
    assert derive_checkpoint_agent(_sample_records()[1]) == "RiskGateAgent"


def test_derive_repair_strategy_helpers_return_strategy_metadata() -> None:
    assert derive_last_patch_strategy(_sample_records()[0]).startswith("Restore the idempotency early-return")
    assert "approved loyalty discount multiplier" in derive_attempted_strategy_summary(_sample_records()[1])
    assert derive_failure_shape(_sample_records()[0]) == "duplicate-charge-protection:transaction-identity-mismatch"
    assert derive_fallback_used(_sample_records()[1]) is True


def test_derive_routing_lane_distinguishes_autonomous_retry_and_manual_paths() -> None:
    autonomous = _sample_records()[0]
    retried = {**_sample_records()[0], "retry_count": 1, "total_iterations": 2, "successful_iteration": 2}
    pending = {
        **_sample_records()[1],
        "approval_state": "pending_review",
        "ready_for_operator_review": True,
        "operator_decision": "pending",
        "final_status": "PENDING REVIEW",
    }
    assert derive_routing_lane(autonomous) == "autonomous path"
    assert derive_routing_lane(retried) == "recovered after retry"
    assert derive_routing_lane(pending) == "approval escalation"
    assert derive_routing_lane(_sample_records()[1]) == "operator rejection"


def test_compare_history_records_returns_expected_fields() -> None:
    left, right = _sample_records()
    comparison = compare_history_records(left, right)
    assert set(comparison) == {
        "Scenario",
        "Final status",
        "Routing lane",
        "Policy outcome",
        "Retry count",
        "Total iterations",
        "Successful iteration",
        "Repair outcome",
        "Repair confidence",
        "Failure shape",
        "Fallback used",
        "Winning patch strategy",
        "Attempted strategies",
        "Time to detect (s)",
        "Time to patch (s)",
        "Risk decision",
        "Approval mode",
        "Operator decision",
        "Approval state",
        "Promotion status",
        "Release risk level",
        "Release risk score",
        "Promotion recommendation",
        "Rollout status",
        "Target environment",
        "Rollout profile",
        "Rollback readiness",
        "Room closure",
    }


def test_explain_mission_differences_returns_key_policy_and_repair_deltas() -> None:
    left, right = _sample_records()
    differences = explain_mission_differences(left, right)
    categories = {item["category"] for item in differences}
    assert {"Policy", "Repair", "Promotion", "Rollout", "Operator", "Outcome"}.issubset(categories)
    summaries = {item["summary"] for item in differences}
    assert "Failure shape changed." in summaries
    assert "Fallback usage diverged." in summaries
    assert "Winning patch strategy changed." in summaries
    assert "Attempted strategy chain diverged." in summaries


def test_explain_single_mission_summarizes_policy_repair_and_timeline() -> None:
    record = _sample_records()[1]
    packet = {
        "policy_outcome": "require_manual_review",
        "policy_reasons": ["Patch only stabilized after retry, so manual review is required."],
        "repair_outcome": "recovered_after_retry",
        "total_iterations": 2,
        "successful_iteration": 2,
        "approval_state": "pending_review",
        "operator_decision": "pending",
    }
    explanations = explain_single_mission(record, packet)
    categories = {item["category"] for item in explanations}
    assert {"Policy", "Repair", "Approval", "Timeline"}.issubset(categories)


def test_derive_routing_checkpoint_prefers_risk_gate_for_retry_recovery() -> None:
    record = _sample_records()[0]
    packet = {
        "risk_gate_status": "APPROVED",
        "policy_outcome": "auto_approve",
        "resolved_approval_mode": "auto-approve-safe",
        "approval_state": "approved",
        "operator_decision": "approved",
        "total_iterations": 2,
        "successful_iteration": 2,
        "retry_count": 1,
        "blocking_reasons": [],
        "policy_reasons": [],
    }
    timeline_events = [
        {
            "timestamp": "2026-06-13 10:00:05 UTC",
            "phase": "risk_gate",
            "agent": "RiskGateAgent",
            "detail": "Reviewing patch safety and rollback readiness.",
        }
    ]
    checkpoint = derive_routing_checkpoint(record, packet, timeline_events)
    assert checkpoint["phase"] == "risk gate"
    assert checkpoint["agent"] == "RiskGateAgent"
    assert "iteration 2" in checkpoint["detail"]


def test_derive_routing_checkpoint_prefers_approval_gate_for_manual_review() -> None:
    record = {
        **_sample_records()[1],
        "approval_state": "pending_review",
        "ready_for_operator_review": True,
        "final_status": "PENDING REVIEW",
    }
    packet = {
        "risk_gate_status": "APPROVED",
        "policy_outcome": "require_manual_review",
        "resolved_approval_mode": "manual-review-required",
        "approval_state": "pending_review",
        "operator_decision": "pending",
        "total_iterations": 1,
        "successful_iteration": 1,
        "retry_count": 0,
        "blocking_reasons": [],
        "policy_reasons": ["Patch only stabilized after retry, so manual review is required."],
    }
    timeline_events = [
        {
            "timestamp": "2026-06-13 11:00:15 UTC",
            "phase": "approval gate",
            "agent": "ApprovalGateAgent",
            "detail": "Collecting deterministic operator approval.",
        }
    ]
    checkpoint = derive_routing_checkpoint(record, packet, timeline_events)
    assert checkpoint["phase"] == "approval gate"
    assert checkpoint["agent"] == "ApprovalGateAgent"
    assert "manual review" in checkpoint["detail"].lower()


def test_compare_routing_checkpoints_returns_phase_agent_and_timestamp_rows() -> None:
    left_record = _sample_records()[0]
    right_record = {
        **_sample_records()[1],
        "approval_state": "pending_review",
        "ready_for_operator_review": True,
        "operator_decision": "pending",
        "final_status": "PENDING REVIEW",
    }
    left_packet = {
        "risk_gate_status": "APPROVED",
        "policy_outcome": "auto_approve",
        "resolved_approval_mode": "auto-approve-safe",
        "approval_state": "approved",
        "operator_decision": "approved",
        "total_iterations": 1,
        "successful_iteration": 1,
        "retry_count": 0,
        "blocking_reasons": [],
        "policy_reasons": [],
    }
    right_packet = {
        "risk_gate_status": "APPROVED",
        "policy_outcome": "require_manual_review",
        "resolved_approval_mode": "manual-review-required",
        "approval_state": "pending_review",
        "operator_decision": "pending",
        "total_iterations": 1,
        "successful_iteration": 1,
        "retry_count": 0,
        "blocking_reasons": [],
        "policy_reasons": ["Patch only stabilized after retry, so manual review is required."],
    }
    left_timeline = [
        {
            "timestamp": "2026-06-13 10:00:06 UTC",
            "phase": "approval gate",
            "agent": "ApprovalGateAgent",
            "detail": "Collecting deterministic operator approval.",
        }
    ]
    right_timeline = [
        {
            "timestamp": "2026-06-13 11:00:15 UTC",
            "phase": "approval gate",
            "agent": "ApprovalGateAgent",
            "detail": "Collecting deterministic operator approval.",
        }
    ]
    rows = compare_routing_checkpoints(
        left_record,
        left_packet,
        left_timeline,
        right_record,
        right_packet,
        right_timeline,
    )
    assert rows == [
        {"field": "Routing lane", "left": "autonomous path", "right": "approval escalation"},
        {"field": "Decisive phase", "left": "approval gate", "right": "approval gate"},
        {
            "field": "Checkpoint summary",
            "left": "Approval gate kept the mission autonomous.",
            "right": "Approval gate escalated the mission to an operator.",
        },
        {
            "field": "Checkpoint detail",
            "left": "The resolved approval mode stayed 'auto-approve-safe', so the mission advanced without operator intervention. Evidence: ApprovalGateAgent recorded the checkpoint at 2026-06-13 10:00:06 UTC with 'Collecting deterministic operator approval.'.",
            "right": "Patch only stabilized after retry, so manual review is required. Assigned operator: demo-operator. Evidence: ApprovalGateAgent recorded the checkpoint at 2026-06-13 11:00:15 UTC with 'Collecting deterministic operator approval.'.",
        },
        {"field": "Checkpoint agent", "left": "ApprovalGateAgent", "right": "ApprovalGateAgent"},
        {"field": "Checkpoint timestamp", "left": "2026-06-13 10:00:06 UTC", "right": "2026-06-13 11:00:15 UTC"},
    ]


def test_summarize_mission_posture_returns_normalized_status_fields() -> None:
    record = {
        **_sample_records()[1],
        "approval_state": "pending_review",
        "ready_for_operator_review": True,
        "operator_decision": "pending",
        "final_status": "PENDING REVIEW",
    }
    packet = {
        "risk_gate_status": "APPROVED",
        "policy_outcome": "require_manual_review",
        "resolved_approval_mode": "manual-review-required",
        "approval_state": "pending_review",
        "operator_decision": "pending",
        "repair_outcome": "recovered_after_retry",
        "total_iterations": 2,
        "successful_iteration": 2,
        "retry_count": 1,
        "blocking_reasons": [],
        "policy_reasons": ["Patch only stabilized after retry, so manual review is required."],
    }
    timeline_events = [
        {
            "timestamp": "2026-06-13 11:00:15 UTC",
            "phase": "approval gate",
            "agent": "ApprovalGateAgent",
            "detail": "Collecting deterministic operator approval.",
        }
    ]
    posture = summarize_mission_posture(record, packet, timeline_events)
    assert posture == {
        "queue_status": "assigned_for_review",
        "routing_lane": "approval escalation",
        "repair_outcome": "recovered_after_retry",
        "policy_outcome": "require_manual_review",
        "approval_state": "pending_review",
        "resolved_approval_mode": "manual-review-required",
        "promotion_status": "blocked",
        "release_risk_level": "high",
        "rollout_status": "hold_rollout",
        "target_environment": "staging",
        "rollout_profile": "strict-rollout",
        "checkpoint_phase": "risk gate",
        "checkpoint_summary": "Risk gate triggered recovery after the first pass.",
        "checkpoint_agent": "RiskGateAgent",
    }


def test_compare_mission_postures_returns_normalized_compare_rows() -> None:
    left_record = _sample_records()[0]
    right_record = {
        **_sample_records()[1],
        "approval_state": "pending_review",
        "ready_for_operator_review": True,
        "operator_decision": "pending",
        "final_status": "PENDING REVIEW",
    }
    left_packet = {
        "risk_gate_status": "APPROVED",
        "policy_outcome": "auto_approve",
        "resolved_approval_mode": "auto-approve-safe",
        "approval_state": "approved",
        "operator_decision": "approved",
        "repair_outcome": "first_pass_recovery",
        "total_iterations": 1,
        "successful_iteration": 1,
        "retry_count": 0,
        "blocking_reasons": [],
        "policy_reasons": [],
    }
    right_packet = {
        "risk_gate_status": "APPROVED",
        "policy_outcome": "require_manual_review",
        "resolved_approval_mode": "manual-review-required",
        "approval_state": "pending_review",
        "operator_decision": "pending",
        "repair_outcome": "recovered_after_retry",
        "total_iterations": 2,
        "successful_iteration": 2,
        "retry_count": 1,
        "blocking_reasons": [],
        "policy_reasons": ["Patch only stabilized after retry, so manual review is required."],
    }
    rows = compare_mission_postures(
        left_record,
        left_packet,
        [
            {
                "timestamp": "2026-06-13 10:00:06 UTC",
                "phase": "approval gate",
                "agent": "ApprovalGateAgent",
                "detail": "Collecting deterministic operator approval.",
            }
        ],
        right_record,
        right_packet,
        [
            {
                "timestamp": "2026-06-13 11:00:15 UTC",
                "phase": "approval gate",
                "agent": "ApprovalGateAgent",
                "detail": "Collecting deterministic operator approval.",
            }
        ],
    )
    assert rows == [
        {"field": "Queue status", "left": "approved", "right": "assigned_for_review"},
        {"field": "Routing lane", "left": "autonomous path", "right": "approval escalation"},
        {"field": "Approval mode", "left": "auto-approve-safe", "right": "manual-review-required"},
        {"field": "Approval state", "left": "approved", "right": "pending_review"},
        {"field": "Promotion status", "left": "promote_ready", "right": "blocked"},
        {"field": "Release risk level", "left": "low", "right": "high"},
        {"field": "Rollout status", "left": "canary_ready", "right": "hold_rollout"},
        {"field": "Target environment", "left": "staging", "right": "staging"},
        {"field": "Rollout profile", "left": "balanced-rollout", "right": "strict-rollout"},
        {"field": "Release risk score", "left": "18", "right": "92"},
        {"field": "Repair outcome", "left": "first_pass_recovery", "right": "recovered_after_retry"},
        {"field": "Failure shape", "left": "duplicate-charge-protection:transaction-identity-mismatch", "right": "discount-formula-drift:loyalty-discount-mismatch"},
        {"field": "Fallback used", "left": "False", "right": "True"},
        {"field": "Successful iteration", "left": "1", "right": "n/a"},
        {
            "field": "Winning patch strategy",
            "left": "Restore the idempotency early-return so duplicate requests reuse the original transaction.",
            "right": "Restore the approved loyalty discount multiplier for eligible orders.",
        },
        {"field": "Checkpoint phase", "left": "approval gate", "right": "risk gate"},
        {
            "field": "Checkpoint summary",
            "left": "Approval gate kept the mission autonomous.",
            "right": "Risk gate triggered recovery after the first pass.",
        },
        {"field": "Checkpoint agent", "left": "ApprovalGateAgent", "right": "RiskGateAgent"},
    ]


def test_diff_policy_rule_snapshots_returns_changed_rules() -> None:
    left_packet = {
        "policy_state": {
            "policy_rule_snapshot": {
                "profile_rules": {"require_manual_review_on_retry_recovery": True},
                "scenario_override": {"auto_approve_on_first_pass": False},
            }
        }
    }
    right_packet = {
        "policy_state": {
            "policy_rule_snapshot": {
                "profile_rules": {"require_manual_review_on_retry_recovery": False},
                "scenario_override": {"auto_approve_on_first_pass": True},
            }
        }
    }
    rows = diff_policy_rule_snapshots(left_packet, right_packet)
    assert rows == [
        {
            "scope": "profile_rules",
            "rule": "require_manual_review_on_retry_recovery",
            "left": "True",
            "right": "False",
        },
        {
            "scope": "scenario_override",
            "rule": "auto_approve_on_first_pass",
            "left": "False",
            "right": "True",
        },
    ]


def test_find_related_mission_returns_latest_same_scenario_match() -> None:
    base = _sample_records()[0]
    related = {
        **base,
        "mission_id": "mission-c",
        "final_status": "REJECTED",
        "approval_state": "rejected",
        "operator_decision": "reject",
    }
    records = [base, related]
    assert find_related_mission(
        records,
        mission_id="mission-a",
        scenario="payment_idempotency_regression",
        allowed_queue_statuses={"rejected"},
    ) == related


def test_summarize_related_missions_returns_approved_and_rejected_rows() -> None:
    base = _sample_records()[0]
    rejected = {
        **base,
        "mission_id": "mission-c",
        "final_status": "REJECTED",
        "approval_state": "rejected",
        "operator_decision": "reject",
    }
    records = [base, rejected]
    rows = summarize_related_missions(
        records,
        mission_id="mission-a",
        scenario="payment_idempotency_regression",
    )
    assert rows == [
        {
            "target": "Last approved same scenario",
            "mission_id": "none",
            "queue_status": "n/a",
            "routing_lane": "n/a",
            "promotion_status": "n/a",
            "repair_outcome": "n/a",
            "successful_iteration": "n/a",
            "failure_shape": "n/a",
            "fallback_used": "n/a",
            "winning_patch_strategy": "n/a",
            "checkpoint_phase": "n/a",
            "checkpoint_summary": "n/a",
        },
        {
            "target": "Last blocked/rejected same scenario",
            "mission_id": "mission-c",
            "queue_status": "rejected",
            "routing_lane": "operator rejection",
            "promotion_status": "promote_ready",
            "repair_outcome": "first_pass_recovery",
            "successful_iteration": "1",
            "failure_shape": "duplicate-charge-protection:transaction-identity-mismatch",
            "fallback_used": "False",
            "winning_patch_strategy": "Restore the idempotency early-return so duplicate requests reuse the original transaction.",
            "checkpoint_phase": "approval gate",
            "checkpoint_summary": "Approval gate rejected the mission.",
        },
    ]


def test_history_summary_aggregates_metrics() -> None:
    summary = summarize_history(_sample_records())
    assert summary["total_missions"] == 2
    assert summary["approval_rate"] == 50.0
    assert summary["first_pass_recovery_rate"] == 50.0
    assert summary["failed_after_max_iterations_rate"] == 50.0
    assert summary["promotion_ready_rate"] == 50.0
    assert summary["hold_for_review_rate"] == 0.0
    assert summary["blocked_for_promotion_rate"] == 50.0
    assert summary["average_release_risk_score"] == 55.0
    assert summary["canary_ready_rate"] == 50.0
    assert summary["staged_rollout_rate"] == 0.0
    assert summary["hold_rollout_rate"] == 50.0
    assert summary["environment_counts"]["staging"] == 2
    assert summary["routing_lanes"]["autonomous path"] == 1
    assert summary["routing_lanes"]["operator rejection"] == 1
    assert summary["routing_lane_rates"]["autonomous path"] == 50.0
    assert summary["routing_lane_rates"]["operator rejection"] == 50.0
    assert summary["checkpoint_phases"]["approval gate"] == 1
    assert summary["checkpoint_phases"]["risk gate"] == 1
    assert summary["checkpoint_phase_rates"]["approval gate"] == 50.0
    assert summary["checkpoint_phase_rates"]["risk gate"] == 50.0
    assert summary["fallback_used_rate"] == 50.0
    assert summary["failure_shape_summary"]["duplicate-charge-protection:transaction-identity-mismatch"]["missions"] == 1
    assert summary["failure_shape_summary"]["discount-formula-drift:loyalty-discount-mismatch"]["failed_rate"] == 100.0
    assert summary["strategy_summary"]["Restore the idempotency early-return so duplicate requests reuse the original transaction."]["missions"] == 1
    assert summary["strategy_summary"]["Restore the idempotency early-return so duplicate requests reuse the original transaction."]["first_pass_rate"] == 100.0
    assert summary["strategy_summary"]["Restore the approved loyalty discount multiplier for eligible orders."]["failed_rate"] == 100.0
    assert summary["per_scenario"]["payment_idempotency_regression"]["approved"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["first_pass"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["routing_lanes"]["autonomous path"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["routing_lane_rates"]["autonomous path"] == 100.0
    assert summary["per_scenario"]["payment_idempotency_regression"]["checkpoint_phases"]["approval gate"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["checkpoint_phase_rates"]["approval gate"] == 100.0
    assert summary["per_scenario"]["payment_idempotency_regression"]["fallback_used_rate"] == 0.0
    assert summary["per_scenario"]["payment_idempotency_regression"]["promotion_status_counts"]["promote_ready"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["promotion_status_rates"]["promote_ready"] == 100.0
    assert summary["per_scenario"]["payment_idempotency_regression"]["rollout_status_counts"]["canary_ready"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["failure_shape_summary"]["duplicate-charge-protection:transaction-identity-mismatch"]["first_pass"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["strategy_summary"]["Restore the idempotency early-return so duplicate requests reuse the original transaction."]["first_pass"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["blocked"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["failed"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["routing_lanes"]["operator rejection"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["routing_lane_rates"]["operator rejection"] == 100.0
    assert summary["per_scenario"]["discount_logic_regression"]["checkpoint_phases"]["risk gate"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["checkpoint_phase_rates"]["risk gate"] == 100.0
    assert summary["per_scenario"]["discount_logic_regression"]["fallback_used_rate"] == 100.0
    assert summary["per_scenario"]["discount_logic_regression"]["promotion_status_counts"]["blocked"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["promotion_status_rates"]["blocked"] == 100.0
    assert summary["per_scenario"]["discount_logic_regression"]["rollout_status_counts"]["hold_rollout"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["failure_shape_summary"]["discount-formula-drift:loyalty-discount-mismatch"]["failed"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["strategy_summary"]["Restore the approved loyalty discount multiplier for eligible orders."]["failed"] == 1


def test_queue_summary_aggregates_status_and_routing_counts() -> None:
    summary = summarize_queue(_sample_records())
    assert summary["total"] == 2
    assert summary["queue_status_counts"]["approved"] == 1
    assert summary["queue_status_counts"]["rejected"] == 1
    assert summary["routing_lane_counts"]["autonomous path"] == 1
    assert summary["routing_lane_counts"]["operator rejection"] == 1
    assert summary["checkpoint_phase_counts"]["approval gate"] == 1
    assert summary["checkpoint_phase_counts"]["risk gate"] == 1
    assert summary["checkpoint_agent_counts"]["ApprovalGateAgent"] == 1
    assert summary["checkpoint_agent_counts"]["RiskGateAgent"] == 1
    assert summary["repair_outcome_counts"]["first_pass_recovery"] == 1
    assert summary["repair_outcome_counts"]["failed_after_max_iterations"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["total"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["queue_status_counts"]["approved"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["routing_lane_counts"]["autonomous path"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["checkpoint_phase_counts"]["approval gate"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["checkpoint_agent_counts"]["ApprovalGateAgent"] == 1
    assert summary["per_scenario"]["payment_idempotency_regression"]["repair_outcome_counts"]["first_pass_recovery"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["total"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["queue_status_counts"]["rejected"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["routing_lane_counts"]["operator rejection"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["checkpoint_phase_counts"]["risk gate"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["checkpoint_agent_counts"]["RiskGateAgent"] == 1
    assert summary["per_scenario"]["discount_logic_regression"]["repair_outcome_counts"]["failed_after_max_iterations"] == 1


def test_example_history_artifacts_match_current_schema() -> None:
    root = Path(__file__).resolve().parents[1]
    index = json.loads((root / "outputs" / "history" / "mission_index.json").read_text(encoding="utf-8"))
    assert index
    first = index[0]
    assert {
        "history_schema_version",
        "mission_id",
        "scenario",
        "band_mode",
        "band_transport_status",
        "room_closure_status",
        "final_status",
        "risk_gate_status",
        "approval_state",
        "ready_for_operator_review",
        "review_requested_at",
        "review_completed_at",
        "approval_mode",
        "policy_profile",
        "policy_name",
        "policy_outcome",
        "resolved_approval_mode",
        "operator_decision",
        "assigned_operator",
        "acting_operator",
        "operator_display_name",
        "operator_action",
        "operator_action_reason",
        "operator_action_at",
        "promotion_status",
        "promotion_recommendation",
        "release_risk_score",
        "release_risk_level",
        "rollout_status",
        "rollout_profile",
        "target_environment",
        "rollout_recommendation",
        "rollback_readiness",
        "band_transport_mode",
        "band_transport_outcome",
        "band_fallback_triggered",
        "artifact_paths",
    }.issubset(first)

    record_path = root / first["artifact_paths"]["history_record_path"]
    replay_path = root / first["artifact_paths"]["replay_manifest_path"]
    record = json.loads(record_path.read_text(encoding="utf-8"))
    replay = json.loads(replay_path.read_text(encoding="utf-8"))

    assert set(record) == {
        "history_schema_version",
        "mission_id",
        "scenario",
        "started_at",
        "ended_at",
        "band_mode",
        "band_transport_status",
        "room_closure_status",
        "room_id",
        "branch_name",
        "final_status",
        "risk_gate_status",
        "approval_state",
        "ready_for_operator_review",
        "review_requested_at",
        "review_completed_at",
        "approval_mode",
        "policy_profile",
        "policy_name",
        "policy_outcome",
        "resolved_approval_mode",
        "operator_decision",
        "operator_notes",
        "approved_by",
        "approved_at",
        "assigned_operator",
        "acting_operator",
        "operator_display_name",
        "operator_action",
        "operator_action_reason",
        "operator_action_at",
        "retry_count",
        "total_iterations",
        "successful_iteration",
        "repair_outcome",
        "repair_confidence",
        "failure_shape",
        "winning_strategy",
        "fallback_used",
        "promotion_status",
        "promotion_recommendation",
        "release_risk_score",
        "release_risk_level",
        "rollout_status",
        "rollout_profile",
        "target_environment",
        "rollout_recommendation",
        "rollback_readiness",
        "last_patch_strategy",
        "all_attempted_strategies",
        "time_to_detect",
        "time_to_patch",
        "total_duration",
        "band_transport_mode",
        "band_transport_outcome",
        "band_fallback_triggered",
        "artifact_paths",
    }
    assert set(replay) == {
        "mission_id",
        "scenario_name",
        "timeline_events",
        "transcript",
        "band_events",
        "phases",
        "metrics",
        "approval",
        "approval_lifecycle",
        "operator_actions",
        "policy",
        "promotion",
        "rollout",
        "band_transport",
        "queue_status",
        "repair_iterations",
        "repair_summary",
    }
    assert {"failure_shape", "winning_strategy", "fallback_used"}.issubset(replay["repair_summary"])
