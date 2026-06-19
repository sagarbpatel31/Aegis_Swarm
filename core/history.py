from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from core.mission import MissionArtifactPaths, MissionContext
from core.report_writer import write_audit_report


HISTORY_SCHEMA_VERSION = "4.0"


@dataclass
class MissionHistoryRecord:
    history_schema_version: str
    mission_id: str
    scenario: str
    started_at: str
    ended_at: str
    band_mode: str
    band_transport_status: str
    room_closure_status: str
    room_id: str
    branch_name: str
    final_status: str
    risk_gate_status: str
    approval_state: str
    ready_for_operator_review: bool
    review_requested_at: str
    review_completed_at: str
    approval_mode: str
    policy_profile: str
    policy_name: str
    policy_outcome: str
    resolved_approval_mode: str
    operator_decision: str
    operator_notes: str
    approved_by: str
    approved_at: str
    assigned_operator: str
    acting_operator: str
    operator_display_name: str
    operator_action: str
    operator_action_reason: str
    operator_action_at: str
    retry_count: int
    total_iterations: int
    successful_iteration: int | None
    repair_outcome: str
    repair_confidence: str
    failure_shape: str
    winning_strategy: str
    fallback_used: bool
    promotion_status: str
    promotion_recommendation: str
    release_risk_score: int
    release_risk_level: str
    rollout_status: str
    rollout_profile: str
    target_environment: str
    rollout_recommendation: str
    rollback_readiness: str
    last_patch_strategy: str
    all_attempted_strategies: list[str]
    time_to_detect: float
    time_to_patch: float
    total_duration: float
    band_transport_mode: str
    band_transport_outcome: str
    band_fallback_triggered: bool
    artifact_paths: dict[str, str]


@dataclass
class ReplayManifest:
    mission_id: str
    scenario_name: str
    timeline_events: list[dict[str, object]]
    transcript: list[dict[str, object]]
    band_events: list[dict[str, object]]
    phases: list[dict[str, str]]
    metrics: dict[str, object]
    approval: dict[str, object]
    approval_lifecycle: dict[str, object]
    operator_actions: list[dict[str, object]]
    policy: dict[str, object]
    promotion: dict[str, object]
    rollout: dict[str, object]
    band_transport: dict[str, object]
    queue_status: str
    repair_iterations: list[dict[str, object]]
    repair_summary: dict[str, object]


def resolve_project_path(project_root: Path, raw_path: str) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else project_root / path


def filter_history_records(
    records: list[dict[str, object]],
    *,
    scenario: str = "All",
    final_status: str = "All",
    band_mode: str = "All",
    risk_gate_status: str = "All",
    approval_mode: str = "All",
    policy_outcome: str = "All",
    operator_decision: str = "All",
    operator_action: str = "All",
    assigned_operator: str = "All",
    band_transport_mode: str = "All",
    band_transport_outcome: str = "All",
    queue_status: str = "All",
    routing_lane: str = "All",
    checkpoint_phase: str = "All",
    repair_outcome: str = "All",
    winning_strategy: str = "All",
) -> list[dict[str, object]]:
    filtered = []
    for record in records:
        if scenario != "All" and record["scenario"] != scenario:
            continue
        if final_status != "All" and record["final_status"] != final_status:
            continue
        if band_mode != "All" and record["band_mode"] != band_mode:
            continue
        if risk_gate_status != "All" and record["risk_gate_status"] != risk_gate_status:
            continue
        if approval_mode != "All" and record["approval_mode"] != approval_mode:
            continue
        if policy_outcome != "All" and str(record.get("policy_outcome")) != policy_outcome:
            continue
        if operator_decision != "All" and record["operator_decision"] != operator_decision:
            continue
        if operator_action != "All" and str(record.get("operator_action", "")) != operator_action:
            continue
        if assigned_operator != "All" and str(record.get("assigned_operator", "")) != assigned_operator:
            continue
        if band_transport_mode != "All" and str(record.get("band_transport_mode", "")) != band_transport_mode:
            continue
        if band_transport_outcome != "All" and str(record.get("band_transport_outcome", "")) != band_transport_outcome:
            continue
        if queue_status != "All" and derive_queue_status(record) != queue_status:
            continue
        if routing_lane != "All" and derive_routing_lane(record) != routing_lane:
            continue
        if checkpoint_phase != "All" and derive_checkpoint_phase(record) != checkpoint_phase:
            continue
        if repair_outcome != "All" and str(record.get("repair_outcome")) != repair_outcome:
            continue
        if winning_strategy != "All" and derive_last_patch_strategy(record) != winning_strategy:
            continue
        filtered.append(record)
    return filtered


def derive_queue_status(record: dict[str, object]) -> str:
    if bool(record.get("ready_for_operator_review")):
        return "assigned_for_review" if str(record.get("assigned_operator") or "").strip() else "pending_assignment"
    if str(record.get("final_status")) == "APPROVED":
        return "approved"
    if str(record.get("approval_state")) == "rejected" or str(record.get("operator_decision")) == "reject":
        return "rejected"
    return "blocked"


def derive_routing_lane(record: dict[str, object]) -> str:
    queue_status = derive_queue_status(record)
    if str(record.get("approval_state")) == "rejected" or str(record.get("operator_decision")) == "reject":
        return "operator rejection"
    if queue_status in {"pending_assignment", "assigned_for_review"} or str(record.get("policy_outcome")) == "require_manual_review":
        return "approval escalation"
    if str(record.get("risk_gate_status")) != "APPROVED":
        return "risk gate block"
    if int(record.get("total_iterations", int(record.get("retry_count", 0)) + 1)) > 1:
        return "recovered after retry"
    return "autonomous path"


def derive_checkpoint_phase(record: dict[str, object]) -> str:
    return derive_routing_checkpoint(record, record)["phase"]


def derive_checkpoint_summary(record: dict[str, object]) -> str:
    return derive_routing_checkpoint(record, record)["summary"]


def derive_checkpoint_agent(record: dict[str, object]) -> str:
    return derive_routing_checkpoint(record, record)["agent"]


def derive_last_patch_strategy(record: dict[str, object]) -> str:
    return str(record.get("last_patch_strategy") or "unknown")


def derive_attempted_strategy_summary(record: dict[str, object]) -> str:
    strategies = record.get("all_attempted_strategies", [])
    if not isinstance(strategies, list) or not strategies:
        return "unknown"
    return " | ".join(str(item) for item in strategies)


def derive_failure_shape(record: dict[str, object]) -> str:
    return str(record.get("failure_shape") or "unknown")


def derive_fallback_used(record: dict[str, object]) -> bool:
    return bool(record.get("fallback_used", False))


def derive_promotion_status(record: dict[str, object]) -> str:
    return str(record.get("promotion_status") or "unknown")


def derive_rollout_status(record: dict[str, object]) -> str:
    return str(record.get("rollout_status") or "unknown")


def band_mode_display(record: dict[str, object]) -> str:
    band_mode = str(record.get("band_mode", "Unknown Band Mode"))
    transport_status = str(record.get("band_transport_status", ""))
    if band_mode == "Real Band API Mode" and transport_status == "degraded-fallback":
        return "Real Band API Mode (degraded fallback)"
    if band_mode == "Real Band API Mode" and transport_status == "dry-run":
        return "Real Band API Mode (dry run)"
    if band_mode == "Real Band API Mode" and transport_status == "connected":
        return "Real Band API Mode (connected)"
    return band_mode


