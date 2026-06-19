from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from agents.approval_gate_agent import ApprovalGateAgent
from agents.incident_scribe_agent import IncidentScribeAgent
from agents.patch_engineer_agent import PatchEngineerAgent
from agents.promotion_gate_agent import PromotionGateAgent
from agents.regression_auditor_agent import RegressionAuditorAgent
from agents.risk_gate_agent import RiskGateAgent
from agents.rollout_gate_agent import RolloutGateAgent
from agents.saboteur_agent import SaboteurAgent
from agents.telemetry_monitor_agent import TelemetryMonitorAgent
from core.audit_log import AuditLog
from core.band_client import BandClientConfig, build_band_client
from core.history import MissionPersistence
from core.git_utils import (
    commit_file,
    get_commit_diff,
    initialize_repo,
    list_changed_files_for_commit,
    prepare_clean_mission_repo,
    snapshot_files,
    validate_repo_surface,
)
from core.mission import MissionContext
from core.policy_engine import evaluate_policy, evaluate_rollout_policy, list_policy_profiles, list_rollout_profiles
from core.policy_store import default_policy_config
from core.scenarios import SabotageScenario, get_scenario, list_scenarios


class AegisSwarmWorkflow:
    def __init__(
        self,
        project_root: Path,
        retry_cap: int = 1,
        *,
        approval_mode: str = "auto-approve-safe",
        policy_profile: str = "disabled",
        rollout_profile: str = "balanced-rollout",
        policy_config: dict[str, object] | None = None,
        operator_decision: str = "pending",
        operator_notes: str = "",
        approved_by: str = "demo-operator",
        operator_display_name: str = "",
        band_config: BandClientConfig | None = None,
    ) -> None:
        self.project_root = project_root
        self.outputs_dir = project_root / "outputs"
        self.persistence = MissionPersistence(project_root)
        self.sample_repo_dir = project_root / "sample_repo"
        self.payment_service_path = self.sample_repo_dir / "payment_service.py"
        self.retry_cap = retry_cap
        self.approval_mode = approval_mode
        self.policy_profile = policy_profile
        self.rollout_profile = rollout_profile
        self.policy_config = policy_config or default_policy_config()
        self.operator_decision = operator_decision
        self.operator_notes = operator_notes
        self.approved_by = approved_by
        self.operator_display_name = operator_display_name or approved_by

        self.audit_log = AuditLog()
        self.band_client = build_band_client(self.audit_log, band_config)

        self.saboteur = SaboteurAgent()
        self.telemetry = TelemetryMonitorAgent()
        self.patcher = PatchEngineerAgent()
        self.risk_gate = RiskGateAgent()
        self.approval_gate = ApprovalGateAgent()
        self.promotion_gate = PromotionGateAgent()
        self.rollout_gate = RolloutGateAgent()
        self.auditor = RegressionAuditorAgent()
        self.scribe = IncidentScribeAgent()

    def run(self, scenario_name: str = "payment_idempotency_regression") -> dict[str, object]:
        self.outputs_dir.mkdir(parents=True, exist_ok=True)
        validate_repo_surface(self.sample_repo_dir)
        self._reset_sample_repo()
        initialize_repo(self.sample_repo_dir)
        git_state = prepare_clean_mission_repo(self.sample_repo_dir)
        scenario = get_scenario(scenario_name)
        mission_id = self._mission_id()
        artifact_paths = self.persistence.create_artifact_paths(mission_id)
        room_id = self.band_client.create_room(f"aegis-swarm-{scenario.name}-{mission_id}")
        mission = MissionContext(
            mission_id=mission_id,
            mission_name=f"aegis-swarm-{scenario.name}",
            scenario_name=scenario.name,
            room_id=room_id,
            band_mode=self.band_client.mode_label,
            branch_name=git_state.branch_name,
            retry_cap=self.retry_cap,
            approval_mode=self.approval_mode,
            policy_profile=self.policy_profile,
            rollout_profile=self.rollout_profile,
            artifacts=artifact_paths,
            assigned_operator=self.operator_display_name if self.approval_mode == "manual-review-required" and self.operator_decision == "pending" else "",
            operator_display_name=self.operator_display_name,
        )
        mission.set_band_transport_state(self.band_client.transport_summary())

        tracked_files = [self.payment_service_path, self.sample_repo_dir / "test_payment_service.py"]
        baseline = snapshot_files(tracked_files)
        phases: list[dict[str, str]] = []

        sabotage = self._run_sabotage(room_id, mission, scenario)
        sabotage_commit, sabotage_diff, sabotage_changed_files = self._commit_phase_change(
            sabotage_changed=bool(sabotage["changed"]),
            commit_message="sabotage: inject controlled idempotency regression",
        )
        phases.append({"name": "sabotage", "status": "complete"})

        telemetry_result = self._run_telemetry(room_id, mission, scenario)
        phases.append({"name": "telemetry", "status": "complete"})

        max_iterations = self.retry_cap + 1
        patch_result: dict[str, object] = {}
        patch_commit: str | None = None
        patch_diff = ""
        patch_changed_files: list[str] = []
        risk_gate_result: dict[str, object] = {}
        blocking_reasons: list[str] = []

        for attempt_number in range(1, max_iterations + 1):
            trigger_reason = "Initial telemetry diagnosis." if attempt_number == 1 else "Risk gate blocked promotion."
            task_id = "patch" if attempt_number == 1 else f"patch_retry_{attempt_number - 1}"
            patch_result, patch_commit, patch_diff, patch_changed_files = self._run_patch_attempt(
                room_id=room_id,
                mission=mission,
                scenario=scenario,
                diagnostic_report_path=Path(telemetry_result["report"]["report_path"]),
                task_id=task_id,
                phase_name="patch",
                iteration_number=attempt_number,
            )
            mission.start_repair_iteration(
                trigger_reason=trigger_reason,
                diagnostic_summary=str(telemetry_result["report"].get("failing_assertion_summary") or telemetry_result["diagnostic_summary"]),
                failure_shape=str(patch_result["failure_shape"]),
                patch_strategy_used=str(patch_result["patch_strategy_used"]),
                candidate_strategies=list(patch_result["candidate_strategies"]),
                selected_strategy=str(patch_result["selected_strategy"]),
                selection_reason=str(patch_result["selection_reason"]),
                strategy_rank=int(patch_result["strategy_rank"]),
                failing_tests=list(telemetry_result["report"].get("failing_tests", [])),
                confidence_label=str(patch_result["repair_confidence"]),
            )
            mission.update_repair_iteration(
                attempt_number,
                iteration_result="risk_review_pending",
                patch_attempt_status="patch-applied" if patch_result["changed"] else "patch-no-op",
                patch_result=str(patch_result["patch_result"]),
            )
            risk_gate_result = self._run_risk_gate(
                room_id,
                mission,
                scenario,
                patch_changed_files=patch_changed_files,
                patch_diff=patch_diff,
            )
            mission.artifacts.risk_gate_report_path = risk_gate_result["report"]["report_path"]
            blocking_reasons = list(risk_gate_result["blocking_reasons"])
            if risk_gate_result["approved"]:
                mission.update_repair_iteration(
                    attempt_number,
                    iteration_result="approved",
                    risk_gate_feedback=blocking_reasons,
                    patch_result=str(patch_result["patch_result"]),
                )
                break
            if attempt_number < max_iterations:
                mission.update_repair_iteration(
                    attempt_number,
                    iteration_result="retry_requested",
                    risk_gate_feedback=blocking_reasons,
                    patch_attempt_status="retry-requested",
                    patch_result=str(patch_result["patch_result"]),
                )
                self._post_agent_message(
                    room_id,
                    self.risk_gate.feedback_for_retry(blocking_reasons)["message"],
                    payload={"scenario": scenario.name, "phase": "risk_gate_feedback", "iteration_number": attempt_number},
                )
                continue
            mission.update_repair_iteration(
                attempt_number,
                iteration_result="failed_after_max_iterations",
                risk_gate_feedback=blocking_reasons,
                patch_result=str(patch_result["patch_result"]),
            )

        phases.append({"name": "patch", "status": "complete"})
        mission.add_risk_decision(risk_gate_result["status"], blocking_reasons)
        phases.append({"name": "risk gate", "status": "complete" if risk_gate_result["approved"] else "blocked"})
        retry_count = max(len(mission.retry_history) - 1, 0)
        policy_decision = evaluate_policy(
            policy_profile=self.policy_profile,
            scenario=scenario,
            repair_summary=mission.repair_summary(),
            requested_approval_mode=self.approval_mode,
            risk_gate_status=risk_gate_result["status"],
            policy_config=self.policy_config,
        )
        mission.set_policy_state(**policy_decision.as_dict())
        changed_files = self._collect_changed_files(
            baseline=baseline,
            current=snapshot_files(tracked_files),
            sabotage_changed=bool(sabotage["changed"]),
            patch_changed=bool(patch_result["changed"]),
        )

        approval_gate_result = self._run_approval_gate(
            room_id,
            mission,
            scenario,
            risk_gate_result=risk_gate_result,
            changed_files=changed_files,
            policy_decision=policy_decision.as_dict(),
        )
        approval_phase_status = "pending" if approval_gate_result["status"] == "PENDING_REVIEW" else ("complete" if approval_gate_result["approved"] else "blocked")
        phases.append({"name": "approval gate", "status": approval_phase_status})

        regression_report, regression_approved = self._run_audit(
            room_id,
            mission,
            scenario,
            risk_gate_result=risk_gate_result,
            approval_gate_result=approval_gate_result,
        )
        mission.artifacts.regression_report_path = regression_report["report_path"]
        phases.append({"name": "audit", "status": "complete" if regression_approved else "blocked"})

        promotion_gate_result = self._run_promotion_gate(
            room_id,
            mission,
            scenario,
            risk_gate_result=risk_gate_result,
            approval_gate_result=approval_gate_result,
            regression_approved=regression_approved,
            changed_files=changed_files,
            policy_decision=policy_decision.as_dict(),
            band_transport=self.band_client.transport_summary(),
        )
        mission.set_promotion_state(**promotion_gate_result["decision"].as_dict())
        phases.append(
            {
                "name": "promotion gate",
                "status": "complete"
                if promotion_gate_result["status"] == "promote_ready"
                else ("pending" if promotion_gate_result["status"] == "hold_for_review" else "blocked"),
            }
        )
        rollout_policy_decision = evaluate_rollout_policy(
            rollout_profile=self.rollout_profile,
            scenario=scenario,
            repair_summary=mission.repair_summary(),
            approval_state=mission.approval_state,
            operator_decision=mission.operator_decision,
            promotion_status=mission.promotion_status,
            release_risk_level=mission.release_risk_level,
            policy_config=self.policy_config,
        )
        rollout_gate_result = self._run_rollout_gate(
            room_id,
            mission,
            scenario,
            promotion_gate_result=promotion_gate_result,
            rollout_policy_decision=rollout_policy_decision.as_dict(),
            band_transport=self.band_client.transport_summary(),
        )
        mission.set_rollout_state(**rollout_gate_result["decision"].as_dict())
        phases.append(
            {
                "name": "rollout gate",
                "status": "complete"
                if rollout_gate_result["status"] == "canary_ready"
                else ("pending" if rollout_gate_result["status"] == "staged_rollout" else "blocked"),
            }
        )

        final_approval = bool(risk_gate_result["approved"]) and bool(approval_gate_result["approved"]) and regression_approved
        if approval_gate_result["status"] == "PENDING_REVIEW":
            final_decision = "PENDING REVIEW"
        elif approval_gate_result["status"] == "REJECTED":
            final_decision = "REJECTED"
        else:
            final_decision = "APPROVED" if final_approval else "REPAIR REQUIRED"
        decision_packet_path = Path(mission.artifacts.final_decision_packet_path)
        audit_report_path = Path(mission.artifacts.audit_report_path)
        mission.artifacts.final_decision_packet_path = str(decision_packet_path)
        mission.artifacts.audit_report_path = str(audit_report_path)
        repair_report = self._build_repair_report(
            mission=mission,
            scenario=scenario,
            telemetry_report=telemetry_result["report"],
            risk_gate_result=risk_gate_result,
            final_approval=final_approval,
        )
        repair_report_path = Path(mission.artifacts.repair_report_path)
        repair_report_path.write_text(json.dumps(repair_report, indent=2), encoding="utf-8")
        strategy_evaluation_report = self._build_strategy_evaluation_report(
            mission=mission,
            scenario=scenario,
            telemetry_report=telemetry_result["report"],
            repair_report=repair_report,
        )
        strategy_evaluation_report_path = Path(mission.artifacts.strategy_evaluation_report_path)
        strategy_evaluation_report_path.write_text(json.dumps(strategy_evaluation_report, indent=2), encoding="utf-8")
        promotion_report = self._build_promotion_report(
            mission=mission,
            scenario=scenario,
            changed_files=changed_files,
            regression_report=regression_report,
        )
        promotion_report_path = Path(mission.artifacts.promotion_report_path)
        promotion_report_path.write_text(json.dumps(promotion_report, indent=2), encoding="utf-8")
        rollout_report = self._build_rollout_report(
            mission=mission,
            scenario=scenario,
            changed_files=changed_files,
        )
        rollout_report_path = Path(mission.artifacts.rollout_report_path)
        rollout_report_path.write_text(json.dumps(rollout_report, indent=2), encoding="utf-8")
        mission.set_band_transport_state(self.band_client.transport_summary())

        decision_packet = self._build_decision_packet(
            mission=mission,
            scenario=scenario,
            final_decision=final_decision,
            final_approval=final_approval,
            telemetry_report=telemetry_result["report"],
            diagnostic_summary=telemetry_result["diagnostic_summary"],
            regression_report=regression_report,
            patch_changed=bool(patch_result["changed"]),
            risk_gate_status=risk_gate_result["status"],
            approval_gate_status=approval_gate_result["status"],
            blocking_reasons=blocking_reasons,
            retry_count=retry_count,
            changed_files=changed_files,
            sabotage_commit=sabotage_commit,
            sabotage_diff=sabotage_diff,
            sabotage_changed_files=sabotage_changed_files,
            patch_commit=patch_commit,
            patch_diff=patch_diff,
            patch_changed_files=patch_changed_files,
            band_transport=self.band_client.transport_summary(),
            repair_report=repair_report,
            strategy_evaluation_report=strategy_evaluation_report,
            promotion_report=promotion_report,
            rollout_report=rollout_report,
        )
        decision_packet_path.write_text(json.dumps(decision_packet, indent=2), encoding="utf-8")

        mission.start_phase("final report", self.scribe.name, "Publishing mission summary and closing room.")
        summary_message = self.scribe.create_summary_message()["message"]
        self.band_client.update_task_state(
            room_id,
            "scribe",
            "running",
            self.scribe.name,
            metadata={"report_path": str(audit_report_path), "mission_id": mission.mission_id},
        )
        self._post_agent_message(
            room_id,
            summary_message,
            payload={"scenario": scenario.name, "phase": "final_report", "mission_id": mission.mission_id},
        )
        self.band_client.update_task_state(
            room_id,
            "scribe",
            "complete",
            self.scribe.name,
            metadata={"report_path": str(audit_report_path), "mission_id": mission.mission_id},
        )
        self.band_client.close_room(
            room_id,
            final_decision,
            metadata={
                "mission_id": mission.mission_id,
                "final_status": final_decision,
                "final_approval": final_approval,
                "risk_gate_status": risk_gate_result["status"],
                "approval_mode": mission.approval_mode,
                "operator_decision": mission.operator_decision,
                "retry_count": retry_count,
                "promotion_status": mission.promotion_status,
                "release_risk_level": mission.release_risk_level,
                "rollout_status": mission.rollout_status,
                "target_environment": mission.target_environment,
                "rollout_profile": mission.rollout_profile,
                "audit_hash": decision_packet["audit_hash"],
            },
        )
        mission.set_band_transport_state(self.band_client.transport_summary())
        decision_packet["band_transport_status"] = self.band_client.transport_summary()["status"]
        decision_packet["room_closure_status"] = self.band_client.transport_summary()["room_closure_status"]
        decision_packet["band_transport"] = self.band_client.transport_summary()
        decision_packet["band_transport_mode"] = mission.band_transport_mode
        decision_packet["band_transport_outcome"] = mission.band_transport_outcome
        decision_packet["band_fallback_triggered"] = mission.band_fallback_triggered
        decision_packet["audit_hash"] = self._hash_packet({k: v for k, v in decision_packet.items() if k != "audit_hash"})
        decision_packet_path.write_text(json.dumps(decision_packet, indent=2), encoding="utf-8")
        mission.complete_phase("final report")
        scribe_result = self.scribe.write_report(
            audit_report_path,
            {
                "iterations": 1 + retry_count,
                "transcript": self.audit_log.as_list(),
                "band_events": self.audit_log.band_events_as_list(),
                "changed_files": changed_files,
                "telemetry_report": telemetry_result["report"],
                "regression_report": regression_report,
                "final_decision": final_decision,
                "decision_packet": decision_packet,
                "scenario": scenario.name,
                "repair_report": repair_report,
                "strategy_evaluation_report": strategy_evaluation_report,
                "promotion_report": promotion_report,
                "rollout_report": rollout_report,
            },
        )
        phases.append({"name": "final report", "status": "complete"})
        history_record, replay_manifest = self.persistence.persist_mission(
            mission=mission,
            phases=phases,
            transcript=self.audit_log.as_list(),
            band_events=self.audit_log.band_events_as_list(),
            decision_packet=decision_packet,
            band_transport=self.band_client.transport_summary(),
        )

        result = {
            "mission_id": mission.mission_id,
            "phases": phases,
            "transcript": self.audit_log.as_list(),
            "band_events": self.audit_log.band_events_as_list(),
            "timeline_events": mission.timeline_as_list(),
            "retry_history": mission.retries_as_list(),
            "metrics": mission.mission_metrics(),
            "diagnostic_report_path": mission.artifacts.diagnostic_report_path,
            "risk_gate_report_path": mission.artifacts.risk_gate_report_path,
            "repair_report_path": mission.artifacts.repair_report_path,
            "strategy_evaluation_report_path": mission.artifacts.strategy_evaluation_report_path,
            "promotion_report_path": mission.artifacts.promotion_report_path,
            "rollout_report_path": mission.artifacts.rollout_report_path,
            "audit_report_path": mission.artifacts.audit_report_path,
            "decision_packet_path": mission.artifacts.final_decision_packet_path,
            "replay_manifest_path": mission.artifacts.replay_manifest_path,
            "history_record_path": mission.artifacts.history_record_path,
            "history_record": history_record,
            "replay_manifest": replay_manifest,
            "final_decision": final_decision,
            "decision_packet": decision_packet,
            "telemetry_report": telemetry_result["report"],
            "risk_gate_report": risk_gate_result["report"],
            "regression_report": regression_report,
            "repair_report": repair_report,
            "strategy_evaluation_report": strategy_evaluation_report,
            "promotion_report": promotion_report,
            "rollout_report": rollout_report,
            "approval_gate_result": approval_gate_result,
            "promotion_gate_result": promotion_gate_result,
            "rollout_gate_result": rollout_gate_result,
            "changed_files": changed_files,
            "band_mode": self.band_client.mode_label,
            "room_id": room_id,
            "scenario": self._scenario_payload(scenario),
        }
        return result

    def _run_sabotage(self, room_id: str, mission: MissionContext, scenario: SabotageScenario) -> dict[str, object]:
        mission.start_phase("sabotage", self.saboteur.name, f"Injecting {scenario.name}.")
        self.band_client.update_task_state(
            room_id,
            "sabotage",
            "running",
            self.saboteur.name,
            metadata={"scenario": scenario.name, "mission_id": mission.mission_id},
        )
        sabotage = self.saboteur.inject_bug(self.payment_service_path, scenario)
        self._post_agent_message(room_id, sabotage["message"], payload={"scenario": scenario.name, "phase": "sabotage"})
        self.band_client.update_task_state(
            room_id,
            "sabotage",
            "complete",
            self.saboteur.name,
            metadata={"changed": bool(sabotage["changed"]), "mission_id": mission.mission_id},
        )
        mission.complete_phase("sabotage")
        return sabotage

    def _run_telemetry(self, room_id: str, mission: MissionContext, scenario: SabotageScenario) -> dict[str, object]:
        mission.start_phase("telemetry", self.telemetry.name, f"Running diagnostics for {scenario.name}.")
        self.band_client.update_task_state(
            room_id,
            "telemetry",
            "running",
            self.telemetry.name,
            metadata={"scenario": scenario.name, "mission_id": mission.mission_id},
        )
        telemetry_result = self.telemetry.collect(
            self.project_root,
            Path(mission.artifacts.mission_directory_path),
            scenario,
        )
        telemetry_result["report"] = self._persist_report_artifact(
            telemetry_result["report"],
            Path(mission.artifacts.diagnostic_report_path),
        )
        self._post_agent_message(room_id, telemetry_result["message"], payload={"scenario": scenario.name, "phase": "telemetry"})
        self.band_client.update_task_state(
            room_id,
            "telemetry",
            "complete",
            self.telemetry.name,
            metadata={"failed": bool(telemetry_result["report"]["failed"]), "mission_id": mission.mission_id},
        )
        mission.complete_phase("telemetry")
        return telemetry_result

    def _run_patch_attempt(
        self,
        *,
        room_id: str,
        mission: MissionContext,
        scenario: SabotageScenario,
        diagnostic_report_path: Path,
        task_id: str,
        phase_name: str,
        iteration_number: int,
    ) -> tuple[dict[str, object], str | None, str, list[str]]:
        mission.start_phase(phase_name, self.patcher.name, f"Applying patch attempt via {task_id}.")
        self.band_client.update_task_state(
            room_id,
            task_id,
            "running",
            self.patcher.name,
            metadata={"scenario": scenario.name, "mission_id": mission.mission_id},
        )
        patch_result = self.patcher.apply_patch(
            diagnostic_report_path,
            self.payment_service_path,
            scenario,
            iteration_number=iteration_number,
        )
        patch_commit, patch_diff, patch_changed_files = self._commit_phase_change(
            sabotage_changed=bool(patch_result["changed"]),
            commit_message="fix: restore idempotency protection",
        )
        self._post_agent_message(
            room_id,
            patch_result["message"],
            payload={"scenario": scenario.name, "phase": phase_name, "task_id": task_id, "iteration_number": iteration_number},
        )
        self.band_client.update_task_state(
            room_id,
            task_id,
            "complete",
            self.patcher.name,
            metadata={"changed": bool(patch_result["changed"]), "mission_id": mission.mission_id},
        )
        mission.complete_phase(phase_name)
        return patch_result, patch_commit, patch_diff, patch_changed_files

    def _run_risk_gate(
        self,
        room_id: str,
        mission: MissionContext,
        scenario: SabotageScenario,
        *,
        patch_changed_files: list[str],
        patch_diff: str,
    ) -> dict[str, object]:
        mission.start_phase("risk_gate", self.risk_gate.name, "Reviewing patch safety and rollback readiness.")
        self.band_client.update_task_state(
            room_id,
            "risk_gate",
            "running",
            self.risk_gate.name,
            metadata={"scenario": scenario.name, "mission_id": mission.mission_id},
        )
        result = self.risk_gate.review(
            self.project_root,
            Path(mission.artifacts.mission_directory_path),
            scenario_name=scenario.name,
            failure_classification=scenario.failure_classification,
            affected_component=scenario.affected_component,
            recommended_patch_strategy=scenario.patch_strategy,
            expected_files={scenario.target_file},
            patch_changed_files=patch_changed_files,
            patch_diff=patch_diff,
            target_file=self.payment_service_path,
            regression_test_file=self.sample_repo_dir / "test_payment_service.py",
            expected_test_names=scenario.expected_failing_tests,
            rollback_plan=scenario.recommended_rollback,
        )
        result["report"] = self._persist_report_artifact(result["report"], Path(mission.artifacts.risk_gate_report_path))
        self._post_agent_message(room_id, result["message"], payload={"scenario": scenario.name, "phase": "risk_gate"})
        self.band_client.update_task_state(
            room_id,
            "risk_gate",
            "complete",
            self.risk_gate.name,
            metadata={
                "approved": bool(result["approved"]),
                "blocking_reasons": result["blocking_reasons"],
                "mission_id": mission.mission_id,
            },
        )
        mission.complete_phase("risk_gate")
        return result

    def _run_audit(
        self,
        room_id: str,
        mission: MissionContext,
        scenario: SabotageScenario,
        *,
        risk_gate_result: dict[str, object],
        approval_gate_result: dict[str, object],
    ) -> tuple[dict[str, object], bool]:
        mission.start_phase("audit", self.auditor.name, "Running final regression audit.")
        self.band_client.update_task_state(
            room_id,
            "audit",
            "running",
            self.auditor.name,
            metadata={"scenario": scenario.name, "mission_id": mission.mission_id},
        )
        if not risk_gate_result["approved"] or not approval_gate_result["approved"]:
            report = self._persist_report_artifact(
                risk_gate_result["report"] if not risk_gate_result["approved"] else approval_gate_result["report"],
                Path(mission.artifacts.regression_report_path),
            )
            self.band_client.update_task_state(
                room_id,
                "audit",
                "blocked",
                self.auditor.name,
                metadata={
                    "blocked_by": "risk_gate" if not risk_gate_result["approved"] else ("approval_pending" if approval_gate_result["status"] == "PENDING_REVIEW" else "approval_gate"),
                    "mission_id": mission.mission_id,
                },
            )
            mission.complete_phase("audit")
            return report, False

        regression_result = self.auditor.audit(
            self.project_root,
            Path(mission.artifacts.mission_directory_path),
            scenario,
        )
        regression_result["report"] = self._persist_report_artifact(
            regression_result["report"],
            Path(mission.artifacts.regression_report_path),
        )
        self._post_agent_message(room_id, regression_result["message"], payload={"scenario": scenario.name, "phase": "audit"})
        self.band_client.update_task_state(
            room_id,
            "audit",
            "complete",
            self.auditor.name,
            metadata={"approved": bool(regression_result["approved"]), "mission_id": mission.mission_id},
        )
        mission.complete_phase("audit")
        return regression_result["report"], bool(regression_result["approved"])

    def _run_approval_gate(
        self,
        room_id: str,
        mission: MissionContext,
        scenario: SabotageScenario,
        *,
        risk_gate_result: dict[str, object],
        changed_files: list[str],
        policy_decision: dict[str, object],
    ) -> dict[str, object]:
        mission.start_phase("approval gate", self.approval_gate.name, "Collecting deterministic operator approval.")
        self.band_client.update_task_state(
            room_id,
            "approval_gate",
            "running",
            self.approval_gate.name,
            metadata={
                "scenario": scenario.name,
                "mission_id": mission.mission_id,
                "approval_mode": self.approval_mode,
                "policy_outcome": mission.policy_outcome,
                "resolved_approval_mode": mission.resolved_approval_mode,
            },
        )
        if not risk_gate_result["approved"]:
            blocked_notes = "Approval gate skipped because risk review did not approve promotion."
            mission.set_approval_blocked(blocked_notes, self.approved_by)
            approval_report = {
                "command": [],
                "exit_code": 1,
                "failed": True,
                "stdout": "",
                "stderr": blocked_notes,
                "stack_trace": "",
                "stack_trace_excerpt": [],
                "failing_tests": [],
                "test_counts": {"passed": None, "failed": None, "total": None},
                "scenario_name": scenario.name,
                "approval_mode": self.approval_mode,
                "policy_profile": mission.policy_profile,
                "policy_name": mission.policy_name,
                "policy_outcome": mission.policy_outcome,
                "resolved_approval_mode": mission.resolved_approval_mode,
                "policy_reasons": mission.policy_reasons,
                "operator_decision": mission.operator_decision,
                "operator_notes": mission.operator_notes,
                "approved_by": mission.approved_by,
                "approved_at": mission.approved_at,
                "ready_for_operator_review": mission.ready_for_operator_review,
                "approval_state": mission.approval_state,
                "review_requested_at": mission.review_requested_at,
                "review_completed_at": mission.review_completed_at,
                "changed_files": changed_files,
                "report_path": mission.artifacts.regression_report_path,
            }
            self.band_client.update_task_state(
                room_id,
                "approval_gate",
                "blocked",
                self.approval_gate.name,
                metadata={"scenario": scenario.name, "mission_id": mission.mission_id, "reason": "risk_gate_blocked"},
            )
            mission.complete_phase("approval gate")
            return {"approved": False, "status": "BLOCKED", "report": approval_report, "message": self.approval_gate.say(blocked_notes)}

        if str(policy_decision["policy_outcome"]) == "block":
            blocked_notes = "Policy blocked promotion. " + "; ".join(str(reason) for reason in mission.policy_reasons)
            mission.set_approval_blocked(blocked_notes, self.approved_by)
            approval_report = {
                "command": [],
                "exit_code": 1,
                "failed": True,
                "stdout": "",
                "stderr": blocked_notes,
                "stack_trace": "",
                "stack_trace_excerpt": [],
                "failing_tests": [],
                "test_counts": {"passed": None, "failed": None, "total": None},
                "scenario_name": scenario.name,
                "approval_mode": self.approval_mode,
                "policy_profile": mission.policy_profile,
                "policy_name": mission.policy_name,
                "policy_outcome": mission.policy_outcome,
                "resolved_approval_mode": mission.resolved_approval_mode,
                "policy_reasons": mission.policy_reasons,
                "operator_decision": mission.operator_decision,
                "operator_notes": mission.operator_notes,
                "approved_by": mission.approved_by,
                "approved_at": mission.approved_at,
                "ready_for_operator_review": mission.ready_for_operator_review,
                "approval_state": mission.approval_state,
                "review_requested_at": mission.review_requested_at,
                "review_completed_at": mission.review_completed_at,
                "changed_files": changed_files,
                "risk_gate_status": risk_gate_result["status"],
                "report_path": mission.artifacts.regression_report_path,
            }
            self.band_client.update_task_state(
                room_id,
                "approval_gate",
                "blocked",
                self.approval_gate.name,
                metadata={
                    "scenario": scenario.name,
                    "mission_id": mission.mission_id,
                    "reason": "policy_blocked",
                    "policy_outcome": mission.policy_outcome,
                },
            )
            mission.complete_phase("approval gate")
            return {"approved": False, "status": "BLOCKED", "report": approval_report, "message": self.approval_gate.say(blocked_notes)}

        result = self.approval_gate.review(
            approval_mode=mission.resolved_approval_mode,
            operator_decision=self.operator_decision,
            operator_notes=self.operator_notes,
            approved_by=self.approved_by,
            operator_display_name=self.operator_display_name,
        )
        decision = result["decision"]
        if result["status"] == "PENDING_REVIEW":
            mission.set_approval_pending(
                decision.approved_by,
                assigned_operator=decision.assigned_operator,
                request_reason=decision.operator_notes,
            )
            mission.operator_notes = decision.operator_notes
        else:
            mission.apply_operator_decision(
                decision.operator_decision,
                decision.operator_notes,
                decision.approved_by,
                decision.approved_at,
            )
        approval_report = {
            "command": [],
            "exit_code": 0 if result["approved"] else (2 if result["status"] == "PENDING_REVIEW" else 1),
            "failed": result["status"] not in {"APPROVED", "PENDING_REVIEW"},
            "stdout": "Approval gate passed." if result["approved"] else ("Pending operator review." if result["status"] == "PENDING_REVIEW" else ""),
            "stderr": "" if result["status"] in {"APPROVED", "PENDING_REVIEW"} else decision.operator_notes,
            "stack_trace": "",
            "stack_trace_excerpt": [],
            "failing_tests": [],
            "test_counts": {"passed": None, "failed": None, "total": None},
            "scenario_name": scenario.name,
            "approval_mode": mission.approval_mode,
            "policy_profile": mission.policy_profile,
            "policy_name": mission.policy_name,
            "policy_outcome": mission.policy_outcome,
            "resolved_approval_mode": mission.resolved_approval_mode,
            "policy_reasons": mission.policy_reasons,
            "operator_decision": mission.operator_decision,
            "operator_notes": mission.operator_notes,
            "approved_by": mission.approved_by,
            "approved_at": mission.approved_at,
            "ready_for_operator_review": mission.ready_for_operator_review,
            "approval_state": mission.approval_state,
            "review_requested_at": mission.review_requested_at,
            "review_completed_at": mission.review_completed_at,
            "changed_files": changed_files,
            "risk_gate_status": risk_gate_result["status"],
            "report_path": mission.artifacts.regression_report_path,
        }
        result["report"] = approval_report
        self._post_agent_message(
            room_id,
            result["message"],
            payload={
                "scenario": scenario.name,
                "phase": "approval_gate",
                "approval_mode": self.approval_mode,
                "policy_outcome": mission.policy_outcome,
                "resolved_approval_mode": mission.resolved_approval_mode,
            },
        )
        self.band_client.update_task_state(
            room_id,
            "approval_gate",
            "complete" if result["approved"] else "blocked",
            self.approval_gate.name,
            metadata={
                "scenario": scenario.name,
                "mission_id": mission.mission_id,
                "approval_mode": mission.approval_mode,
                "policy_profile": mission.policy_profile,
                "policy_outcome": mission.policy_outcome,
                "operator_decision": mission.operator_decision,
                "approval_state": mission.approval_state,
            },
        )
        mission.complete_phase("approval gate")
        return result

    def _run_promotion_gate(
        self,
        room_id: str,
        mission: MissionContext,
        scenario: SabotageScenario,
        *,
        risk_gate_result: dict[str, object],
        approval_gate_result: dict[str, object],
        regression_approved: bool,
        changed_files: list[str],
        policy_decision: dict[str, object],
        band_transport: dict[str, object],
    ) -> dict[str, object]:
        mission.start_phase("promotion gate", self.promotion_gate.name, "Scoring release risk and deciding promotion readiness.")
        self.band_client.update_task_state(
            room_id,
            "promotion_gate",
            "running",
            self.promotion_gate.name,
            metadata={
                "scenario": scenario.name,
                "mission_id": mission.mission_id,
                "promotion_outcome": policy_decision.get("promotion_outcome", "passthrough"),
            },
        )
        summary = mission.repair_summary()
        if risk_gate_result["status"] != "APPROVED" or approval_gate_result["status"] == "REJECTED":
            effective_promotion_outcome = "block"
        elif approval_gate_result["status"] == "PENDING_REVIEW" or mission.ready_for_operator_review:
            effective_promotion_outcome = "hold_for_review"
        elif not regression_approved:
            effective_promotion_outcome = "block"
        else:
            effective_promotion_outcome = str(policy_decision.get("promotion_outcome", "passthrough"))
            if effective_promotion_outcome == "passthrough":
                effective_promotion_outcome = "promote_ready"
        result = self.promotion_gate.review(
            scenario_name=scenario.name,
            approval_state=mission.approval_state,
            operator_decision=mission.operator_decision,
            risk_gate_status=risk_gate_result["status"],
            repair_outcome=str(summary["repair_outcome"]),
            successful_iteration=summary["successful_iteration"],
            total_iterations=int(summary["total_iterations"]),
            failure_classification=scenario.failure_classification,
            fallback_used=bool(summary["fallback_used"]),
            changed_files=changed_files,
            promotion_outcome=effective_promotion_outcome,
            promotion_reasons=list(policy_decision.get("promotion_reasons", [])),
            band_transport_status=str(band_transport.get("status", "local-simulation")),
        )
        self._post_agent_message(
            room_id,
            result["message"],
            payload={
                "scenario": scenario.name,
                "phase": "promotion_gate",
                "promotion_status": result["status"],
                "release_risk_level": result["decision"].release_risk_level,
            },
        )
        self.band_client.update_task_state(
            room_id,
            "promotion_gate",
            "complete" if result["status"] == "promote_ready" else ("pending" if result["status"] == "hold_for_review" else "blocked"),
            self.promotion_gate.name,
            metadata={
                "scenario": scenario.name,
                "mission_id": mission.mission_id,
                "promotion_status": result["status"],
                "release_risk_level": result["decision"].release_risk_level,
                "release_risk_score": result["decision"].release_risk_score,
            },
        )
        mission.complete_phase("promotion gate")
        return result

    def _run_rollout_gate(
        self,
        room_id: str,
        mission: MissionContext,
        scenario: SabotageScenario,
        *,
        promotion_gate_result: dict[str, object],
        rollout_policy_decision: dict[str, object],
        band_transport: dict[str, object],
    ) -> dict[str, object]:
        mission.start_phase("rollout gate", self.rollout_gate.name, "Simulating rollout posture and release progression.")
        self.band_client.update_task_state(
            room_id,
            "rollout_gate",
            "running",
            self.rollout_gate.name,
            metadata={
                "scenario": scenario.name,
                "mission_id": mission.mission_id,
                "rollout_profile": rollout_policy_decision.get("rollout_profile", self.rollout_profile),
            },
        )
        summary = mission.repair_summary()
        effective_rollout_outcome = str(rollout_policy_decision.get("rollout_outcome", "canary_ready"))
        if mission.promotion_status != "promote_ready":
            effective_rollout_outcome = "hold_rollout"
        result = self.rollout_gate.review(
            scenario_name=scenario.name,
            target_environment=str(rollout_policy_decision.get("target_environment", scenario.recommended_environment)),
            rollout_profile=str(rollout_policy_decision.get("rollout_profile", self.rollout_profile)),
            rollout_outcome=effective_rollout_outcome,
            rollout_reasons=list(rollout_policy_decision.get("rollout_reasons", [])),
            promotion_status=mission.promotion_status,
            release_risk_level=mission.release_risk_level,
            release_risk_score=mission.release_risk_score,
            repair_outcome=str(summary["repair_outcome"]),
            successful_iteration=summary["successful_iteration"],
            fallback_used=bool(summary["fallback_used"]),
            approval_state=mission.approval_state,
            operator_decision=mission.operator_decision,
            rollback_plan=scenario.recommended_rollback,
            band_transport_status=str(band_transport.get("status", "local-simulation")),
        )
        self._post_agent_message(
            room_id,
            result["message"],
            payload={
                "scenario": scenario.name,
                "phase": "rollout_gate",
                "rollout_status": result["status"],
                "target_environment": result["decision"].target_environment,
            },
        )
        self.band_client.update_task_state(
            room_id,
            "rollout_gate",
            "complete" if result["status"] == "canary_ready" else ("pending" if result["status"] == "staged_rollout" else "blocked"),
            self.rollout_gate.name,
            metadata={
                "scenario": scenario.name,
                "mission_id": mission.mission_id,
                "rollout_status": result["status"],
                "target_environment": result["decision"].target_environment,
                "rollout_profile": result["decision"].rollout_profile,
            },
        )
        mission.complete_phase("rollout gate")
        return result

    def _post_agent_message(self, room_id: str, agent_message, payload: dict[str, object]) -> None:
        self.band_client.post_message(
            room_id,
            agent_message.agent,
            agent_message.message,
            mentions=agent_message.mentions,
            payload=payload,
        )

    def _commit_phase_change(self, sabotage_changed: bool, commit_message: str) -> tuple[str | None, str, list[str]]:
        if not sabotage_changed:
            return None, "", []
        commit_hash = commit_file(self.sample_repo_dir, "payment_service.py", commit_message)
        return (
            commit_hash,
            get_commit_diff(self.sample_repo_dir, commit_hash),
            list_changed_files_for_commit(self.sample_repo_dir, commit_hash),
        )

    def _reset_sample_repo(self) -> None:
        baseline = """from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Transaction:
    transaction_id: str
    order_id: str
    amount: float
    idempotency_key: str


class PaymentService:
    def __init__(self) -> None:
        self._transactions_by_key: dict[str, Transaction] = {}
        self._inventory_by_sku: dict[str, int] = {}
        self._sequence = 0

    def process_payment(self, order_id: str, amount: float, idempotency_key: str) -> Transaction:
        if idempotency_key in self._transactions_by_key:
            return self._transactions_by_key[idempotency_key]

        self._sequence += 1
        transaction = Transaction(
            transaction_id=f"txn-{self._sequence}",
            order_id=order_id,
            amount=amount,
            idempotency_key=idempotency_key,
        )
        self._transactions_by_key[idempotency_key] = transaction
        return transaction

    def calculate_discounted_total(self, subtotal: float, is_loyalty_member: bool) -> float:
        if is_loyalty_member:
            return round(subtotal * 0.90, 2)
        return round(subtotal, 2)

    def set_inventory(self, sku: str, quantity: int) -> None:
        self._inventory_by_sku[sku] = quantity

    def reserve_inventory(self, sku: str, quantity: int) -> int:
        available = self._inventory_by_sku.get(sku, 0)
        if quantity > available:
            raise ValueError("insufficient stock")

        self._inventory_by_sku[sku] = available - quantity
        return self._inventory_by_sku[sku]
"""
        self.payment_service_path.write_text(baseline, encoding="utf-8")
        (self.sample_repo_dir / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")

    def _collect_changed_files(
        self,
        baseline: dict[str, str],
        current: dict[str, str],
        sabotage_changed: bool,
        patch_changed: bool,
    ) -> list[str]:
        changed = {path for path, digest in current.items() if baseline.get(path) != digest}
        if sabotage_changed or patch_changed:
            changed.add(str(self.payment_service_path))
        return sorted(changed)

    def _persist_report_artifact(self, report: dict[str, object], destination: Path) -> dict[str, object]:
        destination.parent.mkdir(parents=True, exist_ok=True)
        normalized = dict(report)
        normalized["report_path"] = str(destination)
        destination.write_text(json.dumps(normalized, indent=2), encoding="utf-8")
        return normalized

    def _build_decision_packet(
        self,
        *,
        mission: MissionContext,
        scenario: SabotageScenario,
        final_decision: str,
        final_approval: bool,
        telemetry_report: dict[str, object],
        diagnostic_summary: str,
        regression_report: dict[str, object],
        patch_changed: bool,
        risk_gate_status: str,
        approval_gate_status: str,
        blocking_reasons: list[str],
        retry_count: int,
        changed_files: list[str],
        sabotage_commit: str | None,
        sabotage_diff: str,
        sabotage_changed_files: list[str],
        patch_commit: str | None,
        patch_diff: str,
        patch_changed_files: list[str],
        band_transport: dict[str, object],
        repair_report: dict[str, object],
        strategy_evaluation_report: dict[str, object],
        promotion_report: dict[str, object],
        rollout_report: dict[str, object],
    ) -> dict[str, object]:
        repair_summary = mission.repair_summary()
        packet = {
            "mission_id": mission.mission_id,
            "mission_status": "mission-complete" if final_decision == "APPROVED" else ("mission-pending-review" if final_decision == "PENDING REVIEW" else ("mission-rejected" if final_decision == "REJECTED" else "mission-needs-repair")),
            "band_mode": mission.band_mode,
            "room_id": mission.room_id,
            "branch_name": mission.branch_name,
            "scenario_name": scenario.name,
            "scenario_description": scenario.description,
            "affected_component": scenario.affected_component,
            "failure_classification": scenario.failure_classification,
            "recommended_patch_strategy": scenario.patch_strategy,
            "risk_category": scenario.risk_category,
            "business_impact": scenario.business_impact,
            "risk_notes": scenario.risk_notes,
            "scenario_recommended_policy_profile": scenario.recommended_policy_profile,
            "scenario_policy_notes": scenario.policy_notes,
            "scenario_recommended_promotion_profile": scenario.recommended_promotion_profile,
            "scenario_promotion_notes": scenario.promotion_notes,
            "scenario_default_release_risk_level": scenario.default_release_risk_level,
            "scenario_recommended_rollout_profile": scenario.recommended_rollout_profile,
            "scenario_recommended_environment": scenario.recommended_environment,
            "scenario_rollout_notes": scenario.rollout_notes,
            "scenario_default_rollout_path": scenario.default_rollout_path,
            "injected_fault": scenario.injected_bug_behavior,
            "diagnostic_summary": diagnostic_summary,
            "failure_shape": str(telemetry_report.get("failure_shape", "unknown")),
            "patch_summary": scenario.patch_strategy if patch_changed else f"No patch was applied for {scenario.name}.",
            "rollback_plan": scenario.recommended_rollback,
            "risk_gate_status": risk_gate_status,
            "approval_gate_status": approval_gate_status,
            "approval_mode": mission.approval_mode,
            "policy_profile": mission.policy_profile,
            "rollout_profile": mission.rollout_profile,
            "policy_name": mission.policy_name,
            "policy_outcome": mission.policy_outcome,
            "approval_outcome": mission.approval_outcome,
            "promotion_outcome": mission.promotion_outcome,
            "rollout_outcome": mission.rollout_outcome,
            "resolved_approval_mode": mission.resolved_approval_mode,
            "policy_reasons": mission.policy_reasons,
            "promotion_reasons": mission.promotion_reasons,
            "rollout_reasons": mission.rollout_reasons,
            "policy_config_version": mission.policy_config_version,
            "policy_rule_snapshot": mission.policy_rule_snapshot,
            "policy_state": mission.policy_state(),
            "approval_state": mission.approval_state,
            "ready_for_operator_review": mission.ready_for_operator_review,
            "review_requested_at": mission.review_requested_at,
            "review_completed_at": mission.review_completed_at,
            "operator_decision": mission.operator_decision,
            "operator_notes": mission.operator_notes,
            "approved_by": mission.approved_by,
            "approved_at": mission.approved_at,
            "assigned_operator": mission.assigned_operator,
            "acting_operator": mission.acting_operator,
            "operator_display_name": mission.operator_display_name,
            "operator_action": mission.operator_action,
            "operator_action_reason": mission.operator_action_reason,
            "operator_action_at": mission.operator_action_at,
            "approval_lifecycle": mission.approval_lifecycle(),
            "operator_actions": mission.operator_actions_as_list(),
            "blocking_reasons": blocking_reasons,
            "retry_count": retry_count,
            "retry_history": mission.retries_as_list(),
            "repair_iterations": mission.retries_as_list(),
            "successful_iteration": repair_summary["successful_iteration"],
            "repair_outcome": repair_summary["repair_outcome"],
            "repair_confidence": repair_summary["repair_confidence"],
            "winning_strategy": repair_summary["winning_strategy"],
            "fallback_used": repair_summary["fallback_used"],
            "promotion_status": mission.promotion_status,
            "promotion_recommendation": mission.promotion_recommendation,
            "release_risk_score": mission.release_risk_score,
            "release_risk_level": mission.release_risk_level,
            "target_environment": mission.target_environment,
            "rollout_status": mission.rollout_status,
            "rollout_recommendation": mission.rollout_recommendation,
            "rollout_stage_plan": mission.rollout_stage_plan,
            "rollback_readiness": mission.rollback_readiness,
            "risk_decisions": mission.risk_decisions,
            "final_approval": final_approval,
            "tests_before": self._build_test_summary(telemetry_report),
            "tests_after": self._build_test_summary(regression_report),
            "approval_status": final_decision,
            "changed_files": changed_files,
            "timeline_events": mission.timeline_as_list(),
            "mission_metrics": mission.mission_metrics(),
            "risk_gate_report_path": mission.artifacts.risk_gate_report_path,
            "repair_report_path": mission.artifacts.repair_report_path,
            "strategy_evaluation_report_path": mission.artifacts.strategy_evaluation_report_path,
            "promotion_report_path": mission.artifacts.promotion_report_path,
            "rollout_report_path": mission.artifacts.rollout_report_path,
            "band_transport_status": band_transport["status"],
            "band_transport_mode": mission.band_transport_mode,
            "band_transport_outcome": mission.band_transport_outcome,
            "band_fallback_triggered": mission.band_fallback_triggered,
            "room_closure_status": band_transport["room_closure_status"],
            "band_transport": band_transport,
            "artifact_paths": {
                "diagnostic_report_path": mission.artifacts.diagnostic_report_path,
                "risk_gate_report_path": mission.artifacts.risk_gate_report_path,
                "repair_report_path": mission.artifacts.repair_report_path,
                "strategy_evaluation_report_path": mission.artifacts.strategy_evaluation_report_path,
                "promotion_report_path": mission.artifacts.promotion_report_path,
                "rollout_report_path": mission.artifacts.rollout_report_path,
                "regression_report_path": mission.artifacts.regression_report_path,
                "final_decision_packet_path": mission.artifacts.final_decision_packet_path,
                "audit_report_path": mission.artifacts.audit_report_path,
            },
            "total_mission_duration": mission.mission_metrics()["total_mission_duration_seconds"],
            "repair_report": repair_report,
            "strategy_evaluation_report": strategy_evaluation_report,
            "promotion_report": promotion_report,
            "rollout_report": rollout_report,
            "sabotage_commit": {
                "hash": sabotage_commit,
                "message": "sabotage: inject controlled idempotency regression" if sabotage_commit else None,
                "changed_files": sabotage_changed_files,
                "diff": sabotage_diff,
            },
            "patch_commit": {
                "hash": patch_commit,
                "message": "fix: restore idempotency protection" if patch_commit else None,
                "changed_files": patch_changed_files,
                "diff": patch_diff,
            },
        }
        packet["audit_hash"] = self._hash_packet(packet)
        return packet

    def _build_repair_report(
        self,
        *,
        mission: MissionContext,
        scenario: SabotageScenario,
        telemetry_report: dict[str, object],
        risk_gate_result: dict[str, object],
        final_approval: bool,
    ) -> dict[str, object]:
        summary = mission.repair_summary()
        attempted_strategies = [item["patch_strategy_used"] for item in mission.retries_as_list()]
        return {
            "mission_id": mission.mission_id,
            "scenario_name": scenario.name,
            "retry_cap": mission.retry_cap,
            "total_iterations": summary["total_iterations"],
            "successful_iteration": summary["successful_iteration"],
            "repair_outcome": summary["repair_outcome"],
            "repair_confidence": summary["repair_confidence"],
            "failure_shape": summary["failure_shape"],
            "winning_strategy": summary["winning_strategy"],
            "fallback_used": summary["fallback_used"],
            "final_approval": final_approval,
            "last_patch_strategy": attempted_strategies[-1] if attempted_strategies else "unknown",
            "all_attempted_strategies": attempted_strategies,
            "triggered_by": [item["trigger_reason"] for item in mission.retries_as_list()],
            "failing_tests": telemetry_report.get("failing_tests", []),
            "blocking_reasons": risk_gate_result.get("blocking_reasons", []),
            "failure_classification": scenario.failure_classification,
            "suspected_fault_category": telemetry_report.get("suspected_fault_category"),
            "candidate_patch_strategy": telemetry_report.get("candidate_patch_strategy"),
            "iterations": mission.retries_as_list(),
        }

    def _build_strategy_evaluation_report(
        self,
        *,
        mission: MissionContext,
        scenario: SabotageScenario,
        telemetry_report: dict[str, object],
        repair_report: dict[str, object],
    ) -> dict[str, object]:
        iterations = mission.retries_as_list()
        return {
            "mission_id": mission.mission_id,
            "scenario_name": scenario.name,
            "failure_shape": telemetry_report.get("failure_shape", "unknown"),
            "candidate_strategies": telemetry_report.get("candidate_strategies", []),
            "iterations": iterations,
            "winning_strategy": repair_report.get("winning_strategy", repair_report.get("last_patch_strategy", "unknown")),
            "fallback_used": repair_report.get("fallback_used", False),
            "repair_outcome": repair_report.get("repair_outcome", "unknown"),
            "selection_reasons": [item.get("selection_reason", "") for item in iterations],
        }

    def _build_promotion_report(
        self,
        *,
        mission: MissionContext,
        scenario: SabotageScenario,
        changed_files: list[str],
        regression_report: dict[str, object],
    ) -> dict[str, object]:
        summary = mission.repair_summary()
        return {
            "mission_id": mission.mission_id,
            "scenario_name": scenario.name,
            "promotion_status": mission.promotion_status,
            "promotion_recommendation": mission.promotion_recommendation,
            "promotion_reasons": mission.promotion_reasons,
            "release_risk_score": mission.release_risk_score,
            "release_risk_level": mission.release_risk_level,
            "rollback_plan": scenario.recommended_rollback,
            "changed_files": changed_files,
            "winning_strategy": summary["winning_strategy"],
            "failure_shape": summary["failure_shape"],
            "fallback_used": summary["fallback_used"],
            "successful_iteration": summary["successful_iteration"],
            "approval_state": mission.approval_state,
            "operator_decision": mission.operator_decision,
            "band_transport_status": regression_report.get("band_transport_status", ""),
        }

    def _build_rollout_report(
        self,
        *,
        mission: MissionContext,
        scenario: SabotageScenario,
        changed_files: list[str],
    ) -> dict[str, object]:
        summary = mission.repair_summary()
        return {
            "mission_id": mission.mission_id,
            "scenario_name": scenario.name,
            "target_environment": mission.target_environment,
            "rollout_profile": mission.rollout_profile,
            "rollout_status": mission.rollout_status,
            "rollout_recommendation": mission.rollout_recommendation,
            "rollout_reasons": mission.rollout_reasons,
            "rollout_stage_plan": mission.rollout_stage_plan,
            "rollback_readiness": mission.rollback_readiness,
            "rollback_plan": scenario.recommended_rollback,
            "changed_files": changed_files,
            "winning_strategy": summary["winning_strategy"],
            "failure_shape": summary["failure_shape"],
            "fallback_used": summary["fallback_used"],
            "successful_iteration": summary["successful_iteration"],
            "approval_state": mission.approval_state,
            "operator_decision": mission.operator_decision,
            "promotion_status": mission.promotion_status,
            "release_risk_score": mission.release_risk_score,
            "release_risk_level": mission.release_risk_level,
        }

    def _build_test_summary(self, report: dict[str, object]) -> dict[str, object]:
        counts = report.get("test_counts", {"passed": None, "failed": None, "total": None})
        stdout = str(report.get("stdout", ""))
        return {
            "exit_code": report["exit_code"],
            "summary": stdout.strip().splitlines()[-1] if stdout.strip() else "No pytest summary available.",
            "counts": counts,
            "failing_tests": report.get("failing_tests", []),
        }

    @staticmethod
    def available_scenarios() -> list[dict[str, object]]:
        return [AegisSwarmWorkflow._scenario_payload(scenario) for scenario in list_scenarios()]

    @staticmethod
    def available_policy_profiles() -> list[str]:
        return list_policy_profiles()

    @staticmethod
    def available_rollout_profiles() -> list[str]:
        return list_rollout_profiles()

    @staticmethod
    def _scenario_payload(scenario: SabotageScenario) -> dict[str, object]:
        return {
            "name": scenario.name,
            "description": scenario.description,
            "target_file": scenario.target_file,
            "injected_bug_behavior": scenario.injected_bug_behavior,
            "expected_failing_tests": scenario.expected_failing_tests,
            "patch_strategy": scenario.patch_strategy,
            "risk_category": scenario.risk_category,
            "business_impact": scenario.business_impact,
            "risk_notes": scenario.risk_notes,
            "recommended_rollback": scenario.recommended_rollback,
            "failure_classification": scenario.failure_classification,
            "recommended_policy_profile": scenario.recommended_policy_profile,
            "policy_notes": scenario.policy_notes,
            "auto_approve_on_first_pass": scenario.auto_approve_on_first_pass,
            "manual_review_on_retry_recovery": scenario.manual_review_on_retry_recovery,
            "recommended_promotion_profile": scenario.recommended_promotion_profile,
            "promotion_notes": scenario.promotion_notes,
            "default_release_risk_level": scenario.default_release_risk_level,
            "recommended_rollout_profile": scenario.recommended_rollout_profile,
            "recommended_environment": scenario.recommended_environment,
            "rollout_notes": scenario.rollout_notes,
            "default_rollout_path": scenario.default_rollout_path,
        }

    def _hash_packet(self, packet: dict[str, object]) -> str:
        normalized = {key: value for key, value in packet.items() if key != "audit_hash"}
        serialized = json.dumps(normalized, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def _mission_id(self) -> str:
        return f"mission-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}"
