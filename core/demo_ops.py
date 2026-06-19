from __future__ import annotations

import importlib.util
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from core.band_client import BandClientConfig, current_band_mode_label
from core.history import MissionPersistence
from core.workflow import AegisSwarmWorkflow


LATEST_ARTIFACT_FILES = (
    "diagnostic_report.json",
    "risk_gate_report.json",
    "repair_report.json",
    "strategy_evaluation_report.json",
    "promotion_report.json",
    "rollout_report.json",
    "regression_report.json",
    "final_decision_packet.json",
    "audit_report.md",
)
EXAMPLE_ARTIFACT_FILES = (
    "example_diagnostic_report.json",
    "example_risk_gate_report.json",
    "example_repair_report.json",
    "example_strategy_evaluation_report.json",
    "example_promotion_report.json",
    "example_rollout_report.json",
    "example_final_decision_packet.json",
    "example_audit_report.md",
)
SCREENSHOT_SLOTS = (
    "home",
    "mission-running",
    "operator-review",
    "promotion-rollout",
    "final-summary",
    "artifact-tabs",
    "history-replay",
)
JUDGE_DEMO_PROFILE = {
    "scenario": "payment_idempotency_regression",
    "approval_mode": "auto-approve-safe",
    "policy_profile": "scenario-default",
    "rollout_profile": "balanced-rollout",
    "operator_name": "Aegis Operator",
}
PACKET_REQUIRED_FIELDS = {
    "mission_id",
    "scenario_name",
    "room_id",
    "approval_status",
    "approval_mode",
    "approval_state",
    "operator_decision",
    "band_transport_status",
    "band_transport_mode",
    "band_transport_outcome",
    "promotion_status",
    "rollout_status",
    "target_environment",
    "audit_hash",
}


@dataclass(frozen=True)
class ArtifactValidationResult:
    valid: bool
    missing_files: list[str]
    invalid_fields: list[str]
    checked_files: list[str]
    details: list[str]


@dataclass(frozen=True)
class DemoReadiness:
    band_mode: str
    band_config_valid: bool
    sample_repo_ready: bool
    outputs_writable: bool
    history_ready: bool
    hero_mission_available: bool
    artifact_validation_passed: bool
    screenshots_present: bool
    python_ready: bool
    streamlit_ready: bool
    latest_mission_id: str
    fallback_replay_mission_id: str
    screenshot_count: int
    missing_screenshot_slots: list[str]
    artifact_validation: dict[str, object]
    judge_profile: dict[str, str]


@dataclass(frozen=True)
class SubmissionReadinessReport:
    band_mode_locked: str
    tests_green: bool
    screenshots_present: bool
    hero_mission_seeded: bool
    fallback_replay_available: bool
    artifact_validation_passed: bool
    docs_aligned: bool
    latest_mission_id: str
    hero_mission_id: str
    comparison_mission_id: str
    missing_screenshot_slots: list[str]
    notes: list[str]


def judge_demo_profile() -> dict[str, str]:
    return dict(JUDGE_DEMO_PROFILE)


def ensure_demo_dataset(project_root: Path, *, operator_name: str | None = None) -> dict[str, object]:
    readiness = collect_demo_readiness(project_root)
    if readiness.hero_mission_available and readiness.fallback_replay_mission_id:
        persistence = MissionPersistence(project_root)
        records = persistence.load_records()
        hero = find_hero_mission(records)
        comparison = find_comparison_mission(records)
        return {
            "created": {},
            "hero_mission_id": str(hero["mission_id"]) if hero else "",
            "comparison_mission_id": str(comparison["mission_id"]) if comparison else "",
            "latest_mission_id": readiness.latest_mission_id,
            "fallback_replay_mission_id": readiness.fallback_replay_mission_id,
            "readiness": asdict(readiness),
        }
    seeded = seed_demo_dataset(project_root, operator_name=operator_name)
    persistence = MissionPersistence(project_root)
    records = persistence.load_records()
    comparison = find_comparison_mission(records)
    seeded["comparison_mission_id"] = str(comparison["mission_id"]) if comparison else ""
    return seeded


