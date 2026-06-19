from __future__ import annotations

from dataclasses import asdict, dataclass

from core.scenarios import SabotageScenario
from core.policy_store import POLICY_CONFIG_VERSION, default_policy_config


@dataclass(frozen=True)
class PolicyDecision:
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

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class RolloutPolicyDecision:
    rollout_profile: str
    rollout_name: str
    rollout_outcome: str
    target_environment: str
    rollout_reasons: list[str]
    policy_config_version: str
    policy_rule_snapshot: dict[str, object]

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def list_policy_profiles() -> list[str]:
    return ["scenario-default", "disabled", "balanced-demo", "strict-review"]


def list_rollout_profiles() -> list[str]:
    return ["scenario-default", "demo-safe", "balanced-rollout", "strict-rollout"]


def evaluate_policy(
    *,
    policy_profile: str,
    scenario: SabotageScenario,
    repair_summary: dict[str, object],
    requested_approval_mode: str,
    risk_gate_status: str,
    policy_config: dict[str, object] | None = None,
) -> PolicyDecision:
    config = policy_config or default_policy_config()
    policy_config_version = str(config.get("policy_config_version", POLICY_CONFIG_VERSION))
    profile_rules = dict(config.get("profiles", {}).get(policy_profile, {})) if isinstance(config.get("profiles"), dict) else {}
    scenario_override = (
        dict(config.get("scenario_overrides", {}).get(scenario.name, {}))
        if isinstance(config.get("scenario_overrides"), dict)
        else {}
    )
    if policy_profile == "disabled":
        return PolicyDecision(
            policy_profile="disabled",
            policy_name="disabled-pass-through",
            policy_outcome="passthrough",
            approval_outcome="passthrough",
            promotion_outcome="passthrough",
            rollout_outcome="canary_ready",
            resolved_approval_mode=requested_approval_mode,
            policy_reasons=["Policy engine disabled; honoring requested approval mode."],
            promotion_reasons=["Promotion policy disabled; promotion follows the approval result."],
            rollout_reasons=["Disabled rollout policy allows a deterministic canary for promotable missions."],
            policy_config_version=policy_config_version,
            policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
        )

    repair_outcome = str(repair_summary.get("repair_outcome", ""))
    fallback_used = bool(repair_summary.get("fallback_used", False))

    if policy_profile == "scenario-default":
        if risk_gate_status != "APPROVED":
            return PolicyDecision(
                policy_profile=policy_profile,
                policy_name=f"scenario-default-{scenario.name}-risk-gate-block",
                policy_outcome="block",
                approval_outcome="block",
                promotion_outcome="block",
                rollout_outcome="hold_rollout",
                resolved_approval_mode=requested_approval_mode,
                policy_reasons=["Risk gate did not approve the patch, so scenario default policy blocked promotion."],
                promotion_reasons=["Risk gate did not approve the patch, so release promotion is blocked."],
                rollout_reasons=["Risk gate failure prevents rollout simulation."],
                policy_config_version=policy_config_version,
                policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
            )
        reasons: list[str] = []
        promotion_reasons: list[str] = []
        rollout_reasons: list[str] = []
        auto_approve_on_first_pass = bool(
            scenario_override.get("auto_approve_on_first_pass", scenario.auto_approve_on_first_pass)
        )
        manual_review_on_retry_recovery = bool(
            scenario_override.get("manual_review_on_retry_recovery", scenario.manual_review_on_retry_recovery)
        )
        default_release_risk_level = str(
            scenario_override.get("default_release_risk_level", scenario.default_release_risk_level)
        )
        default_rollout_path = str(
            scenario_override.get("default_rollout_path", scenario.default_rollout_path)
        )
        if repair_outcome == "failed_after_max_iterations":
            return PolicyDecision(
                policy_profile=policy_profile,
                policy_name=f"scenario-default-{scenario.name}-max-iterations-block",
                policy_outcome="block",
                approval_outcome="block",
                promotion_outcome="block",
                rollout_outcome="hold_rollout",
                resolved_approval_mode=requested_approval_mode,
                policy_reasons=["Repair exhausted the configured iteration cap."],
                promotion_reasons=["Repair exhausted the configured iteration cap, so release promotion is blocked."],
                rollout_reasons=["Repair exhausted the configured iteration cap, so rollout simulation is held."],
                policy_config_version=policy_config_version,
                policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
            )
        if requested_approval_mode == "manual-review-required":
            reasons.append("Operator explicitly requested manual review.")
        if repair_outcome == "recovered_after_retry" and manual_review_on_retry_recovery:
            reasons.append("Scenario policy escalates retry recoveries to manual review.")
        if repair_outcome == "first_pass_recovery" and not auto_approve_on_first_pass:
            reasons.append("Scenario policy requires manual review even for first-pass recovery.")
        if repair_outcome == "recovered_after_retry":
            promotion_reasons.append("Scenario default promotion policy holds retry recoveries for release review.")
        if fallback_used:
            promotion_reasons.append("Fallback repair logic was used, so release promotion requires review.")
        if default_release_risk_level == "high":
            promotion_reasons.append("Scenario default release risk is high and should not auto-promote.")
        if repair_outcome == "recovered_after_retry":
            rollout_reasons.append("Retry recovery should use a staged rollout path.")
        if fallback_used:
            rollout_reasons.append("Fallback-based recovery should not skip staged rollout safeguards.")
        if default_release_risk_level == "high":
            rollout_reasons.append("High release risk should hold rollout until release review is complete.")
        if reasons:
            return PolicyDecision(
                policy_profile=policy_profile,
                policy_name=f"scenario-default-{scenario.name}-review-escalation",
                policy_outcome="require_manual_review",
                approval_outcome="require_manual_review",
                promotion_outcome="hold_for_review" if promotion_reasons else "passthrough",
                rollout_outcome="hold_rollout",
                resolved_approval_mode="manual-review-required",
                policy_reasons=reasons,
                promotion_reasons=promotion_reasons or ["Manual review approval path also holds release promotion."],
                rollout_reasons=rollout_reasons or ["Manual review approval path also holds rollout simulation."],
                policy_config_version=policy_config_version,
                policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
            )
        return PolicyDecision(
            policy_profile=policy_profile,
            policy_name=f"scenario-default-{scenario.name}-auto-approve",
            policy_outcome="auto_approve",
            approval_outcome="auto_approve",
            promotion_outcome="hold_for_review" if promotion_reasons else "promote_ready",
            rollout_outcome="hold_rollout" if default_rollout_path == "hold_rollout" or default_release_risk_level == "high" else default_rollout_path,
            resolved_approval_mode="auto-approve-safe",
            policy_reasons=["Scenario default policy allowed autonomous approval after first-pass recovery."],
            promotion_reasons=promotion_reasons or ["Scenario default promotion policy allowed direct promotion."],
            rollout_reasons=rollout_reasons or [f"Scenario default rollout path is '{default_rollout_path}'."],
            policy_config_version=policy_config_version,
            policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
        )

    if risk_gate_status != "APPROVED":
        return PolicyDecision(
            policy_profile=policy_profile,
            policy_name=f"{policy_profile}-risk-gate-block",
            policy_outcome="block",
            approval_outcome="block",
            promotion_outcome="block",
            rollout_outcome="hold_rollout",
            resolved_approval_mode=requested_approval_mode,
            policy_reasons=["Risk gate did not approve the patch, so policy blocked promotion."],
            promotion_reasons=["Risk gate did not approve the patch, so release promotion is blocked."],
            rollout_reasons=["Risk gate failure prevents rollout simulation."],
            policy_config_version=policy_config_version,
            policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
        )

    reasons: list[str] = []
    promotion_reasons: list[str] = []
    rollout_reasons: list[str] = []

    if policy_profile == "balanced-demo":
        if repair_outcome == "failed_after_max_iterations" and bool(profile_rules.get("block_on_failed_after_max_iterations", True)):
            return PolicyDecision(
                policy_profile=policy_profile,
                policy_name="balanced-demo-max-iterations-block",
                policy_outcome="block",
                approval_outcome="block",
                promotion_outcome="block",
                rollout_outcome="hold_rollout",
                resolved_approval_mode=requested_approval_mode,
                policy_reasons=["Repair exhausted the configured iteration cap."],
                promotion_reasons=["Repair exhausted the configured iteration cap, so release promotion is blocked."],
                rollout_reasons=["Repair exhausted the configured iteration cap, so rollout simulation is held."],
                policy_config_version=policy_config_version,
                policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
            )
        if requested_approval_mode == "manual-review-required":
            reasons.append("Operator explicitly requested manual review.")
        if repair_outcome == "recovered_after_retry" and bool(profile_rules.get("require_manual_review_on_retry_recovery", True)):
            reasons.append("Patch only stabilized after retry, so manual review is required.")
        if repair_outcome == "recovered_after_retry" and bool(profile_rules.get("hold_retry_recoveries_for_promotion", True)):
            promotion_reasons.append("Balanced demo policy holds retry recoveries for release review.")
            rollout_reasons.append("Balanced rollout posture stages retry recoveries instead of sending them directly to canary.")
        if reasons:
            promotion_outcome = "hold_for_review" if promotion_reasons else "passthrough"
        else:
            promotion_outcome = "hold_for_review" if promotion_reasons else "promote_ready"
        rollout_outcome = "staged_rollout" if repair_outcome == "recovered_after_retry" else "canary_ready"
        if reasons:
            return PolicyDecision(
                policy_profile=policy_profile,
                policy_name="balanced-demo-review-escalation",
                policy_outcome="require_manual_review",
                approval_outcome="require_manual_review",
                promotion_outcome=promotion_outcome,
                rollout_outcome="hold_rollout",
                resolved_approval_mode="manual-review-required",
                policy_reasons=reasons,
                promotion_reasons=promotion_reasons or ["Manual approval review also pauses release promotion."],
                rollout_reasons=rollout_reasons or ["Manual approval review also holds rollout simulation."],
                policy_config_version=policy_config_version,
                policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
            )
        return PolicyDecision(
            policy_profile=policy_profile,
            policy_name="balanced-demo-auto-approve",
            policy_outcome="auto_approve",
            approval_outcome="auto_approve",
            promotion_outcome=promotion_outcome,
            rollout_outcome="hold_rollout" if promotion_outcome == "hold_for_review" else rollout_outcome,
            resolved_approval_mode="auto-approve-safe",
            policy_reasons=["First-pass recovery passed risk review under the balanced demo policy."],
            promotion_reasons=promotion_reasons or ["Balanced demo policy allowed direct promotion."],
            rollout_reasons=rollout_reasons or ["Balanced rollout policy allowed direct canary simulation."],
            policy_config_version=policy_config_version,
            policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
        )

    if policy_profile == "strict-review":
        if repair_outcome == "failed_after_max_iterations" and bool(profile_rules.get("block_on_failed_after_max_iterations", True)):
            return PolicyDecision(
                policy_profile=policy_profile,
                policy_name="strict-review-max-iterations-block",
                policy_outcome="block",
                approval_outcome="block",
                promotion_outcome="block",
                rollout_outcome="hold_rollout",
                resolved_approval_mode=requested_approval_mode,
                policy_reasons=["Repair exhausted the configured iteration cap."],
                promotion_reasons=["Repair exhausted the configured iteration cap, so release promotion is blocked."],
                rollout_reasons=["Repair exhausted the configured iteration cap, so rollout simulation is held."],
                policy_config_version=policy_config_version,
                policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
            )
        if scenario.failure_classification == "financial-integrity" and bool(
            profile_rules.get("financial_integrity_requires_manual_review", True)
        ):
            reasons.append("Financial-integrity faults require manual review under strict policy.")
        if scenario.failure_classification == "financial-integrity" and bool(
            profile_rules.get("hold_financial_integrity_for_promotion", True)
        ):
            promotion_reasons.append("Strict policy holds financial-integrity fixes for promotion review.")
        if repair_outcome == "recovered_after_retry" and bool(profile_rules.get("require_manual_review_on_retry_recovery", True)):
            reasons.append("Recovered-after-retry missions require manual review under strict policy.")
        if repair_outcome == "recovered_after_retry" and bool(profile_rules.get("hold_retry_recoveries_for_promotion", True)):
            promotion_reasons.append("Strict policy holds retry recoveries for promotion review.")
        if fallback_used and bool(profile_rules.get("hold_fallback_recoveries_for_promotion", True)):
            promotion_reasons.append("Strict policy holds fallback-based recoveries for promotion review.")
            rollout_reasons.append("Strict rollout policy holds fallback-based recoveries until operator release review.")
        if requested_approval_mode == "manual-review-required":
            reasons.append("Operator explicitly requested manual review.")
        if scenario.failure_classification == "financial-integrity":
            rollout_reasons.append("Financial-integrity fixes should not skip staged release review.")
        if repair_outcome == "recovered_after_retry":
            rollout_reasons.append("Retry recoveries should stage rollout checkpoints under strict policy.")
        if reasons:
            promotion_outcome = "hold_for_review" if promotion_reasons else "passthrough"
        else:
            promotion_outcome = "hold_for_review" if promotion_reasons else "promote_ready"
        rollout_outcome = "staged_rollout"
        if scenario.failure_classification == "financial-integrity" or fallback_used:
            rollout_outcome = "hold_rollout"
        if reasons:
            return PolicyDecision(
                policy_profile=policy_profile,
                policy_name="strict-review-escalation",
                policy_outcome="require_manual_review",
                approval_outcome="require_manual_review",
                promotion_outcome=promotion_outcome,
                rollout_outcome="hold_rollout",
                resolved_approval_mode="manual-review-required",
                policy_reasons=reasons,
                promotion_reasons=promotion_reasons or ["Strict review approval escalation also pauses release promotion."],
                rollout_reasons=rollout_reasons or ["Strict review approval escalation also holds rollout simulation."],
                policy_config_version=policy_config_version,
                policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
            )
        return PolicyDecision(
            policy_profile=policy_profile,
            policy_name="strict-review-auto-approve",
            policy_outcome="auto_approve",
            approval_outcome="auto_approve",
            promotion_outcome=promotion_outcome,
            rollout_outcome="hold_rollout" if promotion_outcome == "hold_for_review" else rollout_outcome,
            resolved_approval_mode="auto-approve-safe",
            policy_reasons=[
                "Strict review policy allowed autonomous approval because the mission recovered on the first pass outside the financial-integrity class."
            ],
            promotion_reasons=promotion_reasons or ["Strict review policy allowed direct promotion after a low-risk first-pass recovery."],
            rollout_reasons=rollout_reasons or ["Strict rollout policy allowed staged rollout progression."],
            policy_config_version=policy_config_version,
            policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
        )

    return PolicyDecision(
        policy_profile=policy_profile,
        policy_name="unknown-policy-pass-through",
        policy_outcome="passthrough",
        approval_outcome="passthrough",
        promotion_outcome="passthrough",
        rollout_outcome="canary_ready",
        resolved_approval_mode=requested_approval_mode,
        policy_reasons=[f"Unknown policy profile '{policy_profile}'. Falling back to requested approval mode."],
        promotion_reasons=[f"Unknown policy profile '{policy_profile}'. Falling back to direct promotion after approval."],
        rollout_reasons=[f"Unknown policy profile '{policy_profile}'. Falling back to a canary rollout simulation."],
        policy_config_version=policy_config_version,
        policy_rule_snapshot={"profile_rules": profile_rules, "scenario_override": scenario_override},
    )


