from __future__ import annotations

from pathlib import Path

from core.policy_store import default_policy_config, load_policy_config, normalize_policy_config, save_policy_config


def test_policy_store_round_trip_and_normalize(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    raw = default_policy_config()
    raw["profiles"]["balanced-demo"]["require_manual_review_on_retry_recovery"] = False
    raw["scenario_overrides"]["discount_logic_regression"]["auto_approve_on_first_pass"] = False
    save_policy_config(project_root, raw)

    loaded = load_policy_config(project_root)
    assert loaded["profiles"]["balanced-demo"]["require_manual_review_on_retry_recovery"] is False
    assert loaded["scenario_overrides"]["discount_logic_regression"]["auto_approve_on_first_pass"] is False
    assert "strict-review" in loaded["profiles"]


def test_policy_store_fills_missing_fields() -> None:
    normalized = normalize_policy_config({"profiles": {"balanced-demo": {"first_pass_auto_approve": False}}})
    assert normalized["profiles"]["balanced-demo"]["first_pass_auto_approve"] is False
    assert normalized["profiles"]["balanced-demo"]["require_manual_review_on_retry_recovery"] is True
    assert "payment_idempotency_regression" in normalized["scenario_overrides"]
