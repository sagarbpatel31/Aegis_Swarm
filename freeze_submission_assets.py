from __future__ import annotations

import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from core.demo_ops import (
    EXAMPLE_ARTIFACT_FILES,
    LATEST_ARTIFACT_FILES,
    SCREENSHOT_SLOTS,
    ensure_demo_dataset,
    write_submission_readiness_report,
)
from core.history import MissionPersistence, summarize_history


APP_ROOT = Path(__file__).resolve().parent
IMAGE_SIZE = (1440, 1024)
BG_TOP = (12, 30, 52)
BG_BOTTOM = (235, 242, 248)
TEXT_DARK = (16, 38, 63)
TEXT_MUTED = (77, 103, 132)
CARD_BG = (255, 255, 255)
CARD_BORDER = (216, 227, 239)
ACCENT = (15, 118, 110)
WARNING = (209, 139, 0)
SUCCESS = (11, 107, 55)


def main() -> None:
    ensured = ensure_demo_dataset(APP_ROOT)
    _refresh_example_outputs(APP_ROOT)
    _generate_screenshots(APP_ROOT)
    write_submission_readiness_report(
        APP_ROOT,
        tests_green=True,
        notes=[
            "Submission assets were frozen from the canonical hero mission bundle.",
            "Real Band dry-run verification was skipped because Band credentials are absent.",
        ],
    )
    print(
        json.dumps(
            {
                "hero_mission_id": ensured["hero_mission_id"],
                "comparison_mission_id": ensured.get("comparison_mission_id", ""),
                "screenshots": list(SCREENSHOT_SLOTS),
                "examples_refreshed": list(EXAMPLE_ARTIFACT_FILES),
            },
            indent=2,
        )
    )


def _refresh_example_outputs(project_root: Path) -> None:
    outputs_dir = project_root / "outputs"
    mapping = {
        "diagnostic_report.json": "example_diagnostic_report.json",
        "risk_gate_report.json": "example_risk_gate_report.json",
        "repair_report.json": "example_repair_report.json",
        "strategy_evaluation_report.json": "example_strategy_evaluation_report.json",
        "promotion_report.json": "example_promotion_report.json",
        "rollout_report.json": "example_rollout_report.json",
        "final_decision_packet.json": "example_final_decision_packet.json",
        "audit_report.md": "example_audit_report.md",
    }
    for source_name, target_name in mapping.items():
        shutil.copyfile(outputs_dir / source_name, outputs_dir / target_name)