def evaluate_rollout_policy(
    *,
    rollout_profile: str,
    scenario: SabotageScenario,
    repair_summary: dict[str, object],
    approval_state: str,
    operator_decision: str,
    promotion_status: str,
    release_risk_level: str,
    policy_config: dict[str, object] | None = None,
) -> RolloutPolicyDecision:
    config = policy_config or default_policy_config()
    policy_config_version = str(config.get("policy_config_version", POLICY_CONFIG_VERSION))
    rollout_rules = (
        dict(config.get("rollout_profiles", {}).get(rollout_profile, {}))
        if isinstance(config.get("rollout_profiles"), dict)
        else {}
    )
    scenario_override = (
        dict(config.get("scenario_overrides", {}).get(scenario.name, {}))
        if isinstance(config.get("scenario_overrides"), dict)
        else {}
    )
    target_environment = str(
        scenario_override.get("recommended_environment", scenario.recommended_environment)
    )
    repair_outcome = str(repair_summary.get("repair_outcome", ""))
    fallback_used = bool(repair_summary.get("fallback_used", False))

    if rollout_profile == "scenario-default":
        reasons: list[str] = []
        default_rollout_path = str(scenario_override.get("default_rollout_path", scenario.default_rollout_path))
        if promotion_status != "promote_ready":
            reasons.append("Promotion is not ready, so rollout simulation is held.")
            outcome = "hold_rollout"
        elif release_risk_level == "high":
            reasons.append("High release risk holds rollout until release review is complete.")
            outcome = "hold_rollout"
        elif repair_outcome == "recovered_after_retry" or fallback_used:
            reasons.append("Recovered-after-retry or fallback usage requires staged rollout.")
            outcome = "staged_rollout"
        else:
            reasons.append(f"Scenario default rollout path is '{default_rollout_path}'.")
            outcome = default_rollout_path
        return RolloutPolicyDecision(
            rollout_profile=rollout_profile,
            rollout_name=f"scenario-default-{scenario.name}-rollout",
            rollout_outcome=outcome,
            target_environment=target_environment,
            rollout_reasons=reasons,
            policy_config_version=policy_config_version,
            policy_rule_snapshot={"rollout_rules": rollout_rules, "scenario_override": scenario_override},
        )

    if rollout_profile == "demo-safe":
        if promotion_status != "promote_ready":
            outcome = "hold_rollout"
            reasons = ["Promotion is not ready, so demo-safe rollout remains on hold."]
        else:
            outcome = "canary_ready"
            reasons = ["Demo-safe rollout follows a promotable mission into deterministic canary simulation."]
        return RolloutPolicyDecision(
            rollout_profile=rollout_profile,
            rollout_name="demo-safe-rollout",
            rollout_outcome=outcome,
            target_environment=target_environment,
            rollout_reasons=reasons,
            policy_config_version=policy_config_version,
            policy_rule_snapshot={"rollout_rules": rollout_rules, "scenario_override": scenario_override},
        )

    if rollout_profile == "balanced-rollout":
        reasons = []
        if promotion_status != "promote_ready":
            outcome = "hold_rollout"
            reasons.append("Promotion is not ready, so rollout simulation is held.")
        elif repair_outcome == "recovered_after_retry" or release_risk_level == "medium":
            outcome = "staged_rollout"
            reasons.append("Balanced rollout stages medium-risk or retry-recovered missions.")
        else:
            outcome = "canary_ready"
            reasons.append("Balanced rollout allows low-risk promotable missions into canary simulation.")
        return RolloutPolicyDecision(
            rollout_profile=rollout_profile,
            rollout_name="balanced-rollout",
            rollout_outcome=outcome,
            target_environment=target_environment,
            rollout_reasons=reasons,
            policy_config_version=policy_config_version,
            policy_rule_snapshot={"rollout_rules": rollout_rules, "scenario_override": scenario_override},
        )

    if rollout_profile == "strict-rollout":
        reasons = []
        if promotion_status != "promote_ready":
            outcome = "hold_rollout"
            reasons.append("Promotion is not ready, so strict rollout remains on hold.")
        elif approval_state != "approved" or operator_decision not in {"approve", "approved"}:
            outcome = "hold_rollout"
            reasons.append("Strict rollout requires completed approval before any rollout simulation.")
        elif scenario.failure_classification == "financial-integrity" or fallback_used:
            outcome = "hold_rollout"
            reasons.append("Financial-integrity or fallback-based missions require release review before rollout.")
        else:
            outcome = "staged_rollout"
            reasons.append("Strict rollout stages approved missions instead of sending them directly to canary.")
        return RolloutPolicyDecision(
            rollout_profile=rollout_profile,
            rollout_name="strict-rollout",
            rollout_outcome=outcome,
            target_environment=target_environment,
            rollout_reasons=reasons,
            policy_config_version=policy_config_version,
            policy_rule_snapshot={"rollout_rules": rollout_rules, "scenario_override": scenario_override},
        )

    return RolloutPolicyDecision(
        rollout_profile=rollout_profile,
        rollout_name="unknown-rollout-policy",
        rollout_outcome="canary_ready",
        target_environment=target_environment,
        rollout_reasons=[f"Unknown rollout profile '{rollout_profile}'. Falling back to canary simulation."],
        policy_config_version=policy_config_version,
        policy_rule_snapshot={"rollout_rules": rollout_rules, "scenario_override": scenario_override},
    )
