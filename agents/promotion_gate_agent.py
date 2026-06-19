from __future__ import annotations

from agents.base import BaseAgent
from core.promotion import PromotionDecision


class PromotionGateAgent(BaseAgent):
    name = "PromotionGateAgent"

    def review(
        self,
        *,
        scenario_name: str,
        approval_state: str,
        operator_decision: str,
        risk_gate_status: str,
        repair_outcome: str,
        successful_iteration: int | None,
        total_iterations: int,
        failure_classification: str,
        fallback_used: bool,
        changed_files: list[str],
        promotion_outcome: str,
        promotion_reasons: list[str],
        band_transport_status: str,
    ) -> dict[str, object]:
        score = self._score_release_risk(
            approval_state=approval_state,
            operator_decision=operator_decision,
            risk_gate_status=risk_gate_status,
            repair_outcome=repair_outcome,
            failure_classification=failure_classification,
            fallback_used=fallback_used,
            promotion_outcome=promotion_outcome,
            band_transport_status=band_transport_status,
        )
        risk_level = self._risk_level(score)
        if promotion_outcome == "block":
            status = "blocked"
            recommendation = "Block release and require corrective action before promotion."
        elif promotion_outcome == "hold_for_review":
            status = "hold_for_review"
            recommendation = "Hold release for operator review before promotion."
        else:
            status = "promote_ready"
            recommendation = "Release is ready for promotion under the deterministic safety policy."

        detail_bits = [
            f"repair_outcome={repair_outcome}",
            f"successful_iteration={successful_iteration or 'n/a'}",
            f"total_iterations={total_iterations}",
            f"fallback_used={fallback_used}",
            f"changed_files={len(changed_files)}",
            f"band_transport_status={band_transport_status}",
        ]
        message = self.say(
            f"@RolloutGateAgent promotion gate marked mission {status}. "
            f"Risk={risk_level} ({score}). "
            + ("Reasons: " + "; ".join(promotion_reasons) if promotion_reasons else "No promotion blockers were recorded.")
            + " Context: "
            + ", ".join(detail_bits),
            mentions=["RolloutGateAgent"],
            payload={
                "promotion_status": status,
                "promotion_recommendation": recommendation,
                "release_risk_score": score,
                "release_risk_level": risk_level,
                "promotion_reasons": promotion_reasons,
            },
        )
        decision = PromotionDecision(
            promotion_status=status,
            promotion_recommendation=recommendation,
            promotion_reasons=list(promotion_reasons),
            release_risk_score=score,
            release_risk_level=risk_level,
        )
        report = {
            "scenario_name": scenario_name,
            "approval_state": approval_state,
            "operator_decision": operator_decision,
            "risk_gate_status": risk_gate_status,
            "repair_outcome": repair_outcome,
            "successful_iteration": successful_iteration,
            "total_iterations": total_iterations,
            "failure_classification": failure_classification,
            "fallback_used": fallback_used,
            "changed_files": changed_files,
            "promotion_status": status,
            "promotion_recommendation": recommendation,
            "promotion_reasons": list(promotion_reasons),
            "release_risk_score": score,
            "release_risk_level": risk_level,
            "band_transport_status": band_transport_status,
        }
        return {
            "decision": decision,
            "status": status,
            "report": report,
            "message": message,
        }

    def _score_release_risk(
        self,
        *,
        approval_state: str,
        operator_decision: str,
        risk_gate_status: str,
        repair_outcome: str,
        failure_classification: str,
        fallback_used: bool,
        promotion_outcome: str,
        band_transport_status: str,
    ) -> int:
        score = 15
        if risk_gate_status != "APPROVED":
            score += 50
        if approval_state in {"rejected", "blocked"} or operator_decision in {"reject", "blocked"}:
            score += 40
        if repair_outcome == "recovered_after_retry":
            score += 20
        elif repair_outcome == "failed_after_max_iterations":
            score += 45
        if fallback_used:
            score += 15
        # Fault class influences release posture, but first-pass balanced-demo
        # recoveries should still be able to land in the low-risk bucket.
        if failure_classification == "financial-integrity":
            score += 10
        elif failure_classification == "pricing-integrity":
            score += 5
        if promotion_outcome == "hold_for_review":
            score += 20
        elif promotion_outcome == "block":
            score += 35
        if band_transport_status == "transport-error":
            score += 10
        return min(score, 100)

    def _risk_level(self, score: int) -> str:
        if score >= 70:
            return "high"
        if score >= 35:
            return "medium"
        return "low"