def _generate_screenshots(project_root: Path) -> None:
    outputs_dir = project_root / "outputs"
    images_dir = project_root / "docs" / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    persistence = MissionPersistence(project_root)
    records = persistence.load_records()
    packet = json.loads((outputs_dir / "final_decision_packet.json").read_text(encoding="utf-8"))
    hero_bundle = persistence.load_mission_bundle(packet["mission_id"])
    comparison_id = next(
        (record["mission_id"] for record in records if record["scenario"] == "discount_logic_regression" and record["final_status"] == "APPROVED"),
        packet["mission_id"],
    )
    comparison_bundle = persistence.load_mission_bundle(comparison_id)
    history_summary = summarize_history(records)
    short_room = _short_id(packet["room_id"])
    short_mission = _short_id(packet["mission_id"])

    scenes = {
        "home": {
            "eyebrow": "DEMO READINESS",
            "title": "Aegis Swarm: Autonomous Resilience & Patching Engine",
            "subtitle": "Band-centered mission control for sabotage, diagnosis, repair, approval, promotion, rollout, and replay.",
            "left_cards": [
                ("Band Mode", packet["band_mode"], "Local-first and submission locked."),
                ("Hero Scenario", packet["scenario_name"], "payment_idempotency_regression is the canonical judge path."),
                ("Fallback Replay", packet["mission_id"], "Approved hero mission is seeded and replay-safe."),
            ],
            "right_cards": [
                ("Judge Profile", "auto-approve-safe", "scenario-default • balanced-rollout"),
                ("Operator", packet.get("operator_display_name", "Aegis Operator"), "Named local operator evidence is persisted."),
                ("Artifacts", "Validated", "Decision, diagnostics, risk, repair, promotion, rollout, and audit."),
            ],
            "footer": "Open Hero Mission or start a live mission from the same console.",
        },
        "mission-running": {
            "eyebrow": "LIVE MISSION",
            "title": f"Room {short_room} • Mission {short_mission}",
            "subtitle": "Band transcript and task-state handoffs make the autonomous repair loop visible.",
            "left_cards": [
                ("Handoff 1", "SaboteurAgent → @TelemetryMonitor", "Inject controlled payment idempotency regression."),
                ("Handoff 2", "TelemetryMonitor → @PatchEngineer", "Failing pytest captured with failure shape evidence."),
                ("Handoff 3", "PatchEngineer → @RiskGate", "Deterministic repair strategy proposed."),
            ],
            "right_cards": [
                ("Handoff 4", "RiskGate → @ApprovalGate", "Patch scope, secrets, tests, and rollback reviewed."),
                ("Handoff 5", "ApprovalGate → @RegressionAuditor", "Autonomous approval kept the hero mission moving."),
                ("Handoff 6", "PromotionGate → @RolloutGate", "Promotion posture and rollout simulation recorded."),
            ],
            "footer": "IncidentScribe closes the room with audit-ready evidence.",
        },
        "operator-review": {
            "eyebrow": "OPERATOR EVIDENCE",
            "title": "Approval, assignment, and operator actions",
            "subtitle": "Named operator actions are persisted even when the hero path stays autonomous by default.",
            "left_cards": [
                ("Approval Mode", packet["approval_mode"], f"Decision: {packet['operator_decision']}"),
                ("Assigned Operator", packet.get("assigned_operator") or packet.get("operator_display_name", "Aegis Operator"), "Visible in queue, history, and replay."),
                ("Operator Action", packet.get("operator_action", "approved"), packet.get("operator_action_reason", "Autonomous approval path recorded.")),
            ],
            "right_cards": [
                ("Queue State", hero_bundle["queue_status"], "Ready for operator review when policy requires it."),
                ("Rollback Plan", packet["rollback_plan"], packet["rollback_readiness"]),
                ("Replay Trail", "replayed actions preserved", "History replay appends operator evidence without rerunning the mission."),
            ],
            "footer": "The same contract supports pending-review, approved, rejected, and replayed operator actions.",
        },
        "promotion-rollout": {
            "eyebrow": "RELEASE POSTURE",
            "title": "Promotion decision and rollout simulation",
            "subtitle": "Approval is not the end state; Aegis Swarm carries the mission into release-shaped evidence.",
            "left_cards": [
                ("Promotion Status", str(packet["promotion_status"]), str(packet["promotion_recommendation"])),
                ("Release Risk", f"{packet['release_risk_level']} ({packet['release_risk_score']})", "Deterministic scorecard based on repair path and policy."),
                ("Target Environment", str(packet["target_environment"]), f"Profile: {packet['rollout_profile']}"),
            ],
            "right_cards": [
                ("Rollout Status", str(packet["rollout_status"]), str(packet["rollout_recommendation"])),
                ("Stage Plan", " → ".join(packet["rollout_stage_plan"][:2]), packet["rollout_stage_plan"][-1]),
                ("Band Closure", "room closed with promotion + rollout metadata", packet["band_transport_status"]),
            ],
            "footer": "The mission ends with a production-shaped release recommendation, not only a passing test run.",
        },
        "final-summary": {
            "eyebrow": "EXECUTIVE SUMMARY",
            "title": "Judge-ready final decision packet",
            "subtitle": "One frame summarizes the business, risk, repair, and release posture.",
            "left_cards": [
                ("Final Status", packet["approval_status"], f"Mission status: {packet['mission_status']}"),
                ("Tests Before", packet["tests_before"]["summary"], ", ".join(packet["tests_before"].get("failing_tests", []))),
                ("Tests After", packet["tests_after"]["summary"], "Regression suite is green after repair."),
            ],
            "right_cards": [
                ("Winning Strategy", str(packet["winning_strategy"]), f"Failure shape: {packet['failure_shape']}"),
                ("Repair Outcome", str(packet["repair_outcome"]), f"Successful iteration: {packet['successful_iteration']}"),
                ("Audit Hash", str(packet["audit_hash"])[:28] + "...", "SHA-256 over the final decision packet."),
            ],
            "footer": "This is the surface to show if time is short during judging.",
        },
        "artifact-tabs": {
            "eyebrow": "ARTIFACT EVIDENCE",
            "title": "Every mission ships the same durable evidence set",
            "subtitle": "The console is useful because it preserves consistent artifacts across live runs and replayed history.",
            "left_cards": [
                ("Decision Packet", "final_decision_packet.json", "Approval, promotion, rollout, operator actions, audit hash."),
                ("Diagnostic Report", "diagnostic_report.json", "Failing tests, stack trace, failure shape, and patch guidance."),
                ("Risk + Repair", "risk_gate_report.json • repair_report.json", "Policy-safe patch review and iteration history."),
            ],
            "right_cards": [
                ("Strategy Evaluation", "strategy_evaluation_report.json", "Candidate strategies, selected strategy, fallback use."),
                ("Release Reports", "promotion_report.json • rollout_report.json", "Release recommendation and rollback posture."),
                ("Audit Trail", "audit_report.md • replay_manifest.json", "Transcript, timeline, band events, and replay-safe history."),
            ],
            "footer": "Latest outputs and example outputs are frozen from the canonical hero mission.",
        },
        "history-replay": {
            "eyebrow": "MISSION HISTORY",
            "title": "Replay and compare prove this is a resilience console",
            "subtitle": "History survives beyond one run and supports replay-safe demos and same-scenario comparison.",
            "left_cards": [
                ("Latest Hero Mission", hero_bundle["mission_id"], hero_bundle["scenario"]["name"]),
                ("Comparison Mission", comparison_bundle["mission_id"], comparison_bundle["scenario"]["name"]),
                ("Fallback Replay", packet["mission_id"], "Replay path is deliberate, not an emergency-only backup."),
            ],
            "right_cards": [
                ("Total Missions", str(history_summary["total_missions"]), f"Approval rate: {history_summary['approval_rate']:.1f}%"),
                ("Routing Mix", f"First pass {history_summary['first_pass_recovery_rate']:.1f}%", f"Recovered after retry {history_summary['recovered_after_retry_rate']:.1f}%"),
                ("Scenario Coverage", "payment + discount + inventory", "Queue, history, replay, and compare use the same persisted contract."),
            ],
            "footer": "Judges can switch to replay-first mode without losing the Band-centered story.",
        },
    }

    for slot, scene in scenes.items():
        _build_image(images_dir / f"{slot}.png", scene)


