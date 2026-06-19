from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_utc(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S UTC")


@dataclass
class MissionEvent:
    timestamp: str
    phase: str
    agent: str
    detail: str


@dataclass
class RepairIteration:
    iteration_number: int
    trigger_reason: str
    diagnostic_summary: str
    failure_shape: str
    patch_strategy_used: str
    candidate_strategies: list[str]
    selected_strategy: str
    selection_reason: str
    strategy_rank: int
    iteration_result: str
    risk_gate_feedback: list[str] = field(default_factory=list)
    confidence_label: str = "medium"
    patch_attempt_status: str = "pending"
    patch_result: str = "pending"
    failing_tests: list[str] = field(default_factory=list)


@dataclass
class MissionArtifactPaths:
    mission_directory_path: str = ""
    diagnostic_report_path: str = ""
    risk_gate_report_path: str = ""
    repair_report_path: str = ""
    strategy_evaluation_report_path: str = ""
    promotion_report_path: str = ""
    rollout_report_path: str = ""
    regression_report_path: str = ""
    final_decision_packet_path: str = ""
    audit_report_path: str = ""
    replay_manifest_path: str = ""
    history_record_path: str = ""


@dataclass
class OperatorAction:
    mission_id: str
    action_type: str
    acting_operator: str
    assigned_operator: str
    operator_display_name: str
    reason: str
    timestamp: str
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass
class ApprovalLifecycle:
    approval_state: str
    ready_for_operator_review: bool
    review_requested_at: str
    review_completed_at: str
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


@dataclass
class MissionPolicyState:
    policy_profile: str
    policy_name: str
    policy_outcome: str
    approval_outcome: str
    promotion_outcome: str
    rollout_outcome: str
    resolved_approval_mode: str
    policy_reasons: list[str]
    promotion_reasons: list[str]
    rollout_reasons: list[str]
    policy_config_version: str
    policy_rule_snapshot: dict[str, object]


@dataclass
class MissionContext:
    mission_id: str
    mission_name: str
    scenario_name: str
    room_id: str
    band_mode: str
    branch_name: str
    retry_cap: int
    approval_mode: str = "auto-approve-safe"
    policy_profile: str = "disabled"
    rollout_profile: str = "balanced-rollout"
    started_at: datetime = field(default_factory=utc_now)
    phase_started_at: dict[str, datetime] = field(default_factory=dict)
    phase_completed_at: dict[str, datetime] = field(default_factory=dict)
    artifacts: MissionArtifactPaths = field(default_factory=MissionArtifactPaths)
    retry_history: list[RepairIteration] = field(default_factory=list)
    risk_decisions: list[dict[str, object]] = field(default_factory=list)
    timeline_events: list[MissionEvent] = field(default_factory=list)
    operator_actions: list[OperatorAction] = field(default_factory=list)
    operator_decision: str = "approved"
    operator_notes: str = ""
    approved_by: str = "system:auto-approve"
    approved_at: str = ""
    assigned_operator: str = ""
    acting_operator: str = ""
    operator_display_name: str = ""
    operator_action: str = ""
    operator_action_reason: str = ""
    operator_action_at: str = ""
    approval_state: str = "approved"
    ready_for_operator_review: bool = False
    review_requested_at: str = ""
    review_completed_at: str = ""
    policy_name: str = "disabled-pass-through"
    policy_outcome: str = "passthrough"
    approval_outcome: str = "passthrough"
    promotion_outcome: str = "passthrough"
    resolved_approval_mode: str = "auto-approve-safe"
    policy_reasons: list[str] = field(default_factory=list)
    promotion_reasons: list[str] = field(default_factory=list)
    policy_config_version: str = "1.0"
    policy_rule_snapshot: dict[str, object] = field(default_factory=dict)
    promotion_status: str = "promote_ready"
    promotion_recommendation: str = "Release is ready for promotion under the deterministic safety policy."
    release_risk_score: int = 0
    release_risk_level: str = "low"
    rollout_status: str = "canary_ready"
    rollout_recommendation: str = "Mission is ready for deterministic canary rollout simulation."
    rollout_reasons: list[str] = field(default_factory=list)
    rollout_stage_plan: list[str] = field(default_factory=list)
    rollback_readiness: str = "Ready for rollback simulation."
    target_environment: str = "staging"
    rollout_outcome: str = "canary_ready"
    band_transport_mode: str = "local-simulation"
    band_transport_outcome: str = "local-simulation"
    band_fallback_triggered: bool = False

    def start_phase(self, phase: str, agent: str, detail: str) -> None:
        now = utc_now()
        self.phase_started_at[phase] = now
        self.timeline_events.append(
            MissionEvent(timestamp=format_utc(now), phase=phase, agent=agent, detail=detail)
        )

    def complete_phase(self, phase: str) -> None:
        self.phase_completed_at[phase] = utc_now()

    def start_repair_iteration(
        self,
        *,
        trigger_reason: str,
        diagnostic_summary: str,
        failure_shape: str,
        patch_strategy_used: str,
        candidate_strategies: list[str],
        selected_strategy: str,
        selection_reason: str,
        strategy_rank: int,
        failing_tests: list[str],
        confidence_label: str,
    ) -> RepairIteration:
        iteration = RepairIteration(
            iteration_number=len(self.retry_history) + 1,
            trigger_reason=trigger_reason,
            diagnostic_summary=diagnostic_summary,
            failure_shape=failure_shape,
            patch_strategy_used=patch_strategy_used,
            candidate_strategies=list(candidate_strategies),
            selected_strategy=selected_strategy,
            selection_reason=selection_reason,
            strategy_rank=strategy_rank,
            iteration_result="in_progress",
            confidence_label=confidence_label,
            failing_tests=list(failing_tests),
        )
        self.retry_history.append(iteration)
        return iteration

    def update_repair_iteration(
        self,
        iteration_number: int,
        *,
        iteration_result: str,
        risk_gate_feedback: list[str] | None = None,
        patch_attempt_status: str | None = None,
        patch_result: str | None = None,
    ) -> None:
        for item in self.retry_history:
            if item.iteration_number != iteration_number:
                continue
            item.iteration_result = iteration_result
            if risk_gate_feedback is not None:
                item.risk_gate_feedback = list(risk_gate_feedback)
            if patch_attempt_status is not None:
                item.patch_attempt_status = patch_attempt_status
            if patch_result is not None:
                item.patch_result = patch_result
            break

    def add_risk_decision(self, status: str, blocking_reasons: list[str]) -> None:
        self.risk_decisions.append({"status": status, "blocking_reasons": blocking_reasons})

    def mission_metrics(self) -> dict[str, object]:
        ended_at = utc_now()
        sabotage_start = self.phase_started_at.get("sabotage", self.started_at)
        telemetry_end = self.phase_completed_at.get("telemetry", sabotage_start)
        patch_end = self.phase_completed_at.get("patch", telemetry_end)
        risk_gate_end = self.phase_completed_at.get("risk_gate", patch_end)
        return {
            "started_at": format_utc(self.started_at),
            "ended_at": format_utc(ended_at),
            "time_to_detect_seconds": round(max((telemetry_end - sabotage_start).total_seconds(), 0), 3),
            "time_to_patch_seconds": round(max((patch_end - telemetry_end).total_seconds(), 0), 3),
            "time_in_risk_review_seconds": round(max((risk_gate_end - patch_end).total_seconds(), 0), 3),
            "total_mission_duration_seconds": round(max((ended_at - self.started_at).total_seconds(), 0), 3),
        }

    def timeline_as_list(self) -> list[dict[str, object]]:
        return [asdict(event) for event in self.timeline_events]

    def retries_as_list(self) -> list[dict[str, object]]:
        return [asdict(item) for item in self.retry_history]

    def operator_actions_as_list(self) -> list[dict[str, object]]:
        return [asdict(item) for item in self.operator_actions]

    def repair_summary(self) -> dict[str, object]:
        total_iterations = len(self.retry_history)
        successful = next(
            (item.iteration_number for item in self.retry_history if item.iteration_result == "approved"),
            None,
        )
        if successful == 1:
            outcome = "first_pass_recovery"
        elif successful:
            outcome = "recovered_after_retry"
        elif total_iterations:
            outcome = "failed_after_max_iterations"
        else:
            outcome = "no_repair_attempt"
        return {
            "total_iterations": total_iterations,
            "successful_iteration": successful,
            "repair_outcome": outcome,
            "repair_confidence": self.retry_history[-1].confidence_label if self.retry_history else "low",
            "winning_strategy": (
                next((item.selected_strategy for item in self.retry_history if item.iteration_result == "approved"), None)
                or (self.retry_history[-1].selected_strategy if self.retry_history else "unknown")
            ),
            "fallback_used": any(item.strategy_rank > 1 for item in self.retry_history),
            "failure_shape": self.retry_history[0].failure_shape if self.retry_history else "unknown",
        }

    def log_operator_action(
        self,
        action_type: str,
        *,
        acting_operator: str,
        reason: str,
        assigned_operator: str = "",
        operator_display_name: str = "",
        timestamp: str | None = None,
        metadata: dict[str, object] | None = None,
    ) -> None:
        action_timestamp = timestamp or format_utc(utc_now())
        resolved_assigned = assigned_operator or self.assigned_operator
        resolved_display = operator_display_name or acting_operator or resolved_assigned
        self.acting_operator = acting_operator
        self.assigned_operator = resolved_assigned
        self.operator_display_name = resolved_display
        self.operator_action = action_type
        self.operator_action_reason = reason
        self.operator_action_at = action_timestamp
        self.operator_actions.append(
            OperatorAction(
                mission_id=self.mission_id,
                action_type=action_type,
                acting_operator=acting_operator,
                assigned_operator=resolved_assigned,
                operator_display_name=resolved_display,
                reason=reason,
                timestamp=action_timestamp,
                metadata=dict(metadata or {}),
            )
        )

    def set_approval_pending(
        self,
        approved_by: str = "pending-operator",
        *,
        assigned_operator: str = "",
        request_reason: str = "Mission is ready for operator review.",
    ) -> None:
        requested_at = format_utc(utc_now())
        self.approval_state = "pending_review"
        self.ready_for_operator_review = True
        self.review_requested_at = requested_at
        self.review_completed_at = ""
        self.operator_decision = "pending"
        self.operator_notes = "Awaiting operator review."
        self.approved_by = approved_by
        self.approved_at = ""
        self.log_operator_action(
            "assigned" if assigned_operator else "review_requested",
            acting_operator=approved_by or "mission-control",
            assigned_operator=assigned_operator,
            operator_display_name=assigned_operator or approved_by or "pending-operator",
            reason=request_reason,
            timestamp=requested_at,
            metadata={"approval_state": self.approval_state},
        )

    def assign_operator(self, assigned_operator: str, *, acting_operator: str, reason: str) -> None:
        timestamp = format_utc(utc_now())
        self.assigned_operator = assigned_operator
        self.ready_for_operator_review = True
        if not self.review_requested_at:
            self.review_requested_at = timestamp
        self.log_operator_action(
            "assigned",
            acting_operator=acting_operator,
            assigned_operator=assigned_operator,
            operator_display_name=assigned_operator,
            reason=reason,
            timestamp=timestamp,
            metadata={"approval_state": self.approval_state},
        )

    def set_approval_blocked(self, notes: str, approved_by: str) -> None:
        self.approval_state = "blocked"
        self.ready_for_operator_review = False
        self.review_requested_at = ""
        self.review_completed_at = format_utc(utc_now())
        self.operator_decision = "blocked"
        self.operator_notes = notes
        self.approved_by = approved_by
        self.approved_at = ""
        blocked_at = self.review_completed_at
        self.log_operator_action(
            "commented",
            acting_operator=approved_by,
            assigned_operator=self.assigned_operator,
            operator_display_name=self.assigned_operator or approved_by,
            reason=notes,
            timestamp=blocked_at,
            metadata={"approval_state": self.approval_state},
        )

    def apply_operator_decision(self, decision: str, notes: str, approved_by: str, approved_at: str) -> None:
        self.approval_state = "approved" if decision in {"approve", "approved"} else "rejected"
        self.ready_for_operator_review = False
        if not self.review_requested_at:
            self.review_requested_at = approved_at
        self.review_completed_at = approved_at
        self.operator_decision = decision
        self.operator_notes = notes
        self.approved_by = approved_by
        self.approved_at = approved_at
        self.log_operator_action(
            "approved" if decision in {"approve", "approved"} else "rejected",
            acting_operator=approved_by,
            assigned_operator=self.assigned_operator,
            operator_display_name=self.assigned_operator or approved_by,
            reason=notes,
            timestamp=approved_at,
            metadata={"approval_state": self.approval_state},
        )

    def set_band_transport_state(self, summary: dict[str, object]) -> None:
        self.band_transport_mode = str(summary.get("mode", "local-simulation"))
        self.band_transport_outcome = str(summary.get("outcome", summary.get("status", "local-simulation")))
        self.band_fallback_triggered = bool(summary.get("fallback_triggered", False))

    def approval_lifecycle(self) -> dict[str, object]:
        return asdict(
            ApprovalLifecycle(
                approval_state=self.approval_state,
                ready_for_operator_review=self.ready_for_operator_review,
                review_requested_at=self.review_requested_at,
                review_completed_at=self.review_completed_at,
                operator_decision=self.operator_decision,
                operator_notes=self.operator_notes,
                approved_by=self.approved_by,
                approved_at=self.approved_at,
                assigned_operator=self.assigned_operator,
                acting_operator=self.acting_operator,
                operator_display_name=self.operator_display_name,
                operator_action=self.operator_action,
                operator_action_reason=self.operator_action_reason,
                operator_action_at=self.operator_action_at,
            )
        )

    def set_policy_state(
        self,
        *,
        policy_profile: str,
        policy_name: str,
        policy_outcome: str,
        approval_outcome: str,
        promotion_outcome: str,
        rollout_outcome: str,
        resolved_approval_mode: str,
        policy_reasons: list[str],
        promotion_reasons: list[str],
        rollout_reasons: list[str],
        policy_config_version: str,
        policy_rule_snapshot: dict[str, object],
    ) -> None:
        self.policy_profile = policy_profile
        self.policy_name = policy_name
        self.policy_outcome = policy_outcome
        self.approval_outcome = approval_outcome
        self.promotion_outcome = promotion_outcome
        self.rollout_outcome = rollout_outcome
        self.resolved_approval_mode = resolved_approval_mode
        self.policy_reasons = list(policy_reasons)
        self.promotion_reasons = list(promotion_reasons)
        self.rollout_reasons = list(rollout_reasons)
        self.policy_config_version = policy_config_version
        self.policy_rule_snapshot = dict(policy_rule_snapshot)

    def set_promotion_state(
        self,
        *,
        promotion_status: str,
        promotion_recommendation: str,
        promotion_reasons: list[str],
        release_risk_score: int,
        release_risk_level: str,
    ) -> None:
        self.promotion_status = promotion_status
        self.promotion_recommendation = promotion_recommendation
        self.promotion_reasons = list(promotion_reasons)
        self.release_risk_score = release_risk_score
        self.release_risk_level = release_risk_level

    def set_rollout_state(
        self,
        *,
        target_environment: str,
        rollout_profile: str,
        rollout_status: str,
        rollout_recommendation: str,
        rollout_reasons: list[str],
        rollout_stage_plan: list[str],
        rollback_readiness: str,
    ) -> None:
        self.target_environment = target_environment
        self.rollout_profile = rollout_profile
        self.rollout_status = rollout_status
        self.rollout_outcome = rollout_status
        self.rollout_recommendation = rollout_recommendation
        self.rollout_reasons = list(rollout_reasons)
        self.rollout_stage_plan = list(rollout_stage_plan)
        self.rollback_readiness = rollback_readiness

    def policy_state(self) -> dict[str, object]:
        return asdict(
            MissionPolicyState(
                policy_profile=self.policy_profile,
                policy_name=self.policy_name,
                policy_outcome=self.policy_outcome,
                approval_outcome=self.approval_outcome,
                promotion_outcome=self.promotion_outcome,
                rollout_outcome=self.rollout_outcome,
                resolved_approval_mode=self.resolved_approval_mode,
                policy_reasons=self.policy_reasons,
                promotion_reasons=self.promotion_reasons,
                rollout_reasons=self.rollout_reasons,
                policy_config_version=self.policy_config_version,
                policy_rule_snapshot=self.policy_rule_snapshot,
            )
        )