def summarize_history(records: list[dict[str, object]]) -> dict[str, object]:
    total = len(records)
    approved = sum(1 for record in records if record["final_status"] == "APPROVED")
    detect_total = sum(float(record["time_to_detect"]) for record in records)
    patch_total = sum(float(record["time_to_patch"]) for record in records)
    retry_total = sum(int(record["retry_count"]) for record in records)
    total_iterations = sum(int(record.get("total_iterations", int(record["retry_count"]) + 1)) for record in records)
    release_risk_total = sum(int(record.get("release_risk_score", 0)) for record in records)
    rollout_canary = sum(1 for record in records if derive_rollout_status(record) == "canary_ready")
    rollout_staged = sum(1 for record in records if derive_rollout_status(record) == "staged_rollout")
    rollout_hold = sum(1 for record in records if derive_rollout_status(record) == "hold_rollout")
    first_pass = sum(1 for record in records if str(record.get("repair_outcome")) == "first_pass_recovery")
    recovered = sum(1 for record in records if str(record.get("repair_outcome")) == "recovered_after_retry")
    failed = sum(1 for record in records if str(record.get("repair_outcome")) == "failed_after_max_iterations")
    promotion_ready = sum(1 for record in records if derive_promotion_status(record) == "promote_ready")
    promotion_hold = sum(1 for record in records if derive_promotion_status(record) == "hold_for_review")
    promotion_blocked = sum(1 for record in records if derive_promotion_status(record) == "blocked")
    routing_lanes = {
        "autonomous path": 0,
        "recovered after retry": 0,
        "approval escalation": 0,
        "operator rejection": 0,
        "risk gate block": 0,
    }
    checkpoint_phases = {
        "risk gate": 0,
        "approval gate": 0,
    }
    failure_shape_summary: dict[str, dict[str, float | int]] = {}
    strategy_summary: dict[str, dict[str, float | int]] = {}
    per_scenario: dict[str, dict[str, int]] = {}
    environment_counts: dict[str, int] = {}
    fallback_used_total = 0
    for record in records:
        scenario = str(record["scenario"])
        stats = per_scenario.setdefault(
            scenario,
            {
                "approved": 0,
                "blocked": 0,
                "first_pass": 0,
                "recovered": 0,
                "failed": 0,
                "routing_lanes": {
                    "autonomous path": 0,
                    "recovered after retry": 0,
                    "approval escalation": 0,
                    "operator rejection": 0,
                    "risk gate block": 0,
                },
                "checkpoint_phases": {
                    "risk gate": 0,
                    "approval gate": 0,
                },
                "fallback_used_total": 0,
                "promotion_status_counts": {
                    "promote_ready": 0,
                    "hold_for_review": 0,
                    "blocked": 0,
                },
                "rollout_status_counts": {
                    "canary_ready": 0,
                    "staged_rollout": 0,
                    "hold_rollout": 0,
                },
                "environment_counts": {},
                "failure_shape_summary": {},
                "strategy_summary": {},
            },
        )
        if record["final_status"] == "APPROVED":
            stats["approved"] += 1
        else:
            stats["blocked"] += 1
        outcome = str(record.get("repair_outcome", ""))
        failure_shape = derive_failure_shape(record)
        fallback_used = derive_fallback_used(record)
        strategy = derive_last_patch_strategy(record)
        if outcome == "first_pass_recovery":
            stats["first_pass"] += 1
        elif outcome == "recovered_after_retry":
            stats["recovered"] += 1
        elif outcome == "failed_after_max_iterations":
            stats["failed"] += 1
        if fallback_used:
            fallback_used_total += 1
            stats["fallback_used_total"] += 1
        lane = derive_routing_lane(record)
        checkpoint_phase = derive_checkpoint_phase(record)
        routing_lanes.setdefault(lane, 0)
        routing_lanes[lane] += 1
        stats["routing_lanes"].setdefault(lane, 0)
        stats["routing_lanes"][lane] += 1
        checkpoint_phases.setdefault(checkpoint_phase, 0)
        checkpoint_phases[checkpoint_phase] += 1
        stats["checkpoint_phases"].setdefault(checkpoint_phase, 0)
        stats["checkpoint_phases"][checkpoint_phase] += 1
        promotion_status = derive_promotion_status(record)
        rollout_status = derive_rollout_status(record)
        target_environment = str(record.get("target_environment", "unknown"))
        environment_counts.setdefault(target_environment, 0)
        environment_counts[target_environment] += 1
        stats["promotion_status_counts"].setdefault(promotion_status, 0)
        stats["promotion_status_counts"][promotion_status] += 1
        stats["rollout_status_counts"].setdefault(rollout_status, 0)
        stats["rollout_status_counts"][rollout_status] += 1
        stats["environment_counts"].setdefault(target_environment, 0)
        stats["environment_counts"][target_environment] += 1
        global_failure_shape = failure_shape_summary.setdefault(
            failure_shape,
            {"missions": 0, "first_pass": 0, "recovered": 0, "failed": 0},
        )
        global_failure_shape["missions"] += 1
        scenario_failure_shape = stats["failure_shape_summary"].setdefault(
            failure_shape,
            {"missions": 0, "first_pass": 0, "recovered": 0, "failed": 0},
        )
        scenario_failure_shape["missions"] += 1
        global_strategy = strategy_summary.setdefault(
            strategy,
            {
                "missions": 0,
                "first_pass": 0,
                "recovered": 0,
                "failed": 0,
            },
        )
        global_strategy["missions"] += 1
        scenario_strategy = stats["strategy_summary"].setdefault(
            strategy,
            {
                "missions": 0,
                "first_pass": 0,
                "recovered": 0,
                "failed": 0,
            },
        )
        scenario_strategy["missions"] += 1
        if outcome == "first_pass_recovery":
            global_failure_shape["first_pass"] += 1
            scenario_failure_shape["first_pass"] += 1
            global_strategy["first_pass"] += 1
            scenario_strategy["first_pass"] += 1
        elif outcome == "recovered_after_retry":
            global_failure_shape["recovered"] += 1
            scenario_failure_shape["recovered"] += 1
            global_strategy["recovered"] += 1
            scenario_strategy["recovered"] += 1
        elif outcome == "failed_after_max_iterations":
            global_failure_shape["failed"] += 1
            scenario_failure_shape["failed"] += 1
            global_strategy["failed"] += 1
            scenario_strategy["failed"] += 1

    for stats in per_scenario.values():
        scenario_total = sum(int(value) for key, value in stats.items() if key in {"approved", "blocked"} ) or 1
        stats["routing_lane_rates"] = {
            key: round((value / scenario_total) * 100, 2)
            for key, value in stats["routing_lanes"].items()
        }
        stats["checkpoint_phase_rates"] = {
            key: round((value / scenario_total) * 100, 2)
            for key, value in stats["checkpoint_phases"].items()
        }
        stats["promotion_status_rates"] = {
            key: round((value / scenario_total) * 100, 2)
            for key, value in stats["promotion_status_counts"].items()
        }
        stats["rollout_status_rates"] = {
            key: round((value / scenario_total) * 100, 2)
            for key, value in stats["rollout_status_counts"].items()
        }
        stats["fallback_used_rate"] = round((int(stats["fallback_used_total"]) / scenario_total) * 100, 2)
        for failure_shape_stats in stats["failure_shape_summary"].values():
            missions = int(failure_shape_stats["missions"]) or 1
            failure_shape_stats["first_pass_rate"] = round((int(failure_shape_stats["first_pass"]) / missions) * 100, 2)
            failure_shape_stats["recovered_rate"] = round((int(failure_shape_stats["recovered"]) / missions) * 100, 2)
            failure_shape_stats["failed_rate"] = round((int(failure_shape_stats["failed"]) / missions) * 100, 2)
        for strategy_stats in stats["strategy_summary"].values():
            missions = int(strategy_stats["missions"]) or 1
            strategy_stats["first_pass_rate"] = round((int(strategy_stats["first_pass"]) / missions) * 100, 2)
            strategy_stats["recovered_rate"] = round((int(strategy_stats["recovered"]) / missions) * 100, 2)
            strategy_stats["failed_rate"] = round((int(strategy_stats["failed"]) / missions) * 100, 2)

    for failure_shape_stats in failure_shape_summary.values():
        missions = int(failure_shape_stats["missions"]) or 1
        failure_shape_stats["first_pass_rate"] = round((int(failure_shape_stats["first_pass"]) / missions) * 100, 2)
        failure_shape_stats["recovered_rate"] = round((int(failure_shape_stats["recovered"]) / missions) * 100, 2)
        failure_shape_stats["failed_rate"] = round((int(failure_shape_stats["failed"]) / missions) * 100, 2)
    for strategy_stats in strategy_summary.values():
        missions = int(strategy_stats["missions"]) or 1
        strategy_stats["first_pass_rate"] = round((int(strategy_stats["first_pass"]) / missions) * 100, 2)
        strategy_stats["recovered_rate"] = round((int(strategy_stats["recovered"]) / missions) * 100, 2)
        strategy_stats["failed_rate"] = round((int(strategy_stats["failed"]) / missions) * 100, 2)

    divisor = total or 1
    return {
        "total_missions": total,
        "approval_rate": round((approved / divisor) * 100, 2) if total else 0.0,
        "average_time_to_detect": round(detect_total / divisor, 3) if total else 0.0,
        "average_time_to_patch": round(patch_total / divisor, 3) if total else 0.0,
        "average_retry_count": round(retry_total / divisor, 3) if total else 0.0,
        "average_iterations": round(total_iterations / divisor, 3) if total else 0.0,
        "average_release_risk_score": round(release_risk_total / divisor, 3) if total else 0.0,
        "canary_ready_rate": round((rollout_canary / divisor) * 100, 2) if total else 0.0,
        "staged_rollout_rate": round((rollout_staged / divisor) * 100, 2) if total else 0.0,
        "hold_rollout_rate": round((rollout_hold / divisor) * 100, 2) if total else 0.0,
        "first_pass_recovery_rate": round((first_pass / divisor) * 100, 2) if total else 0.0,
        "recovered_after_retry_rate": round((recovered / divisor) * 100, 2) if total else 0.0,
        "failed_after_max_iterations_rate": round((failed / divisor) * 100, 2) if total else 0.0,
        "promotion_ready_rate": round((promotion_ready / divisor) * 100, 2) if total else 0.0,
        "hold_for_review_rate": round((promotion_hold / divisor) * 100, 2) if total else 0.0,
        "blocked_for_promotion_rate": round((promotion_blocked / divisor) * 100, 2) if total else 0.0,
        "routing_lanes": routing_lanes,
        "routing_lane_rates": {key: round((value / divisor) * 100, 2) if total else 0.0 for key, value in routing_lanes.items()},
        "checkpoint_phases": checkpoint_phases,
        "checkpoint_phase_rates": {key: round((value / divisor) * 100, 2) if total else 0.0 for key, value in checkpoint_phases.items()},
        "failure_shape_summary": failure_shape_summary,
        "fallback_used_rate": round((fallback_used_total / divisor) * 100, 2) if total else 0.0,
        "environment_counts": environment_counts,
        "strategy_summary": strategy_summary,
        "per_scenario": per_scenario,
        "last_10_missions": records[:10],
    }