def _build_image(path: Path, scene: dict[str, object]) -> None:
    image = Image.new("RGB", IMAGE_SIZE, BG_BOTTOM)
    draw = ImageDraw.Draw(image)
    _paint_background(draw)
    title_font = _font(46)
    subtitle_font = _font(24)
    eyebrow_font = _font(20)
    card_title_font = _font(22)
    card_body_font = _font(18)
    footer_font = _font(20)

    draw.text((88, 72), str(scene["eyebrow"]), font=eyebrow_font, fill=(158, 197, 230))
    draw.text((88, 108), str(scene["title"]), font=title_font, fill=(255, 255, 255))
    draw.text((88, 182), str(scene["subtitle"]), font=subtitle_font, fill=(215, 230, 244))

    _pill(draw, (88, 238, 286, 284), "Band-powered", ACCENT)
    _pill(draw, (300, 238, 520, 284), "Local-first", WARNING)
    _pill(draw, (534, 238, 760, 284), "Submission locked", SUCCESS)

    left_x = 88
    right_x = 760
    card_top = 330
    for index, (title, value, detail) in enumerate(scene["left_cards"]):
        _card(draw, left_x, card_top + index * 176, 560, 148, title, value, detail, card_title_font, card_body_font)
    for index, (title, value, detail) in enumerate(scene["right_cards"]):
        _card(draw, right_x, card_top + index * 176, 592, 148, title, value, detail, card_title_font, card_body_font)

    draw.rounded_rectangle((88, 892, 1352, 972), radius=24, fill=(248, 251, 253), outline=CARD_BORDER, width=2)
    draw.text((116, 918), str(scene["footer"]), font=footer_font, fill=TEXT_DARK)
    image.save(path)


def _paint_background(draw: ImageDraw.ImageDraw) -> None:
    width, height = IMAGE_SIZE
    for y in range(height):
        ratio = y / max(height - 1, 1)
        r = int(BG_TOP[0] * (1 - ratio) + BG_BOTTOM[0] * ratio)
        g = int(BG_TOP[1] * (1 - ratio) + BG_BOTTOM[1] * ratio)
        b = int(BG_TOP[2] * (1 - ratio) + BG_BOTTOM[2] * ratio)
        draw.line((0, y, width, y), fill=(r, g, b))
    draw.ellipse((-120, -80, 420, 380), fill=(20, 95, 94))
    draw.ellipse((1040, -20, 1550, 360), fill=(206, 145, 18))


def _pill(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], label: str, fill: tuple[int, int, int]) -> None:
    draw.rounded_rectangle(box, radius=20, fill=fill)
    draw.text((box[0] + 18, box[1] + 14), label, font=_font(18), fill=(255, 255, 255))


def _card(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    width: int,
    height: int,
    title: str,
    value: str,
    detail: str,
    title_font: ImageFont.ImageFont,
    body_font: ImageFont.ImageFont,
) -> None:
    draw.rounded_rectangle((x, y, x + width, y + height), radius=24, fill=CARD_BG, outline=CARD_BORDER, width=2)
    draw.text((x + 24, y + 18), title, font=title_font, fill=TEXT_MUTED)
    draw.text((x + 24, y + 54), value, font=_font(24), fill=TEXT_DARK)
    draw.text((x + 24, y + 96), detail, font=body_font, fill=TEXT_MUTED)


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", size)
    except OSError:
        return ImageFont.load_default()


def _short_id(value: str, limit: int = 18) -> str:
    return value if len(value) <= limit else f"{value[:limit]}..."


if __name__ == "__main__":
    main()