def validate_latest_artifacts(project_root: Path) -> ArtifactValidationResult:
    outputs_dir = project_root / "outputs"
    missing_files = [name for name in LATEST_ARTIFACT_FILES if not (outputs_dir / name).exists()]
    invalid_fields: list[str] = []
    details: list[str] = []
    if not missing_files:
        packet_path = outputs_dir / "final_decision_packet.json"
        try:
            packet = json.loads(packet_path.read_text(encoding="utf-8"))
            missing_fields = sorted(PACKET_REQUIRED_FIELDS - set(packet))
            invalid_fields.extend(f"latest.final_decision_packet:{field}" for field in missing_fields)
            if "mission_id" in packet:
                details.append(f"latest_packet_mission_id={packet['mission_id']}")
        except Exception as exc:  # pragma: no cover - defensive surface for app readiness.
            invalid_fields.append(f"latest.final_decision_packet:unreadable:{exc}")
    return ArtifactValidationResult(
        valid=not missing_files and not invalid_fields,
        missing_files=missing_files,
        invalid_fields=invalid_fields,
        checked_files=list(LATEST_ARTIFACT_FILES),
        details=details,
    )


def validate_example_artifacts(project_root: Path) -> ArtifactValidationResult:
    outputs_dir = project_root / "outputs"
    missing_files = [name for name in EXAMPLE_ARTIFACT_FILES if not (outputs_dir / name).exists()]
    invalid_fields: list[str] = []
    details: list[str] = []
    if not missing_files:
        packet_path = outputs_dir / "example_final_decision_packet.json"
        try:
            packet = json.loads(packet_path.read_text(encoding="utf-8"))
            missing_fields = sorted(PACKET_REQUIRED_FIELDS - set(packet))
            invalid_fields.extend(f"example.final_decision_packet:{field}" for field in missing_fields)
            if "mission_id" in packet:
                details.append(f"example_packet_mission_id={packet['mission_id']}")
        except Exception as exc:  # pragma: no cover - defensive surface for app readiness.
            invalid_fields.append(f"example.final_decision_packet:unreadable:{exc}")
    return ArtifactValidationResult(
        valid=not missing_files and not invalid_fields,
        missing_files=missing_files,
        invalid_fields=invalid_fields,
        checked_files=list(EXAMPLE_ARTIFACT_FILES),
        details=details,
    )


def validate_history_bundle(project_root: Path, mission_id: str) -> ArtifactValidationResult:
    persistence = MissionPersistence(project_root)
    missing_files: list[str] = []
    invalid_fields: list[str] = []
    details: list[str] = []
    try:
        bundle = persistence.load_mission_bundle(mission_id)
    except Exception as exc:
        return ArtifactValidationResult(
            valid=False,
            missing_files=[],
            invalid_fields=[f"history_bundle:{mission_id}:{exc}"],
            checked_files=[],
            details=[],
        )

    for key in (
        "decision_packet_path",
        "diagnostic_report_path",
        "risk_gate_report_path",
        "regression_report_path",
        "repair_report_path",
        "strategy_evaluation_report_path",
        "promotion_report_path",
        "rollout_report_path",
        "audit_report_path",
        "replay_manifest_path",
    ):
        path = Path(str(bundle[key]))
        if not path.exists():
            missing_files.append(path.name)
    packet = bundle["decision_packet"]
    replay = json.loads(Path(bundle["replay_manifest_path"]).read_text(encoding="utf-8"))
    record = bundle["record"]
    if packet["mission_id"] != mission_id:
        invalid_fields.append("history.packet_mission_id_mismatch")
    if replay["mission_id"] != mission_id:
        invalid_fields.append("history.replay_manifest_mission_id_mismatch")
    if record["mission_id"] != mission_id:
        invalid_fields.append("history.record_mission_id_mismatch")
    details.append(f"history_bundle_mission_id={mission_id}")
    return ArtifactValidationResult(
        valid=not missing_files and not invalid_fields,
        missing_files=missing_files,
        invalid_fields=invalid_fields,
        checked_files=[
            "decision_packet",
            "diagnostic_report",
            "risk_gate_report",
            "regression_report",
            "repair_report",
            "strategy_evaluation_report",
            "promotion_report",
            "rollout_report",
            "audit_report",
            "replay_manifest",
        ],
        details=details,
    )