def summarize_queue(records: list[dict[str, object]]) -> dict[str, object]:
    summary = {
        "total": len(records),
        "queue_status_counts": {
            "pending_assignment": 0,
            "assigned_for_review": 0,
            "approved": 0,
            "rejected": 0,
            "blocked": 0,
        },
        "routing_lane_counts": {
            "autonomous path": 0,
            "recovered after retry": 0,
            "approval escalation": 0,
            "operator rejection": 0,
            "risk gate block": 0,
        },
        "checkpoint_phase_counts": {
            "risk gate": 0,
            "approval gate": 0,
        },
        "checkpoint_agent_counts": {
            "RiskGateAgent": 0,
            "ApprovalGateAgent": 0,
        },
        "repair_outcome_counts": {
            "first_pass_recovery": 0,
            "recovered_after_retry": 0,
            "failed_after_max_iterations": 0,
        },
        "per_scenario": {},
    }
    for record in records:
        queue_status = derive_queue_status(record)
        routing_lane = derive_routing_lane(record)
        checkpoint_phase = derive_checkpoint_phase(record)
        checkpoint_agent = derive_checkpoint_agent(record)
        repair_outcome = str(record.get("repair_outcome", "unknown"))
        scenario = str(record["scenario"])
        summary["queue_status_counts"].setdefault(queue_status, 0)
        summary["queue_status_counts"][queue_status] += 1
        summary["routing_lane_counts"].setdefault(routing_lane, 0)
        summary["routing_lane_counts"][routing_lane] += 1
        summary["checkpoint_phase_counts"].setdefault(checkpoint_phase, 0)
        summary["checkpoint_phase_counts"][checkpoint_phase] += 1
        summary["checkpoint_agent_counts"].setdefault(checkpoint_agent, 0)
        summary["checkpoint_agent_counts"][checkpoint_agent] += 1
        summary["repair_outcome_counts"].setdefault(repair_outcome, 0)
        summary["repair_outcome_counts"][repair_outcome] += 1
        scenario_stats = summary["per_scenario"].setdefault(
            scenario,
            {
                "total": 0,
                "queue_status_counts": {
                    "pending_assignment": 0,
                    "assigned_for_review": 0,
                    "approved": 0,
                    "rejected": 0,
                    "blocked": 0,
                },
                "routing_lane_counts": {
                    "autonomous path": 0,
                    "recovered after retry": 0,
                    "approval escalation": 0,
                    "operator rejection": 0,
                    "risk gate block": 0,
                },
                "checkpoint_phase_counts": {
                    "risk gate": 0,
                    "approval gate": 0,
                },
                "checkpoint_agent_counts": {
                    "RiskGateAgent": 0,
                    "ApprovalGateAgent": 0,
                },
                "repair_outcome_counts": {
                    "first_pass_recovery": 0,
                    "recovered_after_retry": 0,
                    "failed_after_max_iterations": 0,
                },
            },
        )
        scenario_stats["total"] += 1
        scenario_stats["queue_status_counts"].setdefault(queue_status, 0)
        scenario_stats["queue_status_counts"][queue_status] += 1
        scenario_stats["routing_lane_counts"].setdefault(routing_lane, 0)
        scenario_stats["routing_lane_counts"][routing_lane] += 1
        scenario_stats["checkpoint_phase_counts"].setdefault(checkpoint_phase, 0)
        scenario_stats["checkpoint_phase_counts"][checkpoint_phase] += 1
        scenario_stats["checkpoint_agent_counts"].setdefault(checkpoint_agent, 0)
        scenario_stats["checkpoint_agent_counts"][checkpoint_agent] += 1
        scenario_stats["repair_outcome_counts"].setdefault(repair_outcome, 0)
        scenario_stats["repair_outcome_counts"][repair_outcome] += 1
    return summary


def compare_history_records(left: dict[str, object], right: dict[str, object]) -> dict[str, tuple[object, object]]:
    return {
        "Scenario": (left["scenario"], right["scenario"]),
        "Final status": (left["final_status"], right["final_status"]),
        "Routing lane": (derive_routing_lane(left), derive_routing_lane(right)),
        "Policy outcome": (left.get("policy_outcome"), right.get("policy_outcome")),
        "Retry count": (left["retry_count"], right["retry_count"]),
        "Total iterations": (left.get("total_iterations"), right.get("total_iterations")),
        "Successful iteration": (left.get("successful_iteration"), right.get("successful_iteration")),
        "Repair outcome": (left.get("repair_outcome"), right.get("repair_outcome")),
        "Repair confidence": (left.get("repair_confidence"), right.get("repair_confidence")),
        "Failure shape": (derive_failure_shape(left), derive_failure_shape(right)),
        "Fallback used": (derive_fallback_used(left), derive_fallback_used(right)),
        "Promotion status": (derive_promotion_status(left), derive_promotion_status(right)),
        "Release risk level": (left.get("release_risk_level"), right.get("release_risk_level")),
        "Release risk score": (left.get("release_risk_score"), right.get("release_risk_score")),
        "Promotion recommendation": (left.get("promotion_recommendation"), right.get("promotion_recommendation")),
        "Rollout status": (derive_rollout_status(left), derive_rollout_status(right)),
        "Target environment": (left.get("target_environment"), right.get("target_environment")),
        "Rollout profile": (left.get("rollout_profile"), right.get("rollout_profile")),
        "Rollback readiness": (left.get("rollback_readiness"), right.get("rollback_readiness")),
        "Winning patch strategy": (derive_last_patch_strategy(left), derive_last_patch_strategy(right)),
        "Attempted strategies": (derive_attempted_strategy_summary(left), derive_attempted_strategy_summary(right)),
        "Time to detect (s)": (left["time_to_detect"], right["time_to_detect"]),
        "Time to patch (s)": (left["time_to_patch"], right["time_to_patch"]),
        "Risk decision": (left["risk_gate_status"], right["risk_gate_status"]),
        "Approval mode": (left["approval_mode"], right["approval_mode"]),
        "Operator decision": (left["operator_decision"], right["operator_decision"]),
        "Approval state": (left["approval_state"], right["approval_state"]),
        "Room closure": (left["room_closure_status"], right["room_closure_status"]),
    }


def explain_mission_differences(left: dict[str, object], right: dict[str, object]) -> list[dict[str, str]]:
    explanations: list[dict[str, str]] = []

    if left.get("policy_outcome") != right.get("policy_outcome"):
        explanations.append(
            {
                "category": "Policy",
                "summary": "Policy outcome diverged.",
                "detail": (
                    f"Left resolved to '{left.get('policy_outcome')}' while right resolved to "
                    f"'{right.get('policy_outcome')}'."
                ),
            }
        )

    if left.get("resolved_approval_mode") != right.get("resolved_approval_mode"):
        explanations.append(
            {
                "category": "Approval",
                "summary": "Resolved approval mode changed.",
                "detail": (
                    f"Left used '{left.get('resolved_approval_mode')}' while right used "
                    f"'{right.get('resolved_approval_mode')}'."
                ),
            }
        )

    if left.get("repair_outcome") != right.get("repair_outcome"):
        explanations.append(
            {
                "category": "Repair",
                "summary": "Repair path was different.",
                "detail": (
                    f"Left ended as '{left.get('repair_outcome')}' while right ended as "
                    f"'{right.get('repair_outcome')}'."
                ),
            }
        )

    if left.get("successful_iteration") != right.get("successful_iteration"):
        explanations.append(
            {
                "category": "Repair",
                "summary": "Successful iteration number changed.",
                "detail": (
                    f"Left succeeded on iteration '{left.get('successful_iteration')}' while right succeeded on "
                    f"'{right.get('successful_iteration')}'."
                ),
            }
        )

    if derive_failure_shape(left) != derive_failure_shape(right):
        explanations.append(
            {
                "category": "Repair",
                "summary": "Failure shape changed.",
                "detail": (
                    f"Left was classified as '{derive_failure_shape(left)}' while right was classified as "
                    f"'{derive_failure_shape(right)}'."
                ),
            }
        )

    if derive_fallback_used(left) != derive_fallback_used(right):
        explanations.append(
            {
                "category": "Repair",
                "summary": "Fallback usage diverged.",
                "detail": (
                    f"Left recorded fallback_used='{derive_fallback_used(left)}' while right recorded "
                    f"fallback_used='{derive_fallback_used(right)}'."
                ),
            }
        )

    if derive_promotion_status(left) != derive_promotion_status(right):
        explanations.append(
            {
                "category": "Promotion",
                "summary": "Promotion status changed.",
                "detail": (
                    f"Left promotion status was '{derive_promotion_status(left)}' while right promotion status was "
                    f"'{derive_promotion_status(right)}'."
                ),
            }
        )

    if derive_rollout_status(left) != derive_rollout_status(right):
        explanations.append(
            {
                "category": "Rollout",
                "summary": "Rollout status changed.",
                "detail": (
                    f"Left rollout status was '{derive_rollout_status(left)}' while right rollout status was "
                    f"'{derive_rollout_status(right)}'."
                ),
            }
        )

    if derive_last_patch_strategy(left) != derive_last_patch_strategy(right):
        explanations.append(
            {
                "category": "Repair",
                "summary": "Winning patch strategy changed.",
                "detail": (
                    f"Left converged on '{derive_last_patch_strategy(left)}' while right converged on "
                    f"'{derive_last_patch_strategy(right)}'."
                ),
            }
        )

    if derive_attempted_strategy_summary(left) != derive_attempted_strategy_summary(right):
        explanations.append(
            {
                "category": "Repair",
                "summary": "Attempted strategy chain diverged.",
                "detail": (
                    f"Left attempted '{derive_attempted_strategy_summary(left)}' while right attempted "
                    f"'{derive_attempted_strategy_summary(right)}'."
                ),
            }
        )

    if left.get("operator_decision") != right.get("operator_decision"):
        explanations.append(
            {
                "category": "Operator",
                "summary": "Operator decision changed.",
                "detail": (
                    f"Left recorded '{left.get('operator_decision')}' while right recorded "
                    f"'{right.get('operator_decision')}'."
                ),
            }
        )

    if left.get("final_status") != right.get("final_status"):
        explanations.append(
            {
                "category": "Outcome",
                "summary": "Final mission status changed.",
                "detail": (
                    f"Left finished as '{left.get('final_status')}' while right finished as "
                    f"'{right.get('final_status')}'."
                ),
            }
        )

    return explanations


def compare_routing_checkpoints(
    left_record: dict[str, object],
    left_packet: dict[str, object],
    left_timeline_events: list[dict[str, object]],
    right_record: dict[str, object],
    right_packet: dict[str, object],
    right_timeline_events: list[dict[str, object]],
) -> list[dict[str, str]]:
    left_checkpoint = derive_routing_checkpoint(left_record, left_packet, left_timeline_events)
    right_checkpoint = derive_routing_checkpoint(right_record, right_packet, right_timeline_events)
    return [
        {
            "field": "Routing lane",
            "left": derive_routing_lane(left_record),
            "right": derive_routing_lane(right_record),
        },
        {
            "field": "Decisive phase",
            "left": left_checkpoint["phase"],
            "right": right_checkpoint["phase"],
        },
        {
            "field": "Checkpoint summary",
            "left": left_checkpoint["summary"],
            "right": right_checkpoint["summary"],
        },
        {
            "field": "Checkpoint detail",
            "left": left_checkpoint["detail"],
            "right": right_checkpoint["detail"],
        },
        {
            "field": "Checkpoint agent",
            "left": left_checkpoint["agent"],
            "right": right_checkpoint["agent"],
        },
        {
            "field": "Checkpoint timestamp",
            "left": left_checkpoint["timestamp"] or "not captured",
            "right": right_checkpoint["timestamp"] or "not captured",
        },
    ]


