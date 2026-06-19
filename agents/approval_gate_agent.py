from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from agents.base import BaseAgent


@dataclass(frozen=True)
class ApprovalDecision:
    approval_mode: str
    operator_decision: str
    operator_notes: str
    approved_by: str
    approved_at: str
    assigned_operator: str = ""
    acting_operator: str = ""
    operator_display_name: str = ""
    operator_action: str = ""
    operator_action_reason: str = ""
    operator_action_at: str = ""


class ApprovalGateAgent(BaseAgent):
    name = "ApprovalGateAgent"

    def review(
        self,
        *,
        approval_mode: str,
        operator_decision: str | None = None,
        operator_notes: str = "",
        approved_by: str = "system:auto-approve",
        operator_display_name: str = "",
    ) -> dict[str, object]:
        approved_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        if approval_mode == "manual-review-required":
            decision = operator_decision or "pending"
            if decision == "pending":
                notes = operator_notes or "Mission is ready for operator review."
                message = self.say(
                    f"@IncidentScribeAgent mission queued for operator review and assigned to {operator_display_name or approved_by or 'an operator'}.",
                    mentions=["IncidentScribeAgent"],
                    payload={"approval_mode": approval_mode, "operator_decision": decision, "operator_notes": notes},
                )
                return {
                    "approved": False,
                    "status": "PENDING_REVIEW",
                    "message": message,
                    "decision": ApprovalDecision(
                        approval_mode=approval_mode,
                        operator_decision=decision,
                        operator_notes=notes,
                        approved_by=approved_by or "pending-operator",
                        approved_at="",
                        assigned_operator=operator_display_name or "",
                        acting_operator=approved_by or "mission-control",
                        operator_display_name=operator_display_name or approved_by or "pending-operator",
                        operator_action="assigned" if operator_display_name else "review_requested",
                        operator_action_reason=notes,
                        operator_action_at=approved_at,
                    ),
                }
            approved = decision == "approve"
            review_state = "approved" if approved else "rejected"
            notes = operator_notes or (
                "Operator approved deterministic demo patch."
                if approved
                else "Operator rejected deterministic demo patch."
            )
            message = self.say(
                f"@RegressionAuditorAgent operator review {review_state}. {notes}" if approved else f"@IncidentScribeAgent operator review rejected promotion. {notes}",
                mentions=["RegressionAuditorAgent"] if approved else ["IncidentScribeAgent"],
                payload={"approval_mode": approval_mode, "operator_decision": decision, "operator_notes": notes},
            )
            return {
                "approved": approved,
                "status": "APPROVED" if approved else "REJECTED",
                "message": message,
                "decision": ApprovalDecision(
                    approval_mode=approval_mode,
                    operator_decision=decision,
                    operator_notes=notes,
                    approved_by=approved_by or "demo-operator",
                    approved_at=approved_at,
                    assigned_operator=operator_display_name or approved_by or "",
                    acting_operator=approved_by or "demo-operator",
                    operator_display_name=operator_display_name or approved_by or "demo-operator",
                    operator_action="approved" if approved else "rejected",
                    operator_action_reason=notes,
                    operator_action_at=approved_at,
                ),
            }

        notes = operator_notes or "Patch auto-approved after passing risk review."
        message = self.say(
            "@RegressionAuditorAgent approval gate auto-approved safe patch for regression audit.",
            mentions=["RegressionAuditorAgent"],
            payload={"approval_mode": approval_mode, "operator_decision": "approved", "operator_notes": notes},
        )
        return {
            "approved": True,
            "status": "APPROVED",
            "message": message,
            "decision": ApprovalDecision(
                approval_mode="auto-approve-safe",
                operator_decision="approved",
                operator_notes=notes,
                approved_by="system:auto-approve",
                approved_at=approved_at,
                assigned_operator="system:auto-approve",
                acting_operator="system:auto-approve",
                operator_display_name="system:auto-approve",
                operator_action="approved",
                operator_action_reason=notes,
                operator_action_at=approved_at,
            ),
        }