def collect_demo_readiness(project_root: Path) -> DemoReadiness:
    config = BandClientConfig.from_env()
    band_mode = current_band_mode_label(config)
    sample_repo_dir = project_root / "sample_repo"
    sample_repo_ready = (sample_repo_dir / "payment_service.py").exists() and (sample_repo_dir / "test_payment_service.py").exists()
    outputs_writable = _outputs_writable(project_root / "outputs")
    python_ready = sys.version_info >= (3, 10)
    streamlit_ready = importlib.util.find_spec("streamlit") is not None

    persistence = MissionPersistence(project_root)
    records = persistence.load_records()
    history_ready = bool(records)
    hero_mission = find_hero_mission(records)
    fallback_mission = find_fallback_replay_mission(records)
    latest_mission_id = str(records[0]["mission_id"]) if records else ""
    fallback_mission_id = str(fallback_mission["mission_id"]) if fallback_mission else ""

    latest_validation = validate_latest_artifacts(project_root)
    example_validation = validate_example_artifacts(project_root)
    history_validation = (
        validate_history_bundle(project_root, str(hero_mission["mission_id"]))
        if hero_mission
        else ArtifactValidationResult(False, [], ["history.hero_mission_missing"], [], [])
    )
    artifact_validation_passed = latest_validation.valid and example_validation.valid and history_validation.valid

    screenshots_present, screenshot_count, missing_screenshot_slots = _screenshot_status(project_root / "docs" / "images")

    band_config_valid = (not config.is_configured()) or config.base_url.startswith(("http://", "https://"))
    return DemoReadiness(
        band_mode=band_mode,
        band_config_valid=band_config_valid,
        sample_repo_ready=sample_repo_ready,
        outputs_writable=outputs_writable,
        history_ready=history_ready,
        hero_mission_available=hero_mission is not None,
        artifact_validation_passed=artifact_validation_passed,
        screenshots_present=screenshots_present,
        python_ready=python_ready,
        streamlit_ready=streamlit_ready,
        latest_mission_id=latest_mission_id,
        fallback_replay_mission_id=fallback_mission_id,
        screenshot_count=screenshot_count,
        missing_screenshot_slots=missing_screenshot_slots,
        artifact_validation={
            "latest": asdict(latest_validation),
            "example": asdict(example_validation),
            "history": asdict(history_validation),
        },
        judge_profile=judge_demo_profile(),
    )


def seed_demo_dataset(project_root: Path, *, operator_name: str | None = None) -> dict[str, object]:
    operator = operator_name or JUDGE_DEMO_PROFILE["operator_name"]
    created: dict[str, str] = {}
    persistence = MissionPersistence(project_root)

    pending_payment = AegisSwarmWorkflow(
        project_root,
        approval_mode="manual-review-required",
        policy_profile="scenario-default",
        rollout_profile=JUDGE_DEMO_PROFILE["rollout_profile"],
        operator_decision="pending",
        operator_notes="Seeded pending-review payment mission for judge queue demo.",
        approved_by="mission-control",
        operator_display_name=operator,
    ).run(JUDGE_DEMO_PROFILE["scenario"])
    created["pending_payment_mission_id"] = pending_payment["mission_id"]

    comparison_mission = AegisSwarmWorkflow(
        project_root,
        approval_mode="auto-approve-safe",
        policy_profile="scenario-default",
        rollout_profile=JUDGE_DEMO_PROFILE["rollout_profile"],
        operator_decision="approved",
        operator_notes="Seeded comparison mission for judge replay and diff views.",
        approved_by="system:auto-approve",
        operator_display_name=operator,
    ).run("discount_logic_regression")
    created["comparison_mission_id"] = comparison_mission["mission_id"]

    approved_payment = AegisSwarmWorkflow(
        project_root,
        approval_mode="manual-review-required",
        policy_profile="scenario-default",
        rollout_profile=JUDGE_DEMO_PROFILE["rollout_profile"],
        operator_decision="pending",
        operator_notes="Seeded operator-reviewed hero payment mission.",
        approved_by="mission-control",
        operator_display_name=operator,
    ).run(JUDGE_DEMO_PROFILE["scenario"])
    approved_bundle = persistence.update_manual_review(
        approved_payment["mission_id"],
        operator_decision="approve",
        operator_notes=f"{operator} approved the seeded hero mission.",
        approved_by=operator,
    )
    created["hero_mission_id"] = approved_bundle["mission_id"]

    readiness = collect_demo_readiness(project_root)
    return {
        "created": created,
        "hero_mission_id": approved_bundle["mission_id"],
        "comparison_mission_id": comparison_mission["mission_id"],
        "latest_mission_id": readiness.latest_mission_id,
        "fallback_replay_mission_id": readiness.fallback_replay_mission_id,
        "readiness": asdict(readiness),
    }