def summarize_mission_posture(
    record: dict[str, object],
    decision_packet: dict[str, object],
    timeline_events: list[dict[str, object]] | None = None,
) -> dict[str, str]:
    routing_checkpoint = derive_routing_checkpoint(record, decision_packet, timeline_events)
    return {
        "queue_status": derive_queue_status(record),
        "routing_lane": derive_routing_lane(record),
        "repair_outcome": str(decision_packet.get("repair_outcome", "unknown")),
        "policy_outcome": str(decision_packet.get("policy_outcome", "passthrough")),
        "approval_state": str(decision_packet.get("approval_state", "unknown")),
        "resolved_approval_mode": str(
            decision_packet.get("resolved_approval_mode", decision_packet.get("approval_mode", "auto-approve-safe"))
        ),
        "promotion_status": str(decision_packet.get("promotion_status", record.get("promotion_status", "unknown"))),
        "release_risk_level": str(decision_packet.get("release_risk_level", record.get("release_risk_level", "unknown"))),
        "rollout_status": str(decision_packet.get("rollout_status", record.get("rollout_status", "unknown"))),
        "target_environment": str(decision_packet.get("target_environment", record.get("target_environment", "unknown"))),
        "rollout_profile": str(decision_packet.get("rollout_profile", record.get("rollout_profile", "unknown"))),
        "checkpoint_phase": routing_checkpoint["phase"],
        "checkpoint_summary": routing_checkpoint["summary"],
        "checkpoint_agent": routing_checkpoint["agent"],
    }


def compare_mission_postures(
    left_record: dict[str, object],
    left_packet: dict[str, object],
    left_timeline_events: list[dict[str, object]],
    right_record: dict[str, object],
    right_packet: dict[str, object],
    right_timeline_events: list[dict[str, object]],
) -> list[dict[str, str]]:
    left_posture = summarize_mission_posture(left_record, left_packet, left_timeline_events)
    right_posture = summarize_mission_posture(right_record, right_packet, right_timeline_events)
    return [
        {"field": "Queue status", "left": left_posture["queue_status"], "right": right_posture["queue_status"]},
        {"field": "Routing lane", "left": left_posture["routing_lane"], "right": right_posture["routing_lane"]},
        {
            "field": "Approval mode",
            "left": left_posture["resolved_approval_mode"],
            "right": right_posture["resolved_approval_mode"],
        },
        {"field": "Approval state", "left": left_posture["approval_state"], "right": right_posture["approval_state"]},
        {"field": "Promotion status", "left": left_posture["promotion_status"], "right": right_posture["promotion_status"]},
        {"field": "Release risk level", "left": left_posture["release_risk_level"], "right": right_posture["release_risk_level"]},
        {"field": "Rollout status", "left": left_posture["rollout_status"], "right": right_posture["rollout_status"]},
        {"field": "Target environment", "left": left_posture["target_environment"], "right": right_posture["target_environment"]},
        {"field": "Rollout profile", "left": left_posture["rollout_profile"], "right": right_posture["rollout_profile"]},
        {"field": "Release risk score", "left": str(left_record.get("release_risk_score", "n/a")), "right": str(right_record.get("release_risk_score", "n/a"))},
        {"field": "Repair outcome", "left": left_posture["repair_outcome"], "right": right_posture["repair_outcome"]},
        {"field": "Failure shape", "left": derive_failure_shape(left_record), "right": derive_failure_shape(right_record)},
        {"field": "Fallback used", "left": str(derive_fallback_used(left_record)), "right": str(derive_fallback_used(right_record))},
        {"field": "Successful iteration", "left": str(left_record.get("successful_iteration") or "n/a"), "right": str(right_record.get("successful_iteration") or "n/a")},
        {"field": "Winning patch strategy", "left": derive_last_patch_strategy(left_record), "right": derive_last_patch_strategy(right_record)},
        {"field": "Checkpoint phase", "left": left_posture["checkpoint_phase"], "right": right_posture["checkpoint_phase"]},
        {"field": "Checkpoint summary", "left": left_posture["checkpoint_summary"], "right": right_posture["checkpoint_summary"]},
        {"field": "Checkpoint agent", "left": left_posture["checkpoint_agent"], "right": right_posture["checkpoint_agent"]},
    ]


def summarize_related_missions(
    records: list[dict[str, object]],
    *,
    mission_id: str,
    scenario: str,
) -> list[dict[str, str]]:
    same_scenario_approved = find_related_mission(
        records,
        mission_id=mission_id,
        scenario=scenario,
        allowed_queue_statuses={"approved"},
    )
    same_scenario_blocked = find_related_mission(
        records,
        mission_id=mission_id,
        scenario=scenario,
        allowed_queue_statuses={"blocked", "rejected"},
    )
    approved_posture = summarize_mission_posture(same_scenario_approved, same_scenario_approved) if same_scenario_approved else None
    blocked_posture = summarize_mission_posture(same_scenario_blocked, same_scenario_blocked) if same_scenario_blocked else None
    return [
        {
            "target": "Last approved same scenario",
            "mission_id": same_scenario_approved["mission_id"] if same_scenario_approved else "none",
            "queue_status": derive_queue_status(same_scenario_approved) if same_scenario_approved else "n/a",
            "routing_lane": derive_routing_lane(same_scenario_approved) if same_scenario_approved else "n/a",
            "promotion_status": derive_promotion_status(same_scenario_approved) if same_scenario_approved else "n/a",
            "failure_shape": derive_failure_shape(same_scenario_approved) if same_scenario_approved else "n/a",
            "repair_outcome": str(same_scenario_approved.get("repair_outcome")) if same_scenario_approved else "n/a",
            "successful_iteration": str(same_scenario_approved.get("successful_iteration") or "n/a") if same_scenario_approved else "n/a",
            "fallback_used": str(derive_fallback_used(same_scenario_approved)) if same_scenario_approved else "n/a",
            "winning_patch_strategy": derive_last_patch_strategy(same_scenario_approved) if same_scenario_approved else "n/a",
            "checkpoint_phase": derive_checkpoint_phase(same_scenario_approved) if same_scenario_approved else "n/a",
            "checkpoint_summary": approved_posture["checkpoint_summary"] if approved_posture else "n/a",
        },
        {
            "target": "Last blocked/rejected same scenario",
            "mission_id": same_scenario_blocked["mission_id"] if same_scenario_blocked else "none",
            "queue_status": derive_queue_status(same_scenario_blocked) if same_scenario_blocked else "n/a",
            "routing_lane": derive_routing_lane(same_scenario_blocked) if same_scenario_blocked else "n/a",
            "promotion_status": derive_promotion_status(same_scenario_blocked) if same_scenario_blocked else "n/a",
            "failure_shape": derive_failure_shape(same_scenario_blocked) if same_scenario_blocked else "n/a",
            "repair_outcome": str(same_scenario_blocked.get("repair_outcome")) if same_scenario_blocked else "n/a",
            "successful_iteration": str(same_scenario_blocked.get("successful_iteration") or "n/a") if same_scenario_blocked else "n/a",
            "fallback_used": str(derive_fallback_used(same_scenario_blocked)) if same_scenario_blocked else "n/a",
            "winning_patch_strategy": derive_last_patch_strategy(same_scenario_blocked) if same_scenario_blocked else "n/a",
            "checkpoint_phase": derive_checkpoint_phase(same_scenario_blocked) if same_scenario_blocked else "n/a",
            "checkpoint_summary": blocked_posture["checkpoint_summary"] if blocked_posture else "n/a",
        },
    ]


def explain_single_mission(record: dict[str, object], decision_packet: dict[str, object]) -> list[dict[str, str]]:
    explanations: list[dict[str, str]] = []

    policy_outcome = str(decision_packet.get("policy_outcome", "passthrough"))
    if policy_outcome == "require_manual_review":
        explanations.append(
            {
                "category": "Policy",
                "summary": "Mission was escalated to manual review.",
                "detail": "; ".join(decision_packet.get("policy_reasons", [])) or "Policy required manual review.",
            }
        )
    elif policy_outcome == "auto_approve":
        explanations.append(
            {
                "category": "Policy",
                "summary": "Mission stayed autonomous.",
                "detail": "; ".join(decision_packet.get("policy_reasons", [])) or "Policy allowed autonomous approval.",
            }
        )
    elif policy_outcome == "block":
        explanations.append(
            {
                "category": "Policy",
                "summary": "Mission was blocked before approval.",
                "detail": "; ".join(decision_packet.get("policy_reasons", [])) or "Policy blocked promotion.",
            }
        )

    repair_outcome = str(decision_packet.get("repair_outcome", "unknown"))
    explanations.append(
        {
            "category": "Repair",
            "summary": "Repair path summary.",
            "detail": (
                f"Repair outcome was '{repair_outcome}' with "
                f"{decision_packet.get('total_iterations', decision_packet.get('retry_count', 0) + 1)} total iteration(s)."
            ),
        }
    )

    if decision_packet.get("successful_iteration") is not None:
        explanations.append(
            {
                "category": "Repair",
                "summary": "Successful iteration identified.",
                "detail": f"The winning patch landed on iteration {decision_packet.get('successful_iteration')}.",
            }
        )

    explanations.append(
        {
            "category": "Approval",
            "summary": "Approval state summary.",
            "detail": (
                f"Approval state is '{decision_packet.get('approval_state')}' with operator decision "
                f"'{decision_packet.get('operator_decision')}'."
            ),
        }
    )

    routing_checkpoint = derive_routing_checkpoint(record, decision_packet)
    explanations.append(
        {
            "category": "Timeline",
            "summary": routing_checkpoint["summary"],
            "detail": routing_checkpoint["detail"],
        }
    )

    if bool(record.get("ready_for_operator_review")):
        assigned_operator = str(record.get("assigned_operator") or "").strip()
        explanations.append(
            {
                "category": "Queue",
                "summary": "Mission is waiting on an operator.",
                "detail": (
                    f"The mission is currently assigned to '{assigned_operator}' for operator review."
                    if assigned_operator
                    else "The mission is currently waiting for operator assignment before review can begin."
                ),
            }
        )

    return explanations


