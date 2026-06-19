from __future__ import annotations

import json
from pathlib import Path

from core.scenarios import list_scenarios


POLICY_CONFIG_VERSION = "1.0"


def default_policy_config() -> dict[str, object]:
    return {
        "policy_config_version": POLICY_CONFIG_VERSION,
        "profiles": {
            "disabled": {
                "first_pass_auto_approve": False,
                "require_manual_review_on_retry_recovery": False,
                "block_on_failed_after_max_iterations": False,
                "financial_integrity_requires_manual_review": False,
                "hold_retry_recoveries_for_promotion": False,
                "hold_financial_integrity_for_promotion": False,
                "hold_fallback_recoveries_for_promotion": False,
            },
            "balanced-demo": {
                "first_pass_auto_approve": True,
                "require_manual_review_on_retry_recovery": True,
                "block_on_failed_after_max_iterations": True,
                "financial_integrity_requires_manual_review": False,
                "hold_retry_recoveries_for_promotion": True,
                "hold_financial_integrity_for_promotion": False,
                "hold_fallback_recoveries_for_promotion": False,
            },
            "strict-review": {
                "first_pass_auto_approve": True,
                "require_manual_review_on_retry_recovery": True,
                "block_on_failed_after_max_iterations": True,
                "financial_integrity_requires_manual_review": True,
                "hold_retry_recoveries_for_promotion": True,
                "hold_financial_integrity_for_promotion": True,
                "hold_fallback_recoveries_for_promotion": True,
            },
        },
        "rollout_profiles": {
            "demo-safe": {
                "allow_canary_for_promotable": True,
                "stage_retry_recoveries": False,
                "hold_manual_review_paths": True,
                "hold_financial_integrity": False,
                "hold_fallback_recoveries": False,
            },
            "balanced-rollout": {
                "allow_canary_for_promotable": True,
                "stage_retry_recoveries": True,
                "hold_manual_review_paths": True,
                "hold_financial_integrity": False,
                "hold_fallback_recoveries": False,
            },
            "strict-rollout": {
                "allow_canary_for_promotable": False,
                "stage_retry_recoveries": True,
                "hold_manual_review_paths": True,
                "hold_financial_integrity": True,
                "hold_fallback_recoveries": True,
            },
        },
        "scenario_overrides": {
            scenario.name: {
                "recommended_policy_profile": scenario.recommended_policy_profile,
                "recommended_promotion_profile": scenario.recommended_promotion_profile,
                "recommended_rollout_profile": scenario.recommended_rollout_profile,
                "recommended_environment": scenario.recommended_environment,
                "auto_approve_on_first_pass": scenario.auto_approve_on_first_pass,
                "manual_review_on_retry_recovery": scenario.manual_review_on_retry_recovery,
                "policy_notes": scenario.policy_notes,
                "promotion_notes": scenario.promotion_notes,
                "default_release_risk_level": scenario.default_release_risk_level,
                "rollout_notes": scenario.rollout_notes,
                "default_rollout_path": scenario.default_rollout_path,
            }
            for scenario in list_scenarios()
        },
    }


def policy_config_path(project_root: Path) -> Path:
    return project_root / "outputs" / "policy_config.json"


def load_policy_config(project_root: Path) -> dict[str, object]:
    path = policy_config_path(project_root)
    if not path.exists():
        return default_policy_config()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default_policy_config()
    return normalize_policy_config(raw)