def find_hero_mission(records: list[dict[str, object]]) -> dict[str, object] | None:
    for record in records:
        if record["scenario"] == JUDGE_DEMO_PROFILE["scenario"] and record["final_status"] == "APPROVED":
            return record
    return None


def find_fallback_replay_mission(records: list[dict[str, object]]) -> dict[str, object] | None:
    hero = find_hero_mission(records)
    if hero:
        return hero
    return records[0] if records else None


def find_comparison_mission(records: list[dict[str, object]]) -> dict[str, object] | None:
    for record in records:
        if record["scenario"] == "discount_logic_regression" and record["final_status"] == "APPROVED":
            return record
    return None


def generate_submission_readiness_report(
    project_root: Path,
    *,
    tests_green: bool,
    notes: list[str] | None = None,
) -> SubmissionReadinessReport:
    readiness = collect_demo_readiness(project_root)
    persistence = MissionPersistence(project_root)
    records = persistence.load_records()
    hero = find_hero_mission(records)
    comparison = find_comparison_mission(records)
    docs_aligned = all(
        (project_root / path).exists()
        for path in (
            "README.md",
            "docs/demo_script.md",
            "docs/submission_pitch.md",
            "docs/demo_checklist.md",
        )
    )
    locked_band_mode = "Local Band Simulation Mode"
    report_notes = list(notes or [])
    if readiness.band_mode != locked_band_mode:
        report_notes.append(f"Band mode is {readiness.band_mode}; submission default remains {locked_band_mode}.")
    if not readiness.screenshots_present:
        report_notes.append("Capture all screenshot slots before final submission.")
    if not readiness.artifact_validation_passed:
        report_notes.append("Refresh or repair artifacts before submission freeze.")
    return SubmissionReadinessReport(
        band_mode_locked=locked_band_mode,
        tests_green=tests_green,
        screenshots_present=readiness.screenshots_present,
        hero_mission_seeded=hero is not None,
        fallback_replay_available=bool(readiness.fallback_replay_mission_id),
        artifact_validation_passed=readiness.artifact_validation_passed,
        docs_aligned=docs_aligned,
        latest_mission_id=readiness.latest_mission_id,
        hero_mission_id=str(hero["mission_id"]) if hero else "",
        comparison_mission_id=str(comparison["mission_id"]) if comparison else "",
        missing_screenshot_slots=readiness.missing_screenshot_slots,
        notes=report_notes,
    )


def write_submission_readiness_report(
    project_root: Path,
    *,
    tests_green: bool,
    notes: list[str] | None = None,
) -> SubmissionReadinessReport:
    report = generate_submission_readiness_report(project_root, tests_green=tests_green, notes=notes)
    outputs_dir = project_root / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    report_path = outputs_dir / "submission_readiness.json"
    report_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    return report


def _outputs_writable(outputs_dir: Path) -> bool:
    try:
        outputs_dir.mkdir(parents=True, exist_ok=True)
        probe = outputs_dir / ".demo_readiness_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _screenshot_status(images_dir: Path) -> tuple[bool, int, list[str]]:
    found = 0
    missing: list[str] = []
    for slot in SCREENSHOT_SLOTS:
        exists = any((images_dir / f"{slot}{suffix}").exists() for suffix in (".png", ".jpg", ".jpeg", ".webp"))
        if exists:
            found += 1
        else:
            missing.append(slot)
    return len(missing) == 0, found, missing
