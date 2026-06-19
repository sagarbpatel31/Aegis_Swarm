from __future__ import annotations

from agents.base import BaseAgent
from core.rollout import RolloutDecision


class RolloutGateAgent(BaseAgent):
    name = "RolloutGateAgent"

    def review(
        self,
        *,
        scenario_name: str,
        target_environment: str,
        rollout_profile: str,
        rollout_outcome: str,
        rollout_reasons: list[str],
        promotion_status: str,
        release_risk_level: str,
        release_risk_score: int,
        repair_outcome: str,
        successful_iteration: int | None,
        fallback_used: bool,
        approval_state: str,
        operator_decision: str,
        rollback_plan: str,
        band_transport_status: str,
    ) -> dict[str, object]:
        if rollout_outcome == "hold_rollout":
            recommendation = "Hold rollout and require operator release review before simulated deployment."
        elif rollout_outcome == "staged_rollout":
            recommendation = "Advance through staged rollout checkpoints after simulated canary validation."
        else:
            recommendation = "Mission is ready for deterministic canary rollout simulation."

        stage_plan = self._stage_plan(rollout_outcome, target_environment)
        rollback_readiness = self._rollback_readiness(
            rollout_outcome=rollout_outcome,
            fallback_used=fallback_used,
            repair_outcome=repair_outcome,
            rollback_plan=rollback_plan,
        )
        decision = RolloutDecision(
            target_environment=target_environment,
            rollout_profile=rollout_profile,
            rollout_status=rollout_outcome,
            rollout_recommendation=recommendation,
            rollout_reasons=list(rollout_reasons),
            rollout_stage_plan=stage_plan,
            rollback_readiness=rollback_readiness,
        )
        context_bits = [
            f"promotion_status={promotion_status}",
            f"release_risk={release_risk_level} ({release_risk_score})",
            f"repair_outcome={repair_outcome}",
            f"successful_iteration={successful_iteration or 'n/a'}",
            f"fallback_used={fallback_used}",
            f"approval_state={approval_state}",
            f"operator_decision={operator_decision}",
            f"band_transport_status={band_transport_status}",
        ]
        message = self.say(
            f"@IncidentScribeAgent rollout gate marked mission {rollout_outcome} for {target_environment}. "
            + ("Reasons: " + "; ".join(rollout_reasons) if rollout_reasons else "No rollout blockers were recorded.")
            + " Context: "
            + ", ".join(context_bits),
            mentions=["IncidentScribeAgent"],
            payload=decision.as_dict(),
        )
        report = {
            "scenario_name": scenario_name,
            "target_environment": target_environment,
            "rollout_profile": rollout_profile,
            "rollout_status": rollout_outcome,
            "rollout_recommendation": recommendation,
            "rollout_reasons": list(rollout_reasons),
            "rollout_stage_plan": stage_plan,
            "rollback_readiness": rollback_readiness,
            "promotion_status": promotion_status,
            "release_risk_level": release_risk_level,
            "release_risk_score": release_risk_score,
            "repair_outcome": repair_outcome,
            "successful_iteration": successful_iteration,
            "fallback_used": fallback_used,
            "approval_state": approval_state,
            "operator_decision": operator_decision,
            "rollback_plan": rollback_plan,
            "band_transport_status": band_transport_status,
        }
        return {
            "decision": decision,
            "status": rollout_outcome,
            "report": report,
            "message": message,
        }

    def _stage_plan(self, rollout_outcome: str, target_environment: str) -> list[str]:
        if rollout_outcome == "canary_ready":
            return [
                f"Simulate 5% canary in {target_environment}",
                "Validate synthetic health checks and regression evidence",
                "Promote simulated rollout to 100% if no new risks appear",
            ]
        if rollout_outcome == "staged_rollout":
            return [
                f"Simulate pre-check in {target_environment}",
                "Advance through 10%, 50%, and 100% rollout checkpoints",
                "Pause at each stage for deterministic evidence review",
            ]
        return [
            f"Do not simulate rollout into {target_environment}",
            "Require operator release review before any staged progression",
            "Retain rollback posture and artifact evidence for triage",
        ]

    def _rollback_readiness(
        self,
        *,
        rollout_outcome: str,
        fallback_used: bool,
        repair_outcome: str,
        rollback_plan: str,
    ) -> str:
        if rollout_outcome == "hold_rollout":
            return f"Immediate rollback hold: {rollback_plan}"
        if fallback_used or repair_outcome == "recovered_after_retry":
            return f"Elevated rollback watch: {rollback_plan}"
        return f"Ready for rollback simulation: {rollback_plan}"
