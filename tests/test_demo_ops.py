from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from core.demo_ops import (
    LATEST_ARTIFACT_FILES,
    SCREENSHOT_SLOTS,
    collect_demo_readiness,
    ensure_demo_dataset,
    generate_submission_readiness_report,
    seed_demo_dataset,
    validate_history_bundle,
    validate_latest_artifacts,
    write_submission_readiness_report,
)
from core.history import MissionPersistence


def _copy_project(tmp_path: Path) -> Path:
    source = Path(__file__).resolve().parents[1]
    destination = tmp_path / "aegis-swarm-copy"
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    return destination


def test_demo_readiness_reports_missing_history_when_no_missions_exist(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    history_root = project_root / "outputs" / "history"
    shutil.rmtree(history_root)
    history_root.mkdir(parents=True, exist_ok=True)
    (history_root / "mission_index.json").write_text("[]", encoding="utf-8")

    readiness = collect_demo_readiness(project_root)

    assert readiness.history_ready is False
    assert readiness.hero_mission_available is False
    assert readiness.fallback_replay_mission_id == ""
    assert readiness.artifact_validation_passed is False


def test_seed_demo_dataset_creates_expected_history_entries_and_latest_outputs(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)

    seeded = seed_demo_dataset(project_root, operator_name="Judge Operator")
    readiness = collect_demo_readiness(project_root)
    persistence = MissionPersistence(project_root)
    records = persistence.load_records()

    assert len(records) >= 3
    assert seeded["hero_mission_id"]
    assert readiness.history_ready is True
    assert readiness.hero_mission_available is True
    assert readiness.latest_mission_id == seeded["hero_mission_id"]

    latest_packet = json.loads((project_root / "outputs" / "final_decision_packet.json").read_text(encoding="utf-8"))
    assert latest_packet["mission_id"] == seeded["hero_mission_id"]
    assert latest_packet["scenario_name"] == "payment_idempotency_regression"
    assert latest_packet["approval_status"] == "APPROVED"

    for artifact_name in LATEST_ARTIFACT_FILES:
        assert (project_root / "outputs" / artifact_name).exists()

    bundle = persistence.load_mission_bundle(seeded["hero_mission_id"])
    assert bundle["decision_packet"]["operator_display_name"] == "Judge Operator"
    assert bundle["decision_packet"]["approval_state"] == "approved"


def test_demo_readiness_reports_healthy_local_setup_after_seed(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    seed_demo_dataset(project_root, operator_name="Judge Operator")
    images_dir = project_root / "docs" / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    for slot in SCREENSHOT_SLOTS:
        (images_dir / f"{slot}.png").write_text("placeholder", encoding="utf-8")

    readiness = collect_demo_readiness(project_root)

    assert readiness.sample_repo_ready is True
    assert readiness.outputs_writable is True
    assert readiness.history_ready is True
    assert readiness.hero_mission_available is True
    assert readiness.artifact_validation_passed is True
    assert readiness.screenshots_present is True


def test_artifact_validation_detects_missing_required_files_or_fields(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    seed_demo_dataset(project_root)

    packet_path = project_root / "outputs" / "final_decision_packet.json"
    packet = json.loads(packet_path.read_text(encoding="utf-8"))
    packet.pop("approval_status")
    packet_path.write_text(json.dumps(packet, indent=2), encoding="utf-8")

    validation = validate_latest_artifacts(project_root)

    assert validation.valid is False
    assert "latest.final_decision_packet:approval_status" in validation.invalid_fields


def test_replay_first_fallback_path_loads_from_history_without_new_mission(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    seeded = seed_demo_dataset(project_root, operator_name="Replay Operator")
    persistence = MissionPersistence(project_root)

    hero_validation = validate_history_bundle(project_root, seeded["hero_mission_id"])
    assert hero_validation.valid is True

    bundle = persistence.log_replay_action(
        seeded["hero_mission_id"],
        acting_operator="Replay Operator",
        reason="Replay-safe fallback validation.",
    )
    reloaded = persistence.load_mission_bundle(seeded["hero_mission_id"])

    assert bundle["mission_id"] == seeded["hero_mission_id"]
    assert reloaded["decision_packet"]["operator_action"] == "replayed"
    assert reloaded["decision_packet"]["acting_operator"] == "Replay Operator"
    assert reloaded["operator_actions"][-1]["action_type"] == "replayed"


def test_ensure_demo_dataset_reuses_existing_hero_mission_when_present(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    seeded = seed_demo_dataset(project_root, operator_name="Judge Operator")

    ensured = ensure_demo_dataset(project_root, operator_name="Judge Operator")

    assert ensured["hero_mission_id"] == seeded["hero_mission_id"]
    assert ensured["created"] == {}


def test_submission_readiness_report_tracks_lock_state_and_persists_json(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    seed_demo_dataset(project_root, operator_name="Judge Operator")
    images_dir = project_root / "docs" / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    for slot in SCREENSHOT_SLOTS:
        (images_dir / f"{slot}.png").write_text("placeholder", encoding="utf-8")

    report = generate_submission_readiness_report(project_root, tests_green=True)
    persisted = write_submission_readiness_report(project_root, tests_green=True)
    payload = json.loads((project_root / "outputs" / "submission_readiness.json").read_text(encoding="utf-8"))

    assert report.band_mode_locked == "Local Band Simulation Mode"
    assert report.tests_green is True
    assert report.screenshots_present is True
    assert report.hero_mission_seeded is True
    assert report.fallback_replay_available is True
    assert report.artifact_validation_passed is True
    assert persisted.band_mode_locked == report.band_mode_locked
    assert payload["band_mode_locked"] == "Local Band Simulation Mode"
    assert payload["tests_green"] is True


def test_demo_launcher_check_only_smoke_path_succeeds_after_seed(tmp_path: Path) -> None:
    project_root = _copy_project(tmp_path)
    images_dir = project_root / "docs" / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    for slot in SCREENSHOT_SLOTS:
        (images_dir / f"{slot}.png").write_text("placeholder", encoding="utf-8")

    completed = subprocess.run(
        ["python3", "demo_launcher.py", "--ensure-demo", "--check-only", "--tests-green"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0
    assert "Aegis Swarm Demo Readiness" in completed.stdout
    assert "hero_mission_available: True" in completed.stdout