def derive_routing_checkpoint(
    record: dict[str, object],
    decision_packet: dict[str, object],
    timeline_events: list[dict[str, object]] | None = None,
) -> dict[str, str]:
    queue_status = derive_queue_status(record)
    policy_outcome = str(decision_packet.get("policy_outcome", "passthrough"))
    resolved_approval_mode = str(decision_packet.get("resolved_approval_mode", decision_packet.get("approval_mode", "auto-approve-safe")))
    risk_gate_status = str(decision_packet.get("risk_gate_status", "UNKNOWN"))
    approval_state = str(decision_packet.get("approval_state", "unknown"))
    blocking_reasons = [str(item) for item in decision_packet.get("blocking_reasons", [])]
    policy_reasons = [str(item) for item in decision_packet.get("policy_reasons", [])]
    total_iterations = int(
        decision_packet.get(
            "total_iterations",
            decision_packet.get("repair_report", {}).get("total_iterations", int(decision_packet.get("retry_count", 0)) + 1),
        )
    )
    successful_iteration = decision_packet.get("successful_iteration")

    if risk_gate_status != "APPROVED":
        phase = "risk gate"
        summary = "Risk gate forced another repair path."
        detail = "; ".join(blocking_reasons) or "Risk gate blocked the current patch and required another action."
    elif total_iterations > 1:
        phase = "risk gate"
        summary = "Risk gate triggered recovery after the first pass."
        detail = (
            f"The patch loop needed {total_iterations} iteration(s), and the mission recovered on "
            f"iteration {successful_iteration or 'n/a'}."
        )
    elif queue_status in {"pending_assignment", "assigned_for_review"} or policy_outcome == "require_manual_review":
        phase = "approval gate"
        summary = "Approval gate escalated the mission to an operator."
        assigned_operator = str(record.get("assigned_operator") or "").strip()
        detail = "; ".join(policy_reasons) or "Policy required manual review before the mission could close."
        if assigned_operator:
            detail = f"{detail} Assigned operator: {assigned_operator}."
    elif approval_state == "rejected" or str(decision_packet.get("operator_decision")) == "reject":
        phase = "approval gate"
        summary = "Approval gate rejected the mission."
        detail = str(decision_packet.get("operator_notes") or "The operator rejected the patch during approval review.")
    else:
        phase = "approval gate"
        summary = "Approval gate kept the mission autonomous."
        detail = (
            f"The resolved approval mode stayed '{resolved_approval_mode}', so the mission advanced without "
            f"operator intervention."
        )

    event = _find_checkpoint_event(phase, timeline_events or [])
    if event:
        detail = (
            f"{detail} Evidence: {event['agent']} recorded the checkpoint at {event['timestamp']} with "
            f"'{event['detail']}'."
        )

    return {
        "phase": phase,
        "summary": summary,
        "detail": detail,
        "timestamp": str(event["timestamp"]) if event else "",
        "agent": str(event["agent"]) if event else _checkpoint_agent_fallback(phase),
    }


def _find_checkpoint_event(phase: str, timeline_events: list[dict[str, object]]) -> dict[str, object] | None:
    normalized_phase = phase.replace(" ", "_")
    matches = [
        event
        for event in timeline_events
        if str(event.get("phase")) in {phase, normalized_phase}
    ]
    return matches[-1] if matches else None


def _checkpoint_agent_fallback(phase: str) -> str:
    return {
        "risk gate": "RiskGateAgent",
        "approval gate": "ApprovalGateAgent",
        "audit": "RegressionAuditorAgent",
    }.get(phase, "System")


def diff_policy_rule_snapshots(left_packet: dict[str, object], right_packet: dict[str, object]) -> list[dict[str, str]]:
    left_snapshot = dict(left_packet.get("policy_state", {}).get("policy_rule_snapshot", {}))
    right_snapshot = dict(right_packet.get("policy_state", {}).get("policy_rule_snapshot", {}))
    rows: list[dict[str, str]] = []

    left_profile = dict(left_snapshot.get("profile_rules", {}))
    right_profile = dict(right_snapshot.get("profile_rules", {}))
    for key in sorted(set(left_profile) | set(right_profile)):
        if left_profile.get(key) == right_profile.get(key):
            continue
        rows.append(
            {
                "scope": "profile_rules",
                "rule": key,
                "left": str(left_profile.get(key)),
                "right": str(right_profile.get(key)),
            }
        )

    left_override = dict(left_snapshot.get("scenario_override", {}))
    right_override = dict(right_snapshot.get("scenario_override", {}))
    for key in sorted(set(left_override) | set(right_override)):
        if left_override.get(key) == right_override.get(key):
            continue
        rows.append(
            {
                "scope": "scenario_override",
                "rule": key,
                "left": str(left_override.get(key)),
                "right": str(right_override.get(key)),
            }
        )

    return rows


def find_related_mission(
    records: list[dict[str, object]],
    *,
    mission_id: str,
    scenario: str,
    allowed_queue_statuses: set[str],
) -> dict[str, object] | None:
    for record in records:
        if record["mission_id"] == mission_id or record["scenario"] != scenario:
            continue
        if derive_queue_status(record) in allowed_queue_statuses:
            return record
    return None