def save_policy_config(project_root: Path, config: dict[str, object]) -> Path:
    path = policy_config_path(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = normalize_policy_config(config)
    path.write_text(json.dumps(normalized, indent=2), encoding="utf-8")
    return path


def normalize_policy_config(raw: dict[str, object]) -> dict[str, object]:
    defaults = default_policy_config()
    profiles = dict(defaults["profiles"])
    for profile_name, default_rules in profiles.items():
        raw_rules = dict(raw.get("profiles", {}).get(profile_name, {})) if isinstance(raw.get("profiles"), dict) else {}
        profiles[profile_name] = {
            "first_pass_auto_approve": bool(raw_rules.get("first_pass_auto_approve", default_rules["first_pass_auto_approve"])),
            "require_manual_review_on_retry_recovery": bool(
                raw_rules.get(
                    "require_manual_review_on_retry_recovery",
                    default_rules["require_manual_review_on_retry_recovery"],
                )
            ),
            "block_on_failed_after_max_iterations": bool(
                raw_rules.get(
                    "block_on_failed_after_max_iterations",
                    default_rules["block_on_failed_after_max_iterations"],
                )
            ),
            "financial_integrity_requires_manual_review": bool(
                raw_rules.get(
                    "financial_integrity_requires_manual_review",
                    default_rules["financial_integrity_requires_manual_review"],
                )
            ),
            "hold_retry_recoveries_for_promotion": bool(
                raw_rules.get(
                    "hold_retry_recoveries_for_promotion",
                    default_rules["hold_retry_recoveries_for_promotion"],
                )
            ),
            "hold_financial_integrity_for_promotion": bool(
                raw_rules.get(
                    "hold_financial_integrity_for_promotion",
                    default_rules["hold_financial_integrity_for_promotion"],
                )
            ),
            "hold_fallback_recoveries_for_promotion": bool(
                raw_rules.get(
                    "hold_fallback_recoveries_for_promotion",
                    default_rules["hold_fallback_recoveries_for_promotion"],
                )
            ),
        }

    rollout_profiles = dict(defaults["rollout_profiles"])
    for profile_name, default_rules in rollout_profiles.items():
        raw_rules = dict(raw.get("rollout_profiles", {}).get(profile_name, {})) if isinstance(raw.get("rollout_profiles"), dict) else {}
        rollout_profiles[profile_name] = {
            "allow_canary_for_promotable": bool(
                raw_rules.get("allow_canary_for_promotable", default_rules["allow_canary_for_promotable"])
            ),
            "stage_retry_recoveries": bool(
                raw_rules.get("stage_retry_recoveries", default_rules["stage_retry_recoveries"])
            ),
            "hold_manual_review_paths": bool(
                raw_rules.get("hold_manual_review_paths", default_rules["hold_manual_review_paths"])
            ),
            "hold_financial_integrity": bool(
                raw_rules.get("hold_financial_integrity", default_rules["hold_financial_integrity"])
            ),
            "hold_fallback_recoveries": bool(
                raw_rules.get("hold_fallback_recoveries", default_rules["hold_fallback_recoveries"])
            ),
        }

    overrides = dict(defaults["scenario_overrides"])
    raw_overrides = raw.get("scenario_overrides", {})
    if isinstance(raw_overrides, dict):
        for scenario_name, scenario_defaults in overrides.items():
            raw_scenario = dict(raw_overrides.get(scenario_name, {})) if isinstance(raw_overrides.get(scenario_name), dict) else {}
            overrides[scenario_name] = {
                "recommended_policy_profile": str(
                    raw_scenario.get("recommended_policy_profile", scenario_defaults["recommended_policy_profile"])
                ),
                "recommended_promotion_profile": str(
                    raw_scenario.get("recommended_promotion_profile", scenario_defaults["recommended_promotion_profile"])
                ),
                "recommended_rollout_profile": str(
                    raw_scenario.get("recommended_rollout_profile", scenario_defaults["recommended_rollout_profile"])
                ),
                "recommended_environment": str(
                    raw_scenario.get("recommended_environment", scenario_defaults["recommended_environment"])
                ),
                "auto_approve_on_first_pass": bool(
                    raw_scenario.get("auto_approve_on_first_pass", scenario_defaults["auto_approve_on_first_pass"])
                ),
                "manual_review_on_retry_recovery": bool(
                    raw_scenario.get(
                        "manual_review_on_retry_recovery",
                        scenario_defaults["manual_review_on_retry_recovery"],
                    )
                ),
                "policy_notes": str(raw_scenario.get("policy_notes", scenario_defaults["policy_notes"])),
                "promotion_notes": str(raw_scenario.get("promotion_notes", scenario_defaults["promotion_notes"])),
                "default_release_risk_level": str(
                    raw_scenario.get("default_release_risk_level", scenario_defaults["default_release_risk_level"])
                ),
                "rollout_notes": str(raw_scenario.get("rollout_notes", scenario_defaults["rollout_notes"])),
                "default_rollout_path": str(
                    raw_scenario.get("default_rollout_path", scenario_defaults["default_rollout_path"])
                ),
            }

    return {
        "policy_config_version": str(raw.get("policy_config_version", POLICY_CONFIG_VERSION)),
        "profiles": profiles,
        "rollout_profiles": rollout_profiles,
        "scenario_overrides": overrides,
    }