class MissionPersistence:
    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root
        self.outputs_dir = project_root / "outputs"
        self.history_root = self.outputs_dir / "history"
        self.index_path = self.history_root / "mission_index.json"

    def create_artifact_paths(self, mission_id: str) -> MissionArtifactPaths:
        mission_dir = self.history_root / mission_id
        mission_dir.mkdir(parents=True, exist_ok=True)
        return MissionArtifactPaths(
            mission_directory_path=str(mission_dir),
            diagnostic_report_path=str(mission_dir / "diagnostic_report.json"),
            risk_gate_report_path=str(mission_dir / "risk_gate_report.json"),
            repair_report_path=str(mission_dir / "repair_report.json"),
            strategy_evaluation_report_path=str(mission_dir / "strategy_evaluation_report.json"),
            promotion_report_path=str(mission_dir / "promotion_report.json"),
            rollout_report_path=str(mission_dir / "rollout_report.json"),
            regression_report_path=str(mission_dir / "regression_report.json"),
            final_decision_packet_path=str(mission_dir / "final_decision_packet.json"),
            audit_report_path=str(mission_dir / "audit_report.md"),
            replay_manifest_path=str(mission_dir / "replay_manifest.json"),
            history_record_path=str(mission_dir / "mission_record.json"),
        )

    def persist_mission(
        self,
        *,
        mission: MissionContext,
        phases: list[dict[str, str]],
        transcript: list[dict[str, object]],
        band_events: list[dict[str, object]],
        decision_packet: dict[str, object],
        band_transport: dict[str, object],
    ) -> tuple[dict[str, object], dict[str, object]]:
        metrics = mission.mission_metrics()
        replay_manifest = asdict(
            ReplayManifest(
                mission_id=mission.mission_id,
                scenario_name=mission.scenario_name,
                timeline_events=mission.timeline_as_list(),
                transcript=transcript,
                band_events=band_events,
                phases=phases,
                metrics=metrics,
                approval={
                    "approval_mode": decision_packet["approval_mode"],
                    "operator_decision": decision_packet["operator_decision"],
                    "operator_notes": decision_packet["operator_notes"],
                    "approved_by": decision_packet["approved_by"],
                    "approved_at": decision_packet["approved_at"],
                },
                approval_lifecycle=decision_packet["approval_lifecycle"],
                operator_actions=decision_packet.get("operator_actions", []),
                policy=decision_packet["policy_state"],
                promotion={
                    "promotion_status": decision_packet["promotion_status"],
                    "promotion_recommendation": decision_packet["promotion_recommendation"],
                    "promotion_reasons": decision_packet["promotion_reasons"],
                    "release_risk_score": decision_packet["release_risk_score"],
                    "release_risk_level": decision_packet["release_risk_level"],
                },
                rollout={
                    "target_environment": decision_packet["target_environment"],
                    "rollout_profile": decision_packet["rollout_profile"],
                    "rollout_status": decision_packet["rollout_status"],
                    "rollout_recommendation": decision_packet["rollout_recommendation"],
                    "rollout_reasons": decision_packet["rollout_reasons"],
                    "rollout_stage_plan": decision_packet["rollout_stage_plan"],
                    "rollback_readiness": decision_packet["rollback_readiness"],
                },
                band_transport=band_transport,
                queue_status=derive_queue_status(decision_packet),
                repair_iterations=decision_packet["repair_iterations"],
                repair_summary={
                    "total_iterations": decision_packet["repair_report"]["total_iterations"],
                    "successful_iteration": decision_packet["successful_iteration"],
                    "repair_outcome": decision_packet["repair_outcome"],
                    "repair_confidence": decision_packet["repair_confidence"],
                    "failure_shape": decision_packet.get("failure_shape", "unknown"),
                    "winning_strategy": decision_packet.get("winning_strategy", "unknown"),
                    "fallback_used": decision_packet.get("fallback_used", False),
                    "last_patch_strategy": decision_packet["repair_report"].get("last_patch_strategy", "unknown"),
                    "all_attempted_strategies": decision_packet["repair_report"].get("all_attempted_strategies", []),
                },
            )
        )
        replay_manifest_path = Path(mission.artifacts.replay_manifest_path)
        replay_manifest_path.write_text(json.dumps(replay_manifest, indent=2), encoding="utf-8")

        artifact_paths = self._artifact_paths_for_record(mission.artifacts)
        record = asdict(
            MissionHistoryRecord(
                history_schema_version=HISTORY_SCHEMA_VERSION,
                mission_id=mission.mission_id,
                scenario=mission.scenario_name,
                started_at=str(metrics["started_at"]),
                ended_at=str(metrics["ended_at"]),
                band_mode=mission.band_mode,
                band_transport_status=str(decision_packet["band_transport_status"]),
                room_closure_status=str(decision_packet["room_closure_status"]),
                room_id=mission.room_id,
                branch_name=mission.branch_name,
                final_status=str(decision_packet["approval_status"]),
                risk_gate_status=str(decision_packet["risk_gate_status"]),
                approval_state=str(decision_packet["approval_state"]),
                ready_for_operator_review=bool(decision_packet["ready_for_operator_review"]),
                review_requested_at=str(decision_packet["review_requested_at"]),
                review_completed_at=str(decision_packet["review_completed_at"]),
                approval_mode=str(decision_packet["approval_mode"]),
                policy_profile=str(decision_packet["policy_profile"]),
                policy_name=str(decision_packet["policy_name"]),
                policy_outcome=str(decision_packet["policy_outcome"]),
                resolved_approval_mode=str(decision_packet["resolved_approval_mode"]),
                operator_decision=str(decision_packet["operator_decision"]),
                operator_notes=str(decision_packet["operator_notes"]),
                approved_by=str(decision_packet["approved_by"]),
                approved_at=str(decision_packet["approved_at"]),
                assigned_operator=str(decision_packet.get("assigned_operator", "")),
                acting_operator=str(decision_packet.get("acting_operator", "")),
                operator_display_name=str(decision_packet.get("operator_display_name", "")),
                operator_action=str(decision_packet.get("operator_action", "")),
                operator_action_reason=str(decision_packet.get("operator_action_reason", "")),
                operator_action_at=str(decision_packet.get("operator_action_at", "")),
                retry_count=int(decision_packet["retry_count"]),
                total_iterations=int(decision_packet["repair_report"]["total_iterations"]),
                successful_iteration=decision_packet["successful_iteration"],
                repair_outcome=str(decision_packet["repair_outcome"]),
                repair_confidence=str(decision_packet["repair_confidence"]),
                failure_shape=str(decision_packet.get("failure_shape", "unknown")),
                winning_strategy=str(decision_packet.get("winning_strategy", "unknown")),
                fallback_used=bool(decision_packet.get("fallback_used", False)),
                promotion_status=str(decision_packet.get("promotion_status", "unknown")),
                promotion_recommendation=str(decision_packet.get("promotion_recommendation", "")),
                release_risk_score=int(decision_packet.get("release_risk_score", 0)),
                release_risk_level=str(decision_packet.get("release_risk_level", "unknown")),
                rollout_status=str(decision_packet.get("rollout_status", "unknown")),
                rollout_profile=str(decision_packet.get("rollout_profile", "unknown")),
                target_environment=str(decision_packet.get("target_environment", "unknown")),
                rollout_recommendation=str(decision_packet.get("rollout_recommendation", "")),
                rollback_readiness=str(decision_packet.get("rollback_readiness", "")),
                last_patch_strategy=str(decision_packet["repair_report"].get("last_patch_strategy", "unknown")),
                all_attempted_strategies=list(decision_packet["repair_report"].get("all_attempted_strategies", [])),
                time_to_detect=float(metrics["time_to_detect_seconds"]),
                time_to_patch=float(metrics["time_to_patch_seconds"]),
                total_duration=float(metrics["total_mission_duration_seconds"]),
                band_transport_mode=str(decision_packet.get("band_transport_mode", band_transport.get("mode", "local-simulation"))),
                band_transport_outcome=str(decision_packet.get("band_transport_outcome", band_transport.get("outcome", band_transport.get("status", "local-simulation")))),
                band_fallback_triggered=bool(decision_packet.get("band_fallback_triggered", band_transport.get("fallback_triggered", False))),
                artifact_paths=artifact_paths,
            )
        )
        history_record_path = Path(mission.artifacts.history_record_path)
        history_record_path.write_text(json.dumps(record, indent=2), encoding="utf-8")

        self._write_index(record)
        self._mirror_latest_artifacts(mission.artifacts)
        return record, replay_manifest

    def load_records(self) -> list[dict[str, object]]:
        if not self.index_path.exists():
            return []
        return json.loads(self.index_path.read_text(encoding="utf-8"))

    def load_mission_bundle(self, mission_id: str) -> dict[str, object]:
        records = self.load_records()
        record = next(record for record in records if record["mission_id"] == mission_id)
        artifact_paths = record["artifact_paths"]

        diagnostic_path = resolve_project_path(self.project_root, artifact_paths["diagnostic_report_path"])
        risk_gate_path = resolve_project_path(self.project_root, artifact_paths["risk_gate_report_path"])
        regression_path = resolve_project_path(self.project_root, artifact_paths["regression_report_path"])
        repair_path = resolve_project_path(self.project_root, artifact_paths["repair_report_path"])
        strategy_evaluation_path = resolve_project_path(self.project_root, artifact_paths["strategy_evaluation_report_path"])
        promotion_path = resolve_project_path(self.project_root, artifact_paths["promotion_report_path"])
        rollout_path = resolve_project_path(self.project_root, artifact_paths["rollout_report_path"])
        packet_path = resolve_project_path(self.project_root, artifact_paths["final_decision_packet_path"])
        audit_path = resolve_project_path(self.project_root, artifact_paths["audit_report_path"])
        replay_path = resolve_project_path(self.project_root, artifact_paths["replay_manifest_path"])

        decision_packet = json.loads(packet_path.read_text(encoding="utf-8"))
        replay_manifest = json.loads(replay_path.read_text(encoding="utf-8"))
        return {
            "record": record,
            "decision_packet": decision_packet,
            "telemetry_report": json.loads(diagnostic_path.read_text(encoding="utf-8")),
            "risk_gate_report": json.loads(risk_gate_path.read_text(encoding="utf-8")),
            "regression_report": json.loads(regression_path.read_text(encoding="utf-8")),
            "repair_report": json.loads(repair_path.read_text(encoding="utf-8")),
            "strategy_evaluation_report": json.loads(strategy_evaluation_path.read_text(encoding="utf-8")),
            "promotion_report": json.loads(promotion_path.read_text(encoding="utf-8")),
            "rollout_report": json.loads(rollout_path.read_text(encoding="utf-8")),
            "audit_report_text": audit_path.read_text(encoding="utf-8"),
            "diagnostic_report_path": str(diagnostic_path),
            "risk_gate_report_path": str(risk_gate_path),
            "regression_report_path": str(regression_path),
            "repair_report_path": str(repair_path),
            "strategy_evaluation_report_path": str(strategy_evaluation_path),
            "promotion_report_path": str(promotion_path),
            "rollout_report_path": str(rollout_path),
            "decision_packet_path": str(packet_path),
            "audit_report_path": str(audit_path),
            "replay_manifest_path": str(replay_path),
            "transcript": replay_manifest["transcript"],
            "band_events": replay_manifest["band_events"],
            "timeline_events": replay_manifest["timeline_events"],
            "phases": replay_manifest["phases"],
            "metrics": replay_manifest["metrics"],
            "approval": replay_manifest["approval"],
            "approval_lifecycle": replay_manifest["approval_lifecycle"],
            "operator_actions": replay_manifest.get("operator_actions", []),
            "policy": replay_manifest["policy"],
            "promotion": replay_manifest["promotion"],
            "rollout": replay_manifest["rollout"],
            "band_transport": replay_manifest["band_transport"],
            "queue_status": replay_manifest["queue_status"],
            "repair_iterations": replay_manifest["repair_iterations"],
            "repair_summary": replay_manifest["repair_summary"],
            "changed_files": decision_packet["changed_files"],
            "scenario": {
                "name": decision_packet["scenario_name"],
                "description": decision_packet["scenario_description"],
                "risk_category": decision_packet["risk_category"],
                "business_impact": decision_packet["business_impact"],
                "risk_notes": decision_packet["risk_notes"],
                "injected_bug_behavior": decision_packet["injected_fault"],
                "patch_strategy": decision_packet["patch_summary"],
                "recommended_rollback": decision_packet["rollback_plan"],
                "failure_classification": decision_packet.get("failure_classification"),
                "expected_failing_tests": decision_packet["tests_before"].get("failing_tests", []),
            },
            "band_mode": decision_packet["band_mode"],
            "room_id": decision_packet["room_id"],
            "mission_id": decision_packet["mission_id"],
            "final_decision": decision_packet["approval_status"],
        }

    def update_manual_review(
        self,
        mission_id: str,
        *,
        operator_decision: str,
        operator_notes: str,
        approved_by: str,
    ) -> dict[str, object]:
        bundle = self.load_mission_bundle(mission_id)
        packet = dict(bundle["decision_packet"])
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        packet["approval_mode"] = "manual-review-required"
        packet["operator_decision"] = operator_decision
        packet["operator_notes"] = operator_notes
        packet["approved_by"] = approved_by
        packet["approved_at"] = now if operator_decision == "approve" else ""
        packet["approval_state"] = "approved" if operator_decision == "approve" else "rejected"
        packet["ready_for_operator_review"] = False
        packet["review_requested_at"] = packet.get("review_requested_at") or now
        packet["review_completed_at"] = now
        packet["acting_operator"] = approved_by
        packet["operator_display_name"] = str(packet.get("assigned_operator") or approved_by)
        packet["operator_action"] = "approved" if operator_decision == "approve" else "rejected"
        packet["operator_action_reason"] = operator_notes
        packet["operator_action_at"] = now
        packet["approval_lifecycle"] = {
            "approval_state": packet["approval_state"],
            "ready_for_operator_review": packet["ready_for_operator_review"],
            "review_requested_at": packet["review_requested_at"],
            "review_completed_at": packet["review_completed_at"],
            "operator_decision": packet["operator_decision"],
            "operator_notes": packet["operator_notes"],
            "approved_by": packet["approved_by"],
            "approved_at": packet["approved_at"],
            "assigned_operator": packet.get("assigned_operator", ""),
            "acting_operator": packet["acting_operator"],
            "operator_display_name": packet["operator_display_name"],
            "operator_action": packet["operator_action"],
            "operator_action_reason": packet["operator_action_reason"],
            "operator_action_at": packet["operator_action_at"],
        }
        packet.setdefault("operator_actions", [])
        packet["operator_actions"].append(
            {
                "mission_id": mission_id,
                "action_type": packet["operator_action"],
                "acting_operator": approved_by,
                "assigned_operator": str(packet.get("assigned_operator", "")),
                "operator_display_name": packet["operator_display_name"],
                "reason": operator_notes,
                "timestamp": now,
                "metadata": {"approval_state": packet["approval_state"]},
            }
        )
        packet["approval_gate_status"] = "APPROVED" if operator_decision == "approve" else "REJECTED"
        packet["final_approval"] = operator_decision == "approve"
        packet["approval_status"] = "APPROVED" if operator_decision == "approve" else "REJECTED"
        packet["mission_status"] = "mission-complete" if operator_decision == "approve" else "mission-rejected"
        if operator_decision == "approve" and packet.get("promotion_status") != "blocked":
            packet["promotion_status"] = "promote_ready"
            packet["promotion_recommendation"] = "Operator review is complete and the mission is ready for release promotion."
            packet["promotion_reasons"] = ["Operator approval completed the held promotion path."]
            if packet.get("rollout_status") == "hold_rollout":
                packet["rollout_status"] = "canary_ready"
                packet["rollout_recommendation"] = "Operator approval completed the rollout hold and re-enabled canary simulation."
                packet["rollout_reasons"] = ["Operator approval completed the held rollout path."]
                packet["rollout_stage_plan"] = [
                    f"Simulate 5% canary in {packet.get('target_environment', 'staging')}",
                    "Validate synthetic health checks and regression evidence",
                    "Promote simulated rollout to 100% if no new risks appear",
                ]
                packet["rollback_readiness"] = f"Ready for rollback simulation: {packet['rollback_plan']}"
        elif operator_decision != "approve":
            packet["promotion_status"] = "blocked"
            packet["promotion_recommendation"] = "Release promotion is blocked because the operator rejected the mission."
            packet["promotion_reasons"] = ["Operator rejected the mission during manual review."]
            packet["rollout_status"] = "hold_rollout"
            packet["rollout_recommendation"] = "Rollout simulation is held because the operator rejected the mission."
            packet["rollout_reasons"] = ["Operator rejected the mission during manual review."]
            packet["rollout_stage_plan"] = [
                f"Do not simulate rollout into {packet.get('target_environment', 'staging')}",
                "Require operator release review before any staged progression",
                "Retain rollback posture and artifact evidence for triage",
            ]
            packet["rollback_readiness"] = f"Immediate rollback hold: {packet['rollback_plan']}"
        packet["audit_hash"] = self._hash_packet(packet)

        packet_path = resolve_project_path(self.project_root, bundle["record"]["artifact_paths"]["final_decision_packet_path"])
        packet_path.write_text(json.dumps(packet, indent=2), encoding="utf-8")
        promotion_path = resolve_project_path(self.project_root, bundle["record"]["artifact_paths"]["promotion_report_path"])
        rollout_path = resolve_project_path(self.project_root, bundle["record"]["artifact_paths"]["rollout_report_path"])
        promotion_report = dict(bundle["promotion_report"])
        promotion_report.update(
            {
                "promotion_status": packet["promotion_status"],
                "promotion_recommendation": packet["promotion_recommendation"],
                "promotion_reasons": packet["promotion_reasons"],
                "release_risk_score": packet["release_risk_score"],
                "release_risk_level": packet["release_risk_level"],
                "approval_state": packet["approval_state"],
                "operator_decision": packet["operator_decision"],
            }
        )
        rollout_report = dict(bundle["rollout_report"])
        rollout_report.update(
            {
                "rollout_status": packet["rollout_status"],
                "rollout_recommendation": packet["rollout_recommendation"],
                "rollout_reasons": packet["rollout_reasons"],
                "rollout_stage_plan": packet["rollout_stage_plan"],
                "rollback_readiness": packet["rollback_readiness"],
                "approval_state": packet["approval_state"],
                "operator_decision": packet["operator_decision"],
                "promotion_status": packet["promotion_status"],
                "release_risk_score": packet["release_risk_score"],
                "release_risk_level": packet["release_risk_level"],
            }
        )
        promotion_path.write_text(json.dumps(promotion_report, indent=2), encoding="utf-8")
        rollout_path.write_text(json.dumps(rollout_report, indent=2), encoding="utf-8")

        replay_path = resolve_project_path(self.project_root, bundle["record"]["artifact_paths"]["replay_manifest_path"])
        replay = json.loads(replay_path.read_text(encoding="utf-8"))
        replay["approval"] = {
            "approval_mode": packet["approval_mode"],
            "operator_decision": packet["operator_decision"],
            "operator_notes": packet["operator_notes"],
            "approved_by": packet["approved_by"],
            "approved_at": packet["approved_at"],
        }
        replay["approval_lifecycle"] = packet["approval_lifecycle"]
        replay["operator_actions"] = packet["operator_actions"]
        replay["policy"] = packet["policy_state"]
        replay["promotion"] = {
            "promotion_status": packet["promotion_status"],
            "promotion_recommendation": packet["promotion_recommendation"],
            "promotion_reasons": packet["promotion_reasons"],
            "release_risk_score": packet["release_risk_score"],
            "release_risk_level": packet["release_risk_level"],
        }
        replay["rollout"] = {
            "target_environment": packet["target_environment"],
            "rollout_profile": packet["rollout_profile"],
            "rollout_status": packet["rollout_status"],
            "rollout_recommendation": packet["rollout_recommendation"],
            "rollout_reasons": packet["rollout_reasons"],
            "rollout_stage_plan": packet["rollout_stage_plan"],
            "rollback_readiness": packet["rollback_readiness"],
        }
        replay["queue_status"] = derive_queue_status(packet)
        replay["transcript"] = list(bundle["transcript"]) + [
            {
                "timestamp": now,
                "agent": "OperatorConsole",
                "message": (
                    f"{approved_by} approved mission {mission_id}. {operator_notes}"
                    if operator_decision == "approve"
                    else f"{approved_by} rejected mission {mission_id}. {operator_notes}"
                ),
                "mentions": [],
                "room_id": packet.get("room_id"),
                "payload": {"phase": "operator_review", "operator_action": packet["operator_action"]},
            }
        ]
        replay_path.write_text(json.dumps(replay, indent=2), encoding="utf-8")

        records = self.load_records()
        updated_records: list[dict[str, object]] = []
        for record in records:
            if record["mission_id"] != mission_id:
                updated_records.append(record)
                continue
            updated = dict(record)
            updated["final_status"] = packet["approval_status"]
            updated["approval_state"] = packet["approval_state"]
            updated["ready_for_operator_review"] = packet["ready_for_operator_review"]
            updated["review_requested_at"] = packet["review_requested_at"]
            updated["review_completed_at"] = packet["review_completed_at"]
            updated["approval_mode"] = packet["approval_mode"]
            updated["policy_profile"] = packet["policy_profile"]
            updated["policy_name"] = packet["policy_name"]
            updated["policy_outcome"] = packet["policy_outcome"]
            updated["resolved_approval_mode"] = packet["resolved_approval_mode"]
            updated["operator_decision"] = packet["operator_decision"]
            updated["operator_notes"] = packet["operator_notes"]
            updated["approved_by"] = packet["approved_by"]
            updated["approved_at"] = packet["approved_at"]
            updated["assigned_operator"] = packet.get("assigned_operator", "")
            updated["acting_operator"] = packet["acting_operator"]
            updated["operator_display_name"] = packet["operator_display_name"]
            updated["operator_action"] = packet["operator_action"]
            updated["operator_action_reason"] = packet["operator_action_reason"]
            updated["operator_action_at"] = packet["operator_action_at"]
            updated["promotion_status"] = packet["promotion_status"]
            updated["promotion_recommendation"] = packet["promotion_recommendation"]
            updated["release_risk_score"] = packet["release_risk_score"]
            updated["release_risk_level"] = packet["release_risk_level"]
            updated["rollout_status"] = packet["rollout_status"]
            updated["rollout_profile"] = packet["rollout_profile"]
            updated["target_environment"] = packet["target_environment"]
            updated["rollout_recommendation"] = packet["rollout_recommendation"]
            updated["rollback_readiness"] = packet["rollback_readiness"]
            updated["band_transport_mode"] = packet.get("band_transport_mode", "")
            updated["band_transport_outcome"] = packet.get("band_transport_outcome", "")
            updated["band_fallback_triggered"] = packet.get("band_fallback_triggered", False)
            updated_records.append(updated)
            history_record_path = resolve_project_path(self.project_root, record["artifact_paths"]["history_record_path"])
            history_record_path.write_text(json.dumps(updated, indent=2), encoding="utf-8")
        self.index_path.write_text(json.dumps(updated_records, indent=2), encoding="utf-8")

        audit_path = resolve_project_path(self.project_root, bundle["record"]["artifact_paths"]["audit_report_path"])
        write_audit_report(
            audit_path,
            {
                "iterations": 1 + int(packet["retry_count"]),
                "transcript": bundle["transcript"],
                "band_events": bundle["band_events"],
                "changed_files": packet["changed_files"],
                "telemetry_report": bundle["telemetry_report"],
                "regression_report": bundle["regression_report"],
                "final_decision": packet["approval_status"],
                "decision_packet": packet,
                "scenario": packet["scenario_name"],
                "repair_report": bundle["repair_report"],
                "strategy_evaluation_report": bundle["strategy_evaluation_report"],
                "promotion_report": promotion_report,
                "rollout_report": rollout_report,
            },
        )
        self._mirror_latest_artifacts(
            MissionArtifactPaths(
                diagnostic_report_path=bundle["diagnostic_report_path"],
                risk_gate_report_path=bundle["risk_gate_report_path"],
                repair_report_path=bundle["repair_report_path"],
                strategy_evaluation_report_path=bundle["strategy_evaluation_report_path"],
                promotion_report_path=str(promotion_path),
                rollout_report_path=str(rollout_path),
                regression_report_path=bundle["regression_report_path"],
                final_decision_packet_path=str(packet_path),
                audit_report_path=str(audit_path),
            )
        )
        return self.load_mission_bundle(mission_id)

    def assign_manual_review(
        self,
        mission_id: str,
        *,
        assigned_operator: str,
        acting_operator: str,
        reason: str,
    ) -> dict[str, object]:
        bundle = self.load_mission_bundle(mission_id)
        packet = dict(bundle["decision_packet"])
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        packet["assigned_operator"] = assigned_operator
        packet["acting_operator"] = acting_operator
        packet["operator_display_name"] = assigned_operator
        packet["operator_action"] = "assigned"
        packet["operator_action_reason"] = reason
        packet["operator_action_at"] = now
        packet["ready_for_operator_review"] = True
        packet["approval_state"] = "pending_review"
        packet["review_requested_at"] = packet.get("review_requested_at") or now
        packet["approval_lifecycle"] = {
            **packet.get("approval_lifecycle", {}),
            "approval_state": packet["approval_state"],
            "ready_for_operator_review": packet["ready_for_operator_review"],
            "review_requested_at": packet["review_requested_at"],
            "review_completed_at": packet.get("review_completed_at", ""),
            "operator_decision": packet.get("operator_decision", "pending"),
            "operator_notes": packet.get("operator_notes", ""),
            "approved_by": packet.get("approved_by", ""),
            "approved_at": packet.get("approved_at", ""),
            "assigned_operator": packet["assigned_operator"],
            "acting_operator": packet["acting_operator"],
            "operator_display_name": packet["operator_display_name"],
            "operator_action": packet["operator_action"],
            "operator_action_reason": packet["operator_action_reason"],
            "operator_action_at": packet["operator_action_at"],
        }
        packet.setdefault("operator_actions", [])
        packet["operator_actions"].append(
            {
                "mission_id": mission_id,
                "action_type": "assigned",
                "acting_operator": acting_operator,
                "assigned_operator": assigned_operator,
                "operator_display_name": assigned_operator,
                "reason": reason,
                "timestamp": now,
                "metadata": {"approval_state": packet["approval_state"]},
            }
        )
        packet["audit_hash"] = self._hash_packet(packet)
        packet_path = resolve_project_path(self.project_root, bundle["record"]["artifact_paths"]["final_decision_packet_path"])
        packet_path.write_text(json.dumps(packet, indent=2), encoding="utf-8")
        replay_path = resolve_project_path(self.project_root, bundle["record"]["artifact_paths"]["replay_manifest_path"])
        replay = json.loads(replay_path.read_text(encoding="utf-8"))
        replay["approval_lifecycle"] = packet["approval_lifecycle"]
        replay["operator_actions"] = packet["operator_actions"]
        replay["queue_status"] = derive_queue_status(packet)
        replay["transcript"] = list(bundle["transcript"]) + [
            {
                "timestamp": now,
                "agent": "OperatorConsole",
                "message": f"{acting_operator} assigned mission {mission_id} to {assigned_operator}. {reason}",
                "mentions": [],
                "room_id": packet.get("room_id"),
                "payload": {"phase": "operator_assignment", "operator_action": "assigned"},
            }
        ]
        replay_path.write_text(json.dumps(replay, indent=2), encoding="utf-8")
        records = self.load_records()
        updated_records: list[dict[str, object]] = []
        for record in records:
            if record["mission_id"] != mission_id:
                updated_records.append(record)
                continue
            updated = dict(record)
            updated["approval_state"] = packet["approval_state"]
            updated["ready_for_operator_review"] = packet["ready_for_operator_review"]
            updated["review_requested_at"] = packet["review_requested_at"]
            updated["assigned_operator"] = packet["assigned_operator"]
            updated["acting_operator"] = packet["acting_operator"]
            updated["operator_display_name"] = packet["operator_display_name"]
            updated["operator_action"] = packet["operator_action"]
            updated["operator_action_reason"] = packet["operator_action_reason"]
            updated["operator_action_at"] = packet["operator_action_at"]
            updated_records.append(updated)
            history_record_path = resolve_project_path(self.project_root, record["artifact_paths"]["history_record_path"])
            history_record_path.write_text(json.dumps(updated, indent=2), encoding="utf-8")
        self.index_path.write_text(json.dumps(updated_records, indent=2), encoding="utf-8")
        self._mirror_latest_artifacts(
            MissionArtifactPaths(
                diagnostic_report_path=bundle["diagnostic_report_path"],
                risk_gate_report_path=bundle["risk_gate_report_path"],
                repair_report_path=bundle["repair_report_path"],
                strategy_evaluation_report_path=bundle["strategy_evaluation_report_path"],
                promotion_report_path=bundle["promotion_report_path"],
                rollout_report_path=bundle["rollout_report_path"],
                regression_report_path=bundle["regression_report_path"],
                final_decision_packet_path=str(packet_path),
                audit_report_path=bundle["audit_report_path"],
            )
        )
        return self.load_mission_bundle(mission_id)

    def log_replay_action(
        self,
        mission_id: str,
        *,
        acting_operator: str,
        reason: str,
    ) -> dict[str, object]:
        bundle = self.load_mission_bundle(mission_id)
        packet = dict(bundle["decision_packet"])
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        packet["acting_operator"] = acting_operator
        packet["operator_display_name"] = str(packet.get("assigned_operator") or acting_operator)
        packet["operator_action"] = "replayed"
        packet["operator_action_reason"] = reason
        packet["operator_action_at"] = now
        packet["approval_lifecycle"] = {
            **packet.get("approval_lifecycle", {}),
            "acting_operator": packet["acting_operator"],
            "operator_display_name": packet["operator_display_name"],
            "operator_action": packet["operator_action"],
            "operator_action_reason": packet["operator_action_reason"],
            "operator_action_at": packet["operator_action_at"],
        }
        packet.setdefault("operator_actions", [])
        packet["operator_actions"].append(
            {
                "mission_id": mission_id,
                "action_type": "replayed",
                "acting_operator": acting_operator,
                "assigned_operator": str(packet.get("assigned_operator", "")),
                "operator_display_name": packet["operator_display_name"],
                "reason": reason,
                "timestamp": now,
                "metadata": {"approval_state": packet.get("approval_state", "unknown")},
            }
        )
        packet["audit_hash"] = self._hash_packet(packet)

        packet_path = resolve_project_path(self.project_root, bundle["record"]["artifact_paths"]["final_decision_packet_path"])
        packet_path.write_text(json.dumps(packet, indent=2), encoding="utf-8")
        replay_path = resolve_project_path(self.project_root, bundle["record"]["artifact_paths"]["replay_manifest_path"])
        replay = json.loads(replay_path.read_text(encoding="utf-8"))
        replay["approval_lifecycle"] = packet["approval_lifecycle"]
        replay["operator_actions"] = packet["operator_actions"]
        replay["transcript"] = list(bundle["transcript"]) + [
            {
                "timestamp": now,
                "agent": "OperatorConsole",
                "message": f"{acting_operator} replayed mission {mission_id}. {reason}",
                "mentions": [],
                "room_id": packet.get("room_id"),
                "payload": {"phase": "operator_replay", "operator_action": "replayed"},
            }
        ]
        replay_path.write_text(json.dumps(replay, indent=2), encoding="utf-8")

        records = self.load_records()
        updated_records: list[dict[str, object]] = []
        for record in records:
            if record["mission_id"] != mission_id:
                updated_records.append(record)
                continue
            updated = dict(record)
            updated["acting_operator"] = packet["acting_operator"]
            updated["operator_display_name"] = packet["operator_display_name"]
            updated["operator_action"] = packet["operator_action"]
            updated["operator_action_reason"] = packet["operator_action_reason"]
            updated["operator_action_at"] = packet["operator_action_at"]
            updated_records.append(updated)
            history_record_path = resolve_project_path(self.project_root, record["artifact_paths"]["history_record_path"])
            history_record_path.write_text(json.dumps(updated, indent=2), encoding="utf-8")
        self.index_path.write_text(json.dumps(updated_records, indent=2), encoding="utf-8")

        self._mirror_latest_artifacts(
            MissionArtifactPaths(
                diagnostic_report_path=bundle["diagnostic_report_path"],
                risk_gate_report_path=bundle["risk_gate_report_path"],
                repair_report_path=bundle["repair_report_path"],
                strategy_evaluation_report_path=bundle["strategy_evaluation_report_path"],
                promotion_report_path=bundle["promotion_report_path"],
                rollout_report_path=bundle["rollout_report_path"],
                regression_report_path=bundle["regression_report_path"],
                final_decision_packet_path=str(packet_path),
                audit_report_path=bundle["audit_report_path"],
            )
        )
        return self.load_mission_bundle(mission_id)

    def _write_index(self, record: dict[str, object]) -> None:
        self.history_root.mkdir(parents=True, exist_ok=True)
        existing = [item for item in self.load_records() if item["mission_id"] != record["mission_id"]]
        existing.insert(0, record)
        self.index_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")

    def _mirror_latest_artifacts(self, artifacts: MissionArtifactPaths) -> None:
        self.outputs_dir.mkdir(parents=True, exist_ok=True)
        for field_name in (
            "diagnostic_report_path",
            "risk_gate_report_path",
            "repair_report_path",
            "strategy_evaluation_report_path",
            "promotion_report_path",
            "rollout_report_path",
            "regression_report_path",
            "final_decision_packet_path",
            "audit_report_path",
        ):
            source = Path(getattr(artifacts, field_name))
            target = self.outputs_dir / source.name
            shutil.copyfile(source, target)

    def _artifact_paths_for_record(self, artifacts: MissionArtifactPaths) -> dict[str, str]:
        fields = (
            "mission_directory_path",
            "diagnostic_report_path",
            "risk_gate_report_path",
            "repair_report_path",
            "strategy_evaluation_report_path",
            "promotion_report_path",
            "rollout_report_path",
            "regression_report_path",
            "final_decision_packet_path",
            "audit_report_path",
            "replay_manifest_path",
            "history_record_path",
        )
        resolved: dict[str, str] = {}
        for field_name in fields:
            value = Path(getattr(artifacts, field_name))
            try:
                resolved[field_name] = str(value.relative_to(self.project_root))
            except ValueError:
                resolved[field_name] = str(value)
        return resolved

    def _hash_packet(self, packet: dict[str, object]) -> str:
        normalized = {key: value for key, value in packet.items() if key != "audit_hash"}
        serialized = json.dumps(normalized, sort_keys=True, separators=(",", ":"))
        import hashlib

        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
